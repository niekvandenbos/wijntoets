"""Local graph viewer: builds one self-contained HTML file and serves it on localhost.

    uv run python view.py            # serve http://localhost:8000
    uv run python view.py --build    # only write build/graph.html

Tab "Graaf": nodes are coloured by class. Each hyperedge is drawn as a small square (labelled with its type)
connected to the nodes in its roles. Thin lines show located_in, part_of, style, classification.
Tab "Vragen": the questions the generator makes from the current facts, grouped by kind or by country, with a
good/bad mark per question (kept in the browser) and the facts that have no question of a kind.
Served (not with --build), nodes and edges can be edited in a popup: the change is written into the yaml file
the item came from (only that item's lines are rewritten) and rolled back when the facts no longer load.
"""
from __future__ import annotations

import argparse
import http.server
import io
import json
import pathlib
import socketserver
import urllib.parse
from enum import Enum
from typing import Any, get_args

from pydantic import BaseModel
from pydantic.fields import FieldInfo
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap

from generate import OUT as QUESTIONS
from generator import Generator
from generator.kinds.templates import TEMPLATES, Template
from generator.output import read_previous
from graph.edges import Edge
from graph.fields import ref_to, refs
from graph.graph import Graph
from graph.loader import NODE_SECTIONS
from graph.nodes import Aroma, Concept, Factor, Node, Place, PlaceKind

ROOT = pathlib.Path(__file__).parent
FACTS = ROOT / "facts"
OUT = ROOT / "build" / "graph.html"
PUBLIC_OUT = ROOT / "build" / "viewer.html"
LINK_FIELDS = ("located_in", "part_of", "style", "classification", "origin", "parent")
LIST_LINK_FIELDS = ("styles", "components")
EMPTY = (None, [], {}, False)   # values the side panel leaves out


def plain(value: Any) -> Any:
    """The value as JSON-ready data: enums as their value, tuples as lists, models as dicts of their fields."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, tuple):
        return [plain(v) for v in value]
    if isinstance(value, BaseModel):
        return {name: plain(getattr(value, name)) for name in type(value).model_fields}
    return value


def _kind(node: Node) -> str | None:
    """The kind of a node that has one (Place, Concept, Factor), else None."""
    if isinstance(node, (Place, Concept, Factor)):
        return node.kind
    return None


def _kind_label(node: Node) -> str:
    """What the viewer colours and filters a node by: its kind, the depth of an aroma, else empty."""
    kind = _kind(node)
    if kind:
        return plain(kind)
    if isinstance(node, Aroma):
        return str(node.depth)
    return ""


def _node_entry(node: Node) -> dict:
    """A node as the viewer draws it, with its set fields as side-panel info."""
    info = {k: v for k, v in plain(node).items() if v not in EMPTY and k != "key"}
    return {"id": node.key, "label": node.name, "cls": type(node).__name__, "kind": _kind_label(node), "info": info}


def _field_links(node: Node) -> list[dict]:
    """Thin lines from a node to the nodes its own fields point at (located_in, styles, ...)."""
    links = []
    for field in LINK_FIELDS:
        target = getattr(node, field, None)
        if target:
            links.append({"s": node.key, "t": target, "label": field, "edge": False})
    for field in LIST_LINK_FIELDS:
        for target in getattr(node, field, ()) or ():
            links.append({"s": node.key, "t": target, "label": field, "edge": False})
    return links


def _edge_entry(edge: Edge) -> dict:
    """A hyperedge as the viewer draws it: a small square labelled with its type."""
    info = {"id": edge.id, "explanation": edge.explanation, "roles": plain(edge.roles)}
    if edge.exam_term:
        info["exam_term"] = edge.exam_term
    return {"id": "edge:" + edge.id, "label": type(edge).__name__, "cls": "Edge", "kind": "", "info": info}


def _role_links(edge: Edge) -> list[dict]:
    """Lines from a hyperedge's square to the nodes in its roles, labelled with the role."""
    return [{"s": "edge:" + edge.id, "t": key, "label": role, "edge": True}
            for role, keys in edge.roles.items() for key in keys]


def build_data(graph: Graph) -> dict:
    """Everything the viewer shows: nodes and hyperedges as drawable nodes, the links between them, and questions."""
    nodes, links = [], []
    for node in graph.nodes.values():
        nodes.append(_node_entry(node))
        links += _field_links(node)
    for edge in graph.edges.values():
        nodes.append(_edge_entry(edge))
        links += _role_links(edge)
    return {"nodes": nodes, "links": links, **question_data(graph)}


