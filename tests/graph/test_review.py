import pathlib

from graph.graph import Graph
from graph.review import Finding, norm, report, review
from tests.conftest import SHARED, write_facts


def load(tmp_path: pathlib.Path, extra: str) -> Graph:
    """SHARED plus one country file land/facts.yaml with the given yaml text."""
    write_facts(tmp_path, {"_shared.yaml": SHARED})
    (tmp_path / "land").mkdir()
    (tmp_path / "land" / "facts.yaml").write_text(extra, encoding="utf-8")
    return Graph.load(tmp_path)


def findings(tmp_path: pathlib.Path, extra: str) -> set[tuple[str, str]]:
    """The (check, key) pairs review() finds."""
    return {(f.check, f.key) for f in review(load(tmp_path, extra))}


def test_place_gaps_and_complete_place(tmp_path):
    extra = """places:
  land: {kind: country, lat: 1, lon: 1, hectares: 10, hectoliters: 5, style_shares: {white: 1}}
  bare: {kind: region, located_in: land}
edges:
  - {id: l-grapes, type: GrapeSet, roles: {area: land, grape: riesling}, explanation: "x"}
"""
    found = findings(tmp_path, extra)
    assert ("place-gap", "bare") in found
    assert ("place-gap", "land") not in found


def test_duplicates_and_unused(tmp_path):
    extra = """places:
  land: {kind: country}
factors:
  lonely: {kind: soil}
edges:
  - {id: l-a, type: GrapeSet, roles: {area: land, grape: riesling}, explanation: "Riesling groeit hier veel."}
  - {id: l-b, type: GrapeSet, roles: {area: land, grape: [riesling]}, explanation: "Riesling groeit hier veel!"}
grapes:
  rijnriesling: {name: Riesling, style: white}
"""
    found = findings(tmp_path, extra)
    assert {("duplicate-text", "l-a"), ("duplicate-edge", "l-b"), ("duplicate-name", "rijnriesling"),
            ("unused", "lonely")} <= found


def test_norm_report_and_country_filter(tmp_path):
    assert norm("Riesling groeit hier veel!") == norm("riesling groeit hier veel")
    extra = "places:\n  land: {kind: country}\n  bare: {kind: region, located_in: land}\n"
    graph = load(tmp_path, extra)
    assert ("place-gap", "bare") in {(f.check, f.key) for f in review(graph, "land")}
    assert review(graph, "elders") == []
    assert report(graph, []) == "No findings."
    text = report(graph, [Finding("unused", "bare", "not used by any fact")])
    assert text.startswith("## unused") and "`bare` (land/facts.yaml)" in text


def test_a_node_only_a_field_points_at_is_used(tmp_path):
    extra = """concepts:
  grp: {kind: group, name: groep}
  member: {kind: label_item, group: grp, name: lid}
"""
    found = findings(tmp_path, extra)
    assert ("unused", "member") in found
    assert ("unused", "grp") not in found   # Concept.group, which the old field list missed
