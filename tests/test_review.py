import pathlib
import shutil

from graph.loader import Graph
from graph.review import review

FACTS = pathlib.Path(__file__).parent.parent / "facts"


def findings(tmp_path, extra: str):
    shutil.copy(FACTS / "_shared.yaml", tmp_path / "_shared.yaml")
    (tmp_path / "land").mkdir()
    (tmp_path / "land" / "facts.yaml").write_text(extra, encoding="utf-8")
    return {(f.check, f.key) for f in review(Graph.load(tmp_path))}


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