def _has_factor_kind(graph: Graph, template: Template, keys: tuple[str, ...]) -> bool:
    """Whether a template without factor kind, or one of these factors has the template's kind."""
    if template.factor_kind is None:
        return True
    return any(graph.get(key, Factor).kind == template.factor_kind for key in keys)


def _askable(graph: Graph, template: Template, edge: Edge) -> bool:
    """Whether an edge is an in-scope fact of the template's type that fills the roles the template needs."""
    roles = edge.roles
    if type(edge) is not template.edge or not edge.in_scope or template.ask not in roles:
        return False
    if not all(role in roles for role in template.needs) or any(role in roles for role in template.without):
        return False
    return _has_factor_kind(graph, template, roles[template.ask])


def _uncovered(graph: Graph, template: Template) -> list[dict]:
    """Regions and subregions in scope that no fact of the template's type is about (when the area is given)."""
    if template.ask == "area" or "area" not in template.edge.ROLES:
        return []
    covered = set()
    for edge in graph.edges.values():
        if type(edge) is not template.edge or "area" not in edge.roles:
            continue
        if _has_factor_kind(graph, template, edge.roles.get("factor", ())):
            covered.update(edge.roles["area"])
    uncovered = []
    for place in graph.nodes.values():
        if not (isinstance(place, Place) and place.in_scope and place.key not in covered):
            continue
        if place.kind in (PlaceKind.REGION, PlaceKind.SUBREGION):
            uncovered.append({"key": place.key, "name": place.name})
    return uncovered


def question_data(graph: Graph) -> dict:
    """Questions as the generator would write them now (committed picks kept), plus per kind the template text
    and the in-scope facts of its edge type that got no question (skipped as unfair or giving the answer away)."""
    files = Generator(graph, read_previous(QUESTIONS)).all()
    questions = [{**q.model_dump(), "country": country} for country, qs in files.items() for q in qs]
    made = {q["id"] for q in questions}
    kinds = {}
    for t in TEMPLATES:
        edges = [e.id for e in graph.edges.values() if _askable(graph, t, e)]
        kinds[t.kind] = {"text": t.text, "form": t.form, "edge": t.edge.__name__,
                         "skipped": [e for e in edges if f"{t.kind}:{e}" not in made],
                         "uncovered": _uncovered(graph, t)}
    return {"questions": questions, "kinds": kinds}


def build(folder: pathlib.Path, public: bool = False) -> pathlib.Path:
    """Write the viewer with the data inlined and return its path. public: the site version (no editor, rating
    tools only with ?dev=1), written to build/viewer.html so it never overwrites the local editor build."""
    data = build_data(Graph.load(folder))
    out = PUBLIC_OUT if public else OUT
    out.parent.mkdir(exist_ok=True)
    template = (ROOT / "viewer.template.html").read_text(encoding="utf-8")
    html = template.replace("/*DATA*/null", json.dumps(data, ensure_ascii=False))
    html = html.replace("/*PUBLIC*/false", json.dumps(public))
    out.write_text(html, encoding="utf-8")
    return out


# ---- editor: one node or edge, rewritten in place in its source yaml file ----

def _yaml() -> YAML:
    """A round-trip YAML parser/dumper in the facts' style: long lines, list items indented under their key."""
    y = YAML()
    y.preserve_quotes, y.width, y.brace_single_entry_mapping_in_flow_sequence = True, 4096, True
    y.indent(mapping=2, sequence=4, offset=2)
    return y


def _field_kind(annotation: Any) -> str:
    """The editor input for a field type: bool, json (tuples, dicts), num or text."""
    types = {getattr(t, "__origin__", t) for t in [annotation, *get_args(annotation)]} - {type(None)}
    if bool in types:
        return "bool"
    if types & {tuple, dict}:
        return "json"
    return "num" if types & {int, float} else "text"


def _cls(graph: Graph, key: str) -> type[Node] | type[Edge]:
    """The class of the node or edge with this key or id; ValueError when there is none."""
    if key not in graph.files:
        raise ValueError(f"onbekende sleutel of kant-id: {key!r}")
    return type(graph.nodes[key]) if key in graph.nodes else type(graph.edges[key])


