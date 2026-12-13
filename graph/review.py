"""Content checks on the knowledge graph that loading does not enforce: duplicates and gaps.

    uv run python -m graph.review                 # all of facts/
    uv run python -m graph.review --country austria

Loading already rejects broken references, bad keys and missing roles. This report lists what is valid but
probably wrong or incomplete, for a person (or the graph-review skill) to decide on.
"""
from __future__ import annotations

import argparse
import difflib
import pathlib
import re
from collections import defaultdict
from dataclasses import dataclass

from graph.edges import AreaStyle, Flagship, GrapeSet, MostPlanted
from graph.graph import Graph
from graph.nodes import Level, Place, PlaceKind

MAJOR = (PlaceKind.COUNTRY, PlaceKind.REGION, PlaceKind.SUBREGION)   # places that should be complete
NEAR_DUPLICATE = 0.9          # text this similar (after normalising) counts as written twice
GRAPE_EDGES = (GrapeSet, MostPlanted, Flagship)


@dataclass(frozen=True)
class Finding:
    check: str
    key: str            # node key or edge id
    message: str


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


def duplicate_texts(graph: Graph) -> list[Finding]:
    """The same definition or explanation written twice usually means one fact is stored twice."""
    texts = [(n.key, n.definition) for n in graph.nodes.values() if getattr(n, "definition", None)]
    texts += [(e.id, e.explanation) for e in graph.edges.values() if e.explanation]
    out = []
    # shortcut: pairwise comparison, fine for a few thousand texts; bucket by first words when it gets slow
    for i, (a, ta) in enumerate(texts):
        for b, tb in texts[i + 1:]:
            na, nb = norm(ta), norm(tb)
            if na == nb or difflib.SequenceMatcher(None, na, nb).ratio() >= NEAR_DUPLICATE:
                same = "same" if na == nb else "nearly the same"
                out.append(Finding("duplicate-text", a, f"{same} text as {b}: {ta!r}"))
    return out


def duplicate_names(graph: Graph) -> list[Finding]:
    """Two nodes of one class with the same name or synonym can't be told apart in a question."""
    seen: dict[tuple[str, str], str] = {}
    out = []
    for node in graph.nodes.values():
        for name in {node.name, *(s.name for s in node.synonyms)}:
            slot = (type(node).__name__, name.lower())
            if slot in seen and seen[slot] != node.key:
                out.append(Finding("duplicate-name", node.key, f"{name!r} is also a name of {seen[slot]}"))
            seen.setdefault(slot, node.key)
    return out


def duplicate_edges(graph: Graph) -> list[Finding]:
    seen: dict[tuple, str] = {}
    out = []
    for edge in graph.edges.values():
        sig = (type(edge).__name__, tuple(sorted((r, tuple(sorted(ks))) for r, ks in edge.roles.items())))
        if sig in seen:
            out.append(Finding("duplicate-edge", edge.id, f"same type and roles as {seen[sig]}"))
        seen.setdefault(sig, edge.id)
    return out


def place_gaps(graph: Graph) -> list[Finding]:
    """Every in-scope country, region and subregion should say what it makes, from which grapes, and how much."""
    has: dict[str, set[str]] = defaultdict(set)
    for edge in graph.edges.values():
        if not edge.in_scope:
            continue
        for area in edge.roles.get("area", ()):
            if isinstance(edge, AreaStyle):
                has[area].add("style")
            if isinstance(edge, GRAPE_EDGES):
                has[area].add("grapes")
    out = []
    for p in graph.nodes.values():
        if not (isinstance(p, Place) and p.in_scope and p.kind in MAJOR):
            continue
        missing = []
        if "style" not in has[p.key] and not p.style_shares:
            missing.append("main wine style (AreaStyle edge or style_shares)")
        if "grapes" not in has[p.key]:
            missing.append("grapes (GrapeSet, MostPlanted or Flagship edge)")
        if p.hectares is None:
            missing.append("hectares")
        if p.hectoliters is None and p.kind is not PlaceKind.SUBREGION:
            missing.append("hectoliters")
        if p.lat is None or p.lon is None:
            missing.append("lat/lon")
        if missing:
            out.append(Finding("place-gap", p.key, "missing " + ", ".join(missing)))
    return out


def unused(graph: Graph) -> list[Finding]:
    """In-scope nodes of a country that no fact or field uses: a typo'd key elsewhere, or a fact still to write.
    Shared files are skipped (the book's grape list is there before every country is written); places (see
    place-gap), levels and defined terms (they get definition questions) are fine on their own."""
    used = {k for e in graph.edges.values() for ks in e.roles.values() for k in ks}
    for node in graph.nodes.values():
        for field in ("located_in", "style", "classification", "part_of", "origin", "parent"):
            if getattr(node, field, None):
                used.add(getattr(node, field))
        used.update(getattr(node, "components", ()) or ())
        used.update(getattr(node, "similar", ()) or ())
        used.update(k for s in node.synonyms for k in s.where)
    return [Finding("unused", n.key, "not used by any fact") for n in graph.nodes.values()
            if n.in_scope and "/" in graph.files.get(n.key, "") and n.key not in used   # shared nodes may wait for a fact
            and not isinstance(n, (Place, Level)) and not getattr(n, "definition", None)]


CHECKS = (duplicate_texts, duplicate_names, duplicate_edges, place_gaps, unused)


def review(graph: Graph, country: str | None = None) -> list[Finding]:
    findings = [f for check in CHECKS for f in check(graph)]
    return [f for f in findings if country is None or f"{graph.country(f.key)}/".startswith(f"{country}/")]


def report(graph: Graph, findings: list[Finding]) -> str:
    if not findings:
        return "No findings."
    lines = []
    for check in dict.fromkeys(f.check for f in findings):
        lines.append(f"## {check}")
        lines += [f"- `{f.key}` ({graph.files.get(f.key, '?')}): {f.message}" for f in findings if f.check == check]
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--facts", type=pathlib.Path, default=pathlib.Path(__file__).parent.parent / "facts")
    parser.add_argument("--country", help="only findings for one folder, e.g. austria, france or france/bordeaux")
    args = parser.parse_args()
    graph = Graph.load(args.facts)
    print(report(graph, review(graph, args.country)))


if __name__ == "__main__":
    main()
