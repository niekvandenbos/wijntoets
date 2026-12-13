import pathlib

import pytest

from graph import editor
from graph.graph import Graph
from graph.nodes import Concept, Level, Place

# Hand-written facts in the style of facts/: comments, flow mappings, a long edge wrapped over two lines.
FILES = {
    "_shared.yaml": """styles:
  white: {name: wit, color: white}
  red: {name: rood, color: red}
grapes:
  riesling: {style: white}
  chardonnay: {style: white}
factors:
  granite: {name: graniet, kind: soil}
  loess: {name: löss, kind: soil}
  warm: {name: warm klimaat, kind: climate}
  powerful: {name: krachtige wijnen, kind: trait}
concepts:
  klassen: {kind: classification}
levels:
  klasse: {name: Klasse, classification: klassen, rank: 1}
""",
    "land/places.yaml": """# Land. Regions only.

places:
  land: {name: Land, kind: country, lat: 48.0, lon: 15.0}
  # the lake
  meer: {name: Meer, kind: region, located_in: land, article: het, preposition: bij, lat: 47.9, lon: 16.7}
  dal: {name: Dal, kind: region, located_in: land, article: het}
  berg: {name: Berg, kind: region, located_in: land}
""",
    "land/facts.yaml": """edges:
  # --- Dal ---
  - {id: l-soil-dal, type: Terroir, roles: {area: dal, factor: [granite, loess]}, explanation: "Graniet en löss."}
  - {id: l-grapes-dal, type: GrapeSet, roles: {area: dal, grape: [riesling, chardonnay]},
     explanation: "In het Dal groeien riesling en chardonnay, twee witte druiven die hier al lang veel groeien."}
  - {id: l-cause-dal, type: Causation, roles: {cause: warm, effect: powerful, context: dal}, explanation: "Warm."}
  # --- Berg ---
  - {id: l-soil-berg, type: Terroir, roles: {area: berg, factor: loess}, explanation: "De Berg heeft löss."}
""",
}


@pytest.fixture
def facts(tmp_path: pathlib.Path) -> pathlib.Path:
    """The hand-written facts in a tmp folder."""
    for name, text in FILES.items():
        path = tmp_path / "facts" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path / "facts"


def test_noop_save_keeps_every_file_byte_identical(facts):
    before = {p: p.read_bytes() for p in facts.rglob("*.yaml")}
    graph = Graph.load(facts)
    for key in [*graph.nodes, *graph.edges]:
        editor.save_item(facts, key, editor.item_info(facts, key)["fields"])
    assert {p: p.read_bytes() for p in facts.rglob("*.yaml")} == before


def test_save_persists_field_and_keeps_comments(facts):
    path = facts / "land/places.yaml"
    comments = [line for line in path.read_text(encoding="utf-8").splitlines() if line.lstrip().startswith("#")]
    editor.save_item(facts, "meer", {"hectares": 6500, "preposition": None})
    place = Graph.load(facts).place("meer")
    assert (place.hectares, place.preposition) == (6500, None)
    text = path.read_text(encoding="utf-8")
    assert [line for line in text.splitlines() if line.lstrip().startswith("#")] == comments
    assert "meer: {name: Meer," in text  # flow style kept


def test_save_edge_roles(facts):
    editor.save_item(facts, "l-soil-dal", {"roles": {"area": "dal", "factor": ["granite"]}})
    assert Graph.load(facts).edges["l-soil-dal"].roles["factor"] == ("granite",)


def test_save_that_breaks_validation_is_rolled_back(facts):
    before = (facts / "land/places.yaml").read_bytes()
    with pytest.raises(ValueError, match="nergens"):
        editor.save_item(facts, "dal", {"located_in": "nergens"})
    assert (facts / "land/places.yaml").read_bytes() == before


def test_delete_referenced_node_is_refused(facts):
    before = {p: p.read_bytes() for p in facts.rglob("*.yaml")}
    refs = editor.delete_item(facts, "berg")
    assert "l-soil-berg" in refs
    assert {p: p.read_bytes() for p in facts.rglob("*.yaml")} == before


def test_delete_cascade_and_edge(facts):
    assert editor.delete_item(facts, "l-cause-dal") == []
    assert editor.delete_item(facts, "berg", cascade=True) == []
    graph = Graph.load(facts)
    assert "berg" not in graph.nodes and "l-soil-berg" not in graph.edges
    assert "l-cause-dal" not in graph.edges


def test_item_info_lists_allowed_keys_per_role_and_field(facts):
    graph = Graph.load(facts)
    for edge in {type(e): e for e in graph.edges.values()}.values():   # one edge per type
        roles = editor.item_info(facts, edge.id)["schema"]["roles"]
        if not edge.ROLE_TYPES:
            assert roles["kind"] == "json"
            continue
        for role, types in edge.ROLE_TYPES.items():
            opt = roles["roles"][role]
            assert opt["keys"] == sorted(k for k, n in graph.nodes.items() if isinstance(n, types))
            assert opt["required"] == (role in edge.REQUIRED)
    schema = editor.item_info(facts, "dal")["schema"]
    assert schema["kind"]["kind"] == "enum" and "region" in schema["kind"]["values"]
    assert schema["located_in"]["kind"] == "ref"
    assert all(isinstance(graph.nodes[k], Place) for k in schema["located_in"]["keys"])
    level = next(n for n in graph.nodes.values() if isinstance(n, Level))
    keys = editor.item_info(facts, level.key)["schema"]["classification"]["keys"]
    assert keys and all(graph.get(k, Concept).kind == "classification" for k in keys)


def test_save_edge_with_editor_payload(facts):
    """The editor sends every role (one key as a scalar when it was one) and lists for list fields."""
    info = editor.item_info(facts, "l-grapes-dal")
    fields = {**info["fields"], "roles": {"area": "dal", "grape": ["riesling"]}, "distractors": ["chardonnay"]}
    editor.save_item(facts, "l-grapes-dal", fields)
    edge = Graph.load(facts).edges["l-grapes-dal"]
    assert edge.roles == {"area": ("dal",), "grape": ("riesling",)}
    assert edge.distractors == ("chardonnay",)
    assert "roles: {area: dal, grape: [riesling]}" in (facts / "land/facts.yaml").read_text(encoding="utf-8")


def test_facts_that_no_longer_parse_are_rolled_back(facts):
    path = facts / "land/places.yaml"
    before = path.read_bytes()
    path.write_text("places: [", encoding="utf-8")
    with pytest.raises(ValueError, match="niet opgeslagen"):
        editor._commit(facts, {path: before})
    assert path.read_bytes() == before