def _points_at(node: Node, key: str) -> bool:
    """Whether a node refers to node `key` in a field (style_shares included)."""
    if any(key in keys for _, keys, _ in refs(node)):
        return True
    return isinstance(node, Place) and key in (node.style_shares or {})


def _refs(graph: Graph, key: str) -> tuple[list[str], list[str]]:
    """Edges and nodes that point at node `key`."""
    edges = [e.id for e in graph.edges_of(key)]
    nodes = [n.key for n in graph.nodes.values() if n.key != key and _points_at(n, key)]
    return edges, nodes


def _node_span(container: CommentedMap, key: str) -> tuple[int, int | None]:
    """First line of a node in its section and the first line of the next node (None for the last one)."""
    keys = list(container)
    i = keys.index(key)
    start = container.lc.key(key)[0]
    end = container.lc.key(keys[i + 1])[0] if i + 1 < len(keys) else None
    return start, end


def _edge_span(container: Any, at: int) -> tuple[int, int | None]:
    """First line of edge number `at` in the edges list and the first line of the next one (None for the last)."""
    start = container.lc.item(at)[0]
    end = container.lc.item(at + 1)[0] if at + 1 < len(container) else None
    return start, end


def _item_end(data: CommentedMap, lines: list[str], start: int, end: int | None) -> int:
    """Where an item starting at `start` ends: before the next item's leading blank lines and comments, and for
    the last item before the next top-level section or the end of the file."""
    if end is None:
        later = [data.lc.key(s)[0] for s in data if data.lc.key(s)[0] > start]
        end = min(later or [len(lines)])
    while end > start + 1 and (not lines[end - 1].strip() or lines[end - 1].lstrip().startswith("#")):
        end -= 1  # blank lines and comments before the next item belong to that item
    return end


def _locate(facts: pathlib.Path, graph: Graph, key: str) -> tuple[pathlib.Path, list[str], Any, str | int, int, int]:
    """Source file of a node/edge, its lines, the parsed container + index, and the item's line span [start, end)."""
    cls = _cls(graph, key)
    path = facts / graph.files[key]
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    data = _yaml().load(text)
    at: str | int
    if key in graph.nodes:
        section = next(s for s, c in NODE_SECTIONS.items() if c is cls)
        container = data[section]
        at = key
        start, end = _node_span(container, key)
    else:
        container = data["edges"]  # shortcut: assumes a block list of edges, as in every facts file
        at = next(i for i, e in enumerate(container) if e["id"] == key)
        start, end = _edge_span(container, at)
    return path, lines, container, at, start, _item_end(data, lines, start, end)


def _merge(old: Any, new: Any) -> Any:
    """New value, reusing the old ruamel objects so flow style, quoting and number format (48.30) survive."""
    if not isinstance(new, (dict, list)) and old == new and isinstance(old, bool) == isinstance(new, bool):
        return old
    if isinstance(old, dict) and isinstance(new, dict):
        for k in [k for k in old if k not in new]:
            del old[k]
        for k, v in new.items():
            old[k] = _merge(old[k], v) if k in old else v
        return old
    if isinstance(old, list) and isinstance(new, list):
        # zip stops at the shorter list: extra new items are appended, extra old ones dropped
        old[:] = [_merge(o, n) for o, n in zip(old, new, strict=False)] + new[len(old):]
        return old
    if isinstance(old, str) and isinstance(new, str) and type(old) is not str:
        return type(old)(new)
    return new


def _dump(container: Any, at: str | int) -> list[str]:
    """One item dumped on its own, without the indentation of its first line."""
    buf = io.StringIO()
    _yaml().dump({at: container[at]} if isinstance(at, str) else [container[at]], buf)
    raw = buf.getvalue().splitlines(keepends=True)
    cut = len(raw[0]) - len(raw[0].lstrip())
    return [line[cut:] for line in raw]


def _rewrap(out: list[str], old_lines: list[str]) -> list[str]:
    """A flow item the author wrapped (`..., roles: {...},\\n     explanation: ...`) wrapped at the same key again."""
    if len(out) == 1 and len(old_lines) > 1 and old_lines[0].rstrip().endswith(","):
        cont = old_lines[1]
        word = cont.split(":")[0].strip()
        head, sep, tail = out[0].partition(f", {word}: ")
        if sep:
            return [head + ",\n", cont[:len(cont) - len(cont.lstrip())] + f"{word}: " + tail]
    return out


