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
from typing import get_args

from ruamel.yaml import YAML
from pydantic import BaseModel
from ruamel.yaml.comments import CommentedMap

from generate import OUT as QUESTIONS
from generator import Generator
from generator.kinds.templates import TEMPLATES
from generator.output import read_previous
from graph.edges import Edge
from graph.fields import ref_to, refs
from graph.nodes import Place, PlaceKind
from graph.graph import Graph
from graph.loader import NODE_SECTIONS
ROOT = pathlib.Path(__file__).parent
FACTS = ROOT / "facts"
OUT = ROOT / "build" / "graph.html"
PUBLIC_OUT = ROOT / "build" / "viewer.html"
LINK_FIELDS = ("located_in", "part_of", "style", "classification", "origin", "parent")
LIST_LINK_FIELDS = ("styles", "components")


def plain(value):
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, tuple):
        return [plain(v) for v in value]
    if isinstance(value, BaseModel):
        return {name: plain(getattr(value, name)) for name in type(value).model_fields}
    return value


def build_data(graph: Graph) -> dict:
    nodes, links = [], []
    for node in graph.nodes.values():
        info = {k: v for k, v in plain(node).items() if v not in (None, [], {}, False) and k not in ("key",)}
        kind = info.get("kind") or info.get("depth") or ""
        nodes.append({"id": node.key, "label": node.name, "cls": type(node).__name__, "kind": str(kind), "info": info})
        for field in LINK_FIELDS:
            target = getattr(node, field, None)
            if target:
                links.append({"s": node.key, "t": target, "label": field, "edge": False})
        for field in LIST_LINK_FIELDS:
            for target in getattr(node, field, ()) or ():
                links.append({"s": node.key, "t": target, "label": field, "edge": False})
    for edge in graph.edges.values():
        nodes.append({"id": "edge:" + edge.id, "label": type(edge).__name__, "cls": "Edge", "kind": "",
                      "info": {"id": edge.id, "explanation": edge.explanation,
                               "roles": plain(edge.roles), **({"exam_term": edge.exam_term} if edge.exam_term else {})}})
        for role, keys in edge.roles.items():
            for key in keys:
                links.append({"s": "edge:" + edge.id, "t": key, "label": role, "edge": True})
    return {"nodes": nodes, "links": links, **question_data(graph)}


def question_data(graph: Graph) -> dict:
    """Questions as the generator would write them now (committed picks kept), plus per kind the template text
    and the in-scope facts of its edge type that got no question (skipped as unfair or giving the answer away)."""
    files = Generator(graph, read_previous(QUESTIONS)).all()
    questions = [{**q.model_dump(), "country": country} for country, qs in files.items() for q in qs]
    made = {q["id"] for q in questions}
    kinds = {}
    for t in TEMPLATES:
        edges = [e.id for e in graph.edges.values() if type(e) is t.edge and e.in_scope and t.ask in e.roles
                 and all(r in e.roles for r in t.needs) and not any(r in e.roles for r in t.without)
                 and (t.factor_kind is None or any(graph.nodes[k].kind == t.factor_kind for k in e.roles[t.ask]))]
        uncovered = []
        if t.ask != "area" and "area" in t.edge.ROLES:  # area is given: which regions have no fact to ask about?
            covered = {a for e in graph.edges.values() if type(e) is t.edge
                       and (t.factor_kind is None or any(graph.nodes[k].kind == t.factor_kind for k in e.roles.get("factor", ())))
                       for a in e.roles.get("area", ())}
            uncovered = [{"key": p.key, "name": p.name} for p in graph.nodes.values()
                         if isinstance(p, Place) and p.in_scope and p.kind in (PlaceKind.REGION, PlaceKind.SUBREGION)
                         and p.key not in covered]
        kinds[t.kind] = {"text": t.text, "form": t.form, "edge": t.edge.__name__,
                         "skipped": [e for e in edges if f"{t.kind}:{e}" not in made], "uncovered": uncovered}
    return {"questions": questions, "kinds": kinds}


def build(folder: pathlib.Path, public: bool = False) -> pathlib.Path:
    """Write the viewer with the data inlined. public: the site version (no editor, rating tools only with
    ?dev=1), written to build/viewer.html so it never overwrites the local editor build."""
    data = build_data(Graph.load(folder))
    out = PUBLIC_OUT if public else OUT
    out.parent.mkdir(exist_ok=True)
    out.write_text((ROOT / "viewer.template.html").read_text(encoding="utf-8")
                   .replace("/*DATA*/null", json.dumps(data, ensure_ascii=False))
                   .replace("/*PUBLIC*/false", json.dumps(public)), encoding="utf-8")
    return out


