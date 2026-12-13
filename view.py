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
import functools
import http.server
import json
import pathlib
import socketserver
import urllib.parse
from typing import Any

from generate import OUT as QUESTIONS
from generator import Generator
from generator.kinds.templates import TEMPLATES, Template
from generator.output import read_previous
from graph.edges import Edge
from graph.editor import delete_item, item_info, kind_of, plain, save_item
from graph.fields import refs
from graph.graph import Graph
from graph.nodes import Aroma, Node, Place, PlaceKind

ROOT = pathlib.Path(__file__).parent
FACTS = ROOT / "facts"
OUT = ROOT / "build" / "graph.html"
PUBLIC_OUT = ROOT / "build" / "viewer.html"
EMPTY = (None, [], {}, False)   # values the side panel leaves out


def _kind_label(node: Node) -> str:
    """What the viewer colours and filters a node by: its kind, the depth of an aroma, else empty."""
    kind = kind_of(node)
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
    """Thin lines from a node to the nodes its own fields point at (located_in, styles, ...; not synonyms)."""
    links = []
    for field, keys, _ in refs(node):
        if "[" in field:   # a nested model's field (synonyms[...].where): the synonym is no node of its own
            continue
        links += [{"s": node.key, "t": key, "label": field, "edge": False} for key in keys]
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


def build_data(graph: Graph, questions: pathlib.Path) -> dict:
    """Everything the viewer shows: nodes and hyperedges as drawable nodes, the links between them, and questions
    (committed picks read from the questions folder)."""
    nodes, links = [], []
    for node in graph.nodes.values():
        nodes.append(_node_entry(node))
        links += _field_links(node)
    for edge in graph.edges.values():
        nodes.append(_edge_entry(edge))
        links += _role_links(edge)
    return {"nodes": nodes, "links": links, **question_data(graph, questions)}


def _askable(graph: Graph, template: Template, edge: Edge) -> bool:
    """Whether the template asks about the edge and one of the nodes in its asked role has the template's kind."""
    return template.fits(edge) and any(template.of_kind(graph.nodes[k]) for k in edge.roles[template.ask])


def _covers(graph: Graph, template: Template, edge: Edge) -> bool:
    """Whether an edge of the template's type with an area counts as a fact about that area for the template."""
    if type(edge) is not template.edge or "area" not in edge.roles:
        return False
    factors = edge.roles.get("factor", ())
    return template.factor_kind is None or any(template.of_kind(graph.nodes[k]) for k in factors)


def _uncovered(graph: Graph, template: Template) -> list[dict]:
    """Regions and subregions in scope that no fact of the template's type is about (when the area is given)."""
    if template.ask == "area" or "area" not in template.edge.ROLES:
        return []
    covered = set()
    for edge in graph.edges.values():
        if _covers(graph, template, edge):
            covered.update(edge.roles["area"])
    uncovered = []
    for place in graph.nodes.values():
        if not (isinstance(place, Place) and place.in_scope and place.key not in covered):
            continue
        if place.kind in (PlaceKind.REGION, PlaceKind.SUBREGION):
            uncovered.append({"key": place.key, "name": place.name})
    return uncovered


def question_data(graph: Graph, questions: pathlib.Path) -> dict:
    """Questions as the generator would write them now (committed picks in the questions folder kept), plus per kind
    the template text and the in-scope facts of its edge type that got no question (skipped as unfair or giving the
    answer away)."""
    files = Generator(graph, read_previous(questions)).all()
    made_questions = [{**q.model_dump(), "country": country} for country, qs in files.items() for q in qs]
    made = {q["id"] for q in made_questions}
    kinds = {}
    for t in TEMPLATES:
        edges = [e.id for e in graph.edges.values() if _askable(graph, t, e)]
        kinds[t.kind] = {"text": t.text, "form": t.form, "edge": t.edge.__name__,
                         "skipped": [e for e in edges if f"{t.kind}:{e}" not in made],
                         "uncovered": _uncovered(graph, t)}
    return {"questions": made_questions, "kinds": kinds}


def build(folder: pathlib.Path, questions: pathlib.Path, public: bool = False) -> pathlib.Path:
    """Write the viewer for the facts in folder (committed picks from the questions folder) with the data inlined
    and return its path. public: the site version (no editor, rating tools only with ?dev=1), written to
    build/viewer.html so it never overwrites the local editor build."""
    data = build_data(Graph.load(folder), questions)
    out = PUBLIC_OUT if public else OUT
    out.parent.mkdir(exist_ok=True)
    template = (ROOT / "viewer.template.html").read_text(encoding="utf-8")
    html = template.replace("/*DATA*/null", json.dumps(data, ensure_ascii=False))
    html = html.replace("/*PUBLIC*/false", json.dumps(public))
    out.write_text(html, encoding="utf-8")
    return out


class Handler(http.server.SimpleHTTPRequestHandler):
    """Serves build/, rebuilds the viewer on every page load, and answers the editor's /api calls about the facts
    folder it was given (bind it with functools.partial)."""

    def __init__(self, *a: Any, facts: pathlib.Path, questions: pathlib.Path, **kw: Any) -> None:
        self.facts, self.questions = facts, questions   # set first: the base __init__ already handles the request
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
                return self._json(200, item_info(self.facts, key))
            except Exception as e:
                return self._json(400, {"error": str(e)})
        if url.path in ("/", "/index.html"):
            build(self.facts, self.questions)  # rebuild on every reload: edit yaml, press F5
            self.path = "/graph.html"
        super().do_GET()

    def _trusted(self) -> bool:
        """JSON only and our own host: a page on another site can't post here (no CORS, no DNS rebinding)."""
        is_json = self.headers.get("Content-Type", "").startswith("application/json")
        host = self.headers.get("Host", "").rsplit(":", 1)[0]
        return is_json and host in ("localhost", "127.0.0.1")

    def _delete(self, body: dict) -> None:
        """Delete an item, or answer 409 with what still uses it (and whether only edges do, so cascade helps)."""
        blocking = delete_item(self.facts, body["id"], bool(body.get("cascade")))
        if not blocking:
            return self._json(200, {"ok": True})
        edges_only = all(r in Graph.load(self.facts).edges for r in blocking)
        self._json(409, {"error": "nog in gebruik door: " + ", ".join(blocking), "refs": blocking,
                         "edges_only": edges_only})

    def do_POST(self) -> None:
        """Save (/api/save) or delete (/api/delete) a node or edge."""
        if not self._trusted():
            return self._json(403, {"error": "alleen JSON vanaf localhost"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            if self.path == "/api/save":
                save_item(self.facts, body["id"], body["fields"])
                return self._json(200, {"ok": True})
            if self.path == "/api/delete":
                return self._delete(body)
        except Exception as e:
            return self._json(400, {"error": str(e)})
        self._json(404, {"error": "onbekend pad"})


def main() -> None:
    """Write build/graph.html and, without --build, serve it with the editor."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--build", action="store_true", help="only write build/graph.html")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--facts", type=pathlib.Path, default=FACTS, help="facts folder (default: facts/)")
    args = parser.parse_args()
    path = build(args.facts, QUESTIONS)
    print(f"wrote {path}")
    if args.build:
        return
    handler = functools.partial(Handler, facts=args.facts, questions=QUESTIONS)
    with socketserver.TCPServer(("127.0.0.1", args.port), handler) as server:
        print(f"http://localhost:{args.port}  (Ctrl+C to stop)")
        server.serve_forever()


if __name__ == "__main__":
    main()