def _render(container: Any, at: str | int, old_lines: list[str]) -> list[str]:
    """The lines of one item after an edit, indented like the old lines they replace."""
    indent = old_lines[0][:len(old_lines[0]) - len(old_lines[0].lstrip())]
    out = [indent + line if line.strip() else line for line in _dump(container, at)]
    while len(out) > 1 and (not out[-1].strip() or out[-1].lstrip().startswith("#")):
        out.pop()  # ruamel hangs the comment above the next item on this one; that comment stays where it is
    return _rewrap(out, old_lines)


def _commit(facts: pathlib.Path, before: dict[pathlib.Path, bytes]) -> None:
    """Facts must still load; otherwise every file goes back to what it was."""
    try:
        Graph.load(facts)
    except Exception as e:
        for path, data in before.items():
            if path.read_bytes() != data:
                path.write_bytes(data)
        raise ValueError(f"niet opgeslagen, feiten laden niet meer: {e}") from None


def item_info(facts: pathlib.Path, key: str) -> dict:
    """What the editor popup needs for one node or edge: its YAML fields, the field schema, what refers to it,
    and the names of all nodes."""
    graph = Graph.load(facts)
    cls = _cls(graph, key)
    _, _, container, at, _, _ = _locate(facts, graph, key)
    edges, nodes = _refs(graph, key) if key in graph.nodes else ([], [])
    fields = json.loads(json.dumps(container[at] or {}))
    names = {k: [n.name, type(n).__name__] for k, n in graph.nodes.items()}
    return {"id": key, "edge": key in graph.edges, "cls": cls.__name__, "file": graph.files[key],
            "fields": fields, "schema": _schema(graph, cls), "refs": edges + nodes, "names": names}


def _keys(graph: Graph, classes: type | tuple[type, ...], kind: str | None = None) -> list[str]:
    """Sorted keys of the nodes of these classes, optionally only those of one kind."""
    return sorted(k for k, n in graph.nodes.items() if isinstance(n, classes) and kind in (None, _kind(n)))


def _enum_of(annotation: Any) -> type[Enum] | None:
    """The enum class of a field type (also inside an optional), else None."""
    for t in [annotation, *get_args(annotation)]:
        if isinstance(t, type) and issubclass(t, Enum):
            return t
    return None


def _field_schema(graph: Graph, name: str, field: FieldInfo) -> dict:
    """Input kind and default of one field, plus the allowed keys or enum values where the field has them."""
    s = {"kind": _field_kind(field.annotation), "default": None if field.is_required() else plain(field.default)}
    enum = _enum_of(field.annotation)
    ref = ref_to(field)
    if enum:
        s.update(kind="enum", values=[e.value for e in enum])
    elif ref:
        single = s["kind"] != "json"
        kind = "classification" if name == "classification" else None
        s.update(kind="ref" if single else "refs", keys=_keys(graph, ref.types, kind))
    elif name == "synonyms":
        s.update(kind="synonyms", keys=_keys(graph, Place))
    elif name == "distractors":
        s.update(kind="refs", keys=sorted(graph.nodes))
    return s


def _schema(graph: Graph, cls: type[Node] | type[Edge]) -> dict:
    """Per field: input kind and default; for fields holding node keys also the keys allowed there
    (edge roles: one "roles" entry, per role from the edge type's ROLE_TYPES), for enum fields the values."""
    schema = {}
    roles: frozenset[str] = frozenset()
    if issubclass(cls, Edge):   # the YAML groups the roles under `roles:`
        roles = cls.ROLES
        schema["roles"] = {"kind": "roles", "default": None,
                           "roles": {r: {"keys": _keys(graph, types), "required": r in cls.REQUIRED}
                                     for r, types in cls.ROLE_TYPES.items()}}
    for name, field in cls.model_fields.items():
        if name not in ("key", "id", "type") and name not in roles:
            schema[name] = _field_schema(graph, name, field)
    return schema


def _apply_fields(item: CommentedMap, fields: dict, defaults: dict[str, Any]) -> None:
    """Write fields into a parsed item: None or "" removes one, defaults that weren't there aren't added."""
    for k, v in fields.items():
        if k in ("key", "id", "type"):
            continue
        if v is None or v == "":
            item.pop(k, None)
        elif k in item:
            item[k] = _merge(item[k], v)
        elif k not in defaults or v != defaults[k]:
            item[k] = v