# ---- editor: one node or edge, rewritten in place in its source yaml file ----

def _yaml() -> YAML:
    y = YAML()
    y.preserve_quotes, y.width, y.brace_single_entry_mapping_in_flow_sequence = True, 4096, True
    y.indent(mapping=2, sequence=4, offset=2)
    return y


def _field_kind(annotation) -> str:
    types = {getattr(t, "__origin__", t) for t in [annotation, *get_args(annotation)]} - {type(None)}
    if bool in types:
        return "bool"
    if types & {tuple, dict}:
        return "json"
    return "num" if types & {int, float} else "text"


def _cls(graph: Graph, key: str) -> type:
    if key not in graph.files:
        raise ValueError(f"onbekende sleutel of kant-id: {key!r}")
    return type(graph.nodes[key]) if key in graph.nodes else type(graph.edges[key])


def _refs(graph: Graph, key: str) -> tuple[list[str], list[str]]:
    """Edges and nodes that point at node `key`."""
    edges = [e.id for e in graph.edges_of(key)]
    nodes = [n.key for n in graph.nodes.values() if n.key != key and (
        any(key in keys for _, keys, _ in refs(n)) or key in (getattr(n, "style_shares", None) or {}))]
    return edges, nodes


def _locate(facts: pathlib.Path, graph: Graph, key: str):
    """Source file of a node/edge, its lines, the parsed container + index, and the item's line span [start, end)."""
    cls = _cls(graph, key)
    path = facts / graph.files[key]
    text = path.read_text(encoding="utf-8")
    lines, data = text.splitlines(keepends=True), _yaml().load(text)
    if key in graph.nodes:
        container = data[next(s for s, c in NODE_SECTIONS.items() if c is cls)]
        at, keys = key, list(container)
        i = keys.index(key)
        start = container.lc.key(key)[0]
        end = container.lc.key(keys[i + 1])[0] if i + 1 < len(keys) else None
    else:
        container = data["edges"]  # shortcut: assumes a block list of edges, as in every facts file
        at = next(i for i, e in enumerate(container) if e["id"] == key)
        start = container.lc.item(at)[0]
        end = container.lc.item(at + 1)[0] if at + 1 < len(container) else None
    if end is None:  # last item: up to the next top-level section or the end of the file
        end = min([data.lc.key(s)[0] for s in data if data.lc.key(s)[0] > start] or [len(lines)])
    while end > start + 1 and (not lines[end - 1].strip() or lines[end - 1].lstrip().startswith("#")):
        end -= 1  # blank lines and comments before the next item belong to that item
    return path, lines, container, at, start, end


def _merge(old, new):
    """New value, reusing the old ruamel objects so flow style, quoting and number format (48.30) survive."""
    if not isinstance(new, (dict, list)) and old == new and isinstance(old, bool) == isinstance(new, bool):
        return old
    if isinstance(old, dict) and isinstance(new, dict):
        for k in [k for k in old if k not in new]:
            del old[k]
        for k, v in new.items():
            old[k] = _merge(old.get(k), v)
        return old
    if isinstance(old, list) and isinstance(new, list):
        old[:] = [_merge(o, n) for o, n in zip(old, new)] + new[len(old):]
        return old
    if isinstance(old, str) and isinstance(new, str) and type(old) is not str:
        return type(old)(new)
    return new


def _render(container, at, old_lines: list[str]) -> list[str]:
    buf = io.StringIO()
    _yaml().dump({at: container[at]} if isinstance(at, str) else [container[at]], buf)
    raw = buf.getvalue().splitlines(keepends=True)
    body = [line[len(raw[0]) - len(raw[0].lstrip()):] for line in raw]
    indent = old_lines[0][:len(old_lines[0]) - len(old_lines[0].lstrip())]
    out = [indent + line if line.strip() else line for line in body]
    while len(out) > 1 and (not out[-1].strip() or out[-1].lstrip().startswith("#")):
        out.pop()  # ruamel hangs the comment above the next item on this one; that comment stays where it is
    # a flow item the author wrapped (`..., roles: {...},\n     explanation: ...`) is wrapped at the same key again
    if len(out) == 1 and len(old_lines) > 1 and old_lines[0].rstrip().endswith(","):
        cont = old_lines[1]
        word = cont.split(":")[0].strip()
        head, sep, tail = out[0].partition(f", {word}: ")
        if sep:
            out = [head + ",\n", cont[:len(cont) - len(cont.lstrip())] + f"{word}: " + tail]
    return out


def _commit(facts: pathlib.Path, before: dict[pathlib.Path, bytes]):
    """Facts must still load; otherwise every file goes back to what it was."""
    try:
        Graph.load(facts)
    except Exception as e:
        for path, data in before.items():
            if path.read_bytes() != data:
                path.write_bytes(data)
        raise ValueError(f"niet opgeslagen, feiten laden niet meer: {e}") from None