def save_item(facts: pathlib.Path, key: str, fields: dict) -> None:
    """Writes the given fields of one node/edge (None or "" removes the field). Keys, ids and types stay."""
    graph = Graph.load(facts)
    model_fields = _cls(graph, key).model_fields
    defaults = {name: plain(f.default) for name, f in model_fields.items() if not f.is_required()}
    path, lines, container, at, start, end = _locate(facts, graph, key)
    if container[at] is None:
        container[at] = CommentedMap()
    _apply_fields(container[at], fields, defaults)
    before = {path: path.read_bytes()}
    lines[start:end] = _render(container, at, lines[start:end])
    path.write_text("".join(lines), encoding="utf-8")
    _commit(facts, before)


def delete_item(facts: pathlib.Path, key: str, cascade: bool = False) -> list[str]:
    """Removes a node or edge. Returns the references that block it (nothing is deleted then).
    cascade=True also removes the edges that use the node; nodes pointing at it always block."""
    graph = Graph.load(facts)
    _cls(graph, key)
    edges, nodes = _refs(graph, key) if key in graph.nodes else ([], [])
    if nodes or (edges and not cascade):
        return edges + nodes
    before = {p: p.read_bytes() for p in facts.rglob("*.yaml")}
    for item in [*edges, key]:  # re-read per item: line numbers shift after each removal
        path, lines, _, _, start, end = _locate(facts, graph, item)
        del lines[start:end]
        path.write_text("".join(lines), encoding="utf-8")
    _commit(facts, before)
    return []


class Handler(http.server.SimpleHTTPRequestHandler):
    """Serves build/, rebuilds the viewer on every page load, and answers the editor's /api calls."""

    def __init__(self, *a: Any, **kw: Any) -> None:
        super().__init__(*a, directory=str(OUT.parent), **kw)

    def _json(self, code: int, body: dict) -> None:
        """Send a JSON response."""
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        """Item info for the editor at /api/item?id=..., a fresh build at /, else the file."""
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/api/item":
            try:
                key = urllib.parse.parse_qs(url.query).get("id", [""])[0]
                return self._json(200, item_info(FACTS, key))
            except Exception as e:
                return self._json(400, {"error": str(e)})
        if url.path in ("/", "/index.html"):
            build(FACTS)  # rebuild on every reload: edit yaml, press F5
            self.path = "/graph.html"
        super().do_GET()

    def _trusted(self) -> bool:
        """JSON only and our own host: a page on another site can't post here (no CORS, no DNS rebinding)."""
        is_json = self.headers.get("Content-Type", "").startswith("application/json")
        host = self.headers.get("Host", "").rsplit(":", 1)[0]
        return is_json and host in ("localhost", "127.0.0.1")

    def _delete(self, body: dict) -> None:
        """Delete an item, or answer 409 with what still uses it (and whether only edges do, so cascade helps)."""
        blocking = delete_item(FACTS, body["id"], bool(body.get("cascade")))
        if not blocking:
            return self._json(200, {"ok": True})
        edges_only = all(r in Graph.load(FACTS).edges for r in blocking)
        self._json(409, {"error": "nog in gebruik door: " + ", ".join(blocking), "refs": blocking,
                         "edges_only": edges_only})

    def do_POST(self) -> None:
        """Save (/api/save) or delete (/api/delete) a node or edge."""
        if not self._trusted():
            return self._json(403, {"error": "alleen JSON vanaf localhost"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            if self.path == "/api/save":
                save_item(FACTS, body["id"], body["fields"])
                return self._json(200, {"ok": True})
            if self.path == "/api/delete":
                return self._delete(body)
        except Exception as e:
            return self._json(400, {"error": str(e)})
        self._json(404, {"error": "onbekend pad"})


def main() -> None:
    """Write build/graph.html and, without --build, serve it with the editor."""
    global FACTS
    parser = argparse.ArgumentParser()
    parser.add_argument("--build", action="store_true", help="only write build/graph.html")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--facts", type=pathlib.Path, default=FACTS, help="facts folder (default: facts/)")
    args = parser.parse_args()
    FACTS = args.facts
    path = build(FACTS)
    print(f"wrote {path}")
    if args.build:
        return
    with socketserver.TCPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"http://localhost:{args.port}  (Ctrl+C to stop)")
        server.serve_forever()


if __name__ == "__main__":
    main()