def item_info(facts: pathlib.Path, key: str) -> dict:
    graph = Graph.load(facts)
    cls = _cls(graph, key)
    _, _, container, at, _, _ = _locate(facts, graph, key)
    edges, nodes = _refs(graph, key) if key in graph.nodes else ([], [])
    return {"id": key, "edge": key in graph.edges, "cls": cls.__name__, "file": graph.files[key],
            "fields": json.loads(json.dumps(container[at] or {})), "schema": _schema(graph, cls),
            "refs": edges + nodes, "names": {k: [n.name, type(n).__name__] for k, n in graph.nodes.items()}}


def _keys(graph: Graph, classes, kind: str | None = None) -> list[str]:
    return sorted(k for k, n in graph.nodes.items() if isinstance(n, classes) and kind in (None, getattr(n, "kind", None)))


def _schema(graph: Graph, cls: type) -> dict:
    """Per field: input kind and default; for fields holding node keys also the keys allowed there
    (edge roles: one "roles" entry, per role from the edge type's ROLE_TYPES), for enum fields the values."""
    schema = {}
    if issubclass(cls, Edge):   # the YAML groups the roles under `roles:`
        schema["roles"] = {"kind": "roles", "default": None,
                           "roles": {r: {"keys": _keys(graph, types), "required": r in cls.REQUIRED}
                                     for r, types in cls.ROLE_TYPES.items()}}
    for name, f in cls.model_fields.items():
        if name in ("key", "id", "type") or name in getattr(cls, "ROLES", ()):
            continue
        s = schema[name] = {"kind": _field_kind(f.annotation), "default": None if f.is_required() else plain(f.default)}
        enum = next((t for t in [f.annotation, *get_args(f.annotation)] if isinstance(t, type) and issubclass(t, Enum)), None)
        ref = ref_to(f)
        if enum:
            s.update(kind="enum", values=[e.value for e in enum])
        elif ref:
            single = s["kind"] != "json"
            s.update(kind="ref" if single else "refs",
                     keys=_keys(graph, ref.types, "classification" if name == "classification" else None))
        elif name == "synonyms":
            s.update(kind="synonyms", keys=_keys(graph, Place))
        elif name == "distractors":
            s.update(kind="refs", keys=sorted(graph.nodes))
    return schema


def save_item(facts: pathlib.Path, key: str, fields: dict):
    """Writes the given fields of one node/edge (None or "" removes the field). Keys, ids and types stay."""
    graph = Graph.load(facts)
    defaults = {name: plain(f.default) for name, f in _cls(graph, key).model_fields.items() if not f.is_required()}
    path, lines, container, at, start, end = _locate(facts, graph, key)
    if container[at] is None:
        container[at] = CommentedMap()
    item = container[at]
    for k, v in fields.items():
        if k in ("key", "id", "type"):
            continue
        if v is None or v == "":
            item.pop(k, None)
        elif k in item:
            item[k] = _merge(item[k], v)
        elif v != defaults.get(k, ...):  # don't write defaults that weren't there
            item[k] = v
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
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(OUT.parent), **kw)

    def _json(self, code: int, body: dict):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/api/item":
            try:
                return self._json(200, item_info(FACTS, urllib.parse.parse_qs(url.query).get("id", [""])[0]))
            except Exception as e:
                return self._json(400, {"error": str(e)})
        if url.path in ("/", "/index.html"):
            build(FACTS)  # rebuild on every reload: edit yaml, press F5
            self.path = "/graph.html"
        super().do_GET()

    def do_POST(self):
        # JSON only and our own host: a page on another site can't post here (no CORS, no DNS rebinding)
        if (not self.headers.get("Content-Type", "").startswith("application/json")
                or self.headers.get("Host", "").rsplit(":", 1)[0] not in ("localhost", "127.0.0.1")):
            return self._json(403, {"error": "alleen JSON vanaf localhost"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            if self.path == "/api/save":
                save_item(FACTS, body["id"], body["fields"])
                return self._json(200, {"ok": True})
            if self.path == "/api/delete":
                refs = delete_item(FACTS, body["id"], bool(body.get("cascade")))
                if refs:
                    return self._json(409, {"error": "nog in gebruik door: " + ", ".join(refs), "refs": refs,
                                            "edges_only": all(r in Graph.load(FACTS).edges for r in refs)})
                return self._json(200, {"ok": True})
        except Exception as e:
            return self._json(400, {"error": str(e)})
        self._json(404, {"error": "onbekend pad"})


def main():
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
