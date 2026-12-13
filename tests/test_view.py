import shutil

import pytest

import view
from graph.graph import Graph
from graph.nodes import Concept, Level, Place


@pytest.fixture
def facts(tmp_path):
    return shutil.copytree(view.FACTS, tmp_path / "facts")


def test_noop_save_keeps_every_file_byte_identical(facts):
    before = {p: p.read_bytes() for p in facts.rglob("*.yaml")}
    graph = Graph.load(facts)
    items = {**graph.nodes, **graph.edges}
    # a save reloads the graph (slow), so not every item: the last one of each type, and every Austria place
    keys = {type(v): k for k, v in items.items()}.values()
    for key in [*keys, *(k for k in graph.nodes if graph.files[k] == "austria/places.yaml")]:
        view.save_item(facts, key, view.item_info(facts, key)["fields"])
    assert {p: p.read_bytes() for p in facts.rglob("*.yaml")} == before


def test_save_persists_field_and_keeps_comments(facts):
    path = facts / "austria/places.yaml"
    comments = [line for line in path.read_text(encoding="utf-8").splitlines() if line.lstrip().startswith("#")]
    view.save_item(facts, "neusiedlersee", {"hectares": 6500, "preposition": None})
    place = Graph.load(facts).place("neusiedlersee")
    assert (place.hectares, place.preposition) == (6500, None)
    text = path.read_text(encoding="utf-8")
    assert [line for line in text.splitlines() if line.lstrip().startswith("#")] == comments
    assert "neusiedlersee: {name: Neusiedlersee," in text  # flow style kept


def test_save_edge_roles(facts):
    view.save_item(facts, "at-soil-wachau", {"roles": {"area": "wachau", "factor": ["granite"]}})
    assert Graph.load(facts).edges["at-soil-wachau"].roles["factor"] == ("granite",)


def test_save_that_breaks_validation_is_rolled_back(facts):
    before = (facts / "austria/places.yaml").read_bytes()
    with pytest.raises(ValueError, match="nergens"):
        view.save_item(facts, "wachau", {"located_in": "nergens"})
    assert (facts / "austria/places.yaml").read_bytes() == before


def test_delete_referenced_node_is_refused(facts):
    before = {p: p.read_bytes() for p in facts.rglob("*.yaml")}
    refs = view.delete_item(facts, "kremstal")
    assert "at-soil-kremstal" in refs
    assert {p: p.read_bytes() for p in facts.rglob("*.yaml")} == before


def test_delete_cascade_and_edge(facts):
    assert view.delete_item(facts, "at-cause-kamptal") == []
    assert view.delete_item(facts, "kremstal", cascade=True) == []
    graph = Graph.load(facts)
    assert "kremstal" not in graph.nodes and "at-soil-kremstal" not in graph.edges
    assert "at-cause-kamptal" not in graph.edges


def test_item_info_lists_allowed_keys_per_role_and_field(facts):
    graph = Graph.load(facts)
    for edge in {type(e): e for e in graph.edges.values()}.values():   # one edge per type
        roles = view.item_info(facts, edge.id)["schema"]["roles"]
        if not edge.ROLE_TYPES:
            assert roles["kind"] == "json"
            continue
        for role, types in edge.ROLE_TYPES.items():
            opt = roles["roles"][role]
            assert opt["keys"] == sorted(k for k, n in graph.nodes.items() if isinstance(n, types))
            assert opt["required"] == (role in edge.REQUIRED)
    schema = view.item_info(facts, "wachau")["schema"]
    assert schema["kind"]["kind"] == "enum" and "region" in schema["kind"]["values"]
    assert schema["located_in"]["kind"] == "ref"
    assert all(isinstance(graph.nodes[k], Place) for k in schema["located_in"]["keys"])
    level = next(n for n in graph.nodes.values() if isinstance(n, Level))
    keys = view.item_info(facts, level.key)["schema"]["classification"]["keys"]
    assert keys and all(graph.get(k, Concept).kind == "classification" for k in keys)


def test_save_edge_with_editor_payload(facts):
    """The editor sends every role (one key as a scalar when it was one) and lists for list fields."""
    info = view.item_info(facts, "at-typical-niederoesterreich")
    fields = {**info["fields"], "roles": {"area": "niederoesterreich", "grape": ["riesling"]},
              "distractors": ["chardonnay"]}
    view.save_item(facts, "at-typical-niederoesterreich", fields)
    edge = Graph.load(facts).edges["at-typical-niederoesterreich"]
    assert edge.roles == {"area": ("niederoesterreich",), "grape": ("riesling",)}
    assert edge.distractors == ("chardonnay",)
    text = (facts / "austria/grapes.yaml").read_text(encoding="utf-8")
    assert "roles: {area: niederoesterreich, grape: [riesling]}" in text


def test_build_public_flag(tmp_path, monkeypatch):
    monkeypatch.setattr(view, "OUT", tmp_path / "graph.html")
    monkeypatch.setattr(view, "PUBLIC_OUT", tmp_path / "viewer.html")
    editor, public = view.build(view.FACTS).read_text(), view.build(view.FACTS, public=True).read_text()
    assert "PUBLIC = false" in editor and "PUBLIC = true" in public
    assert "/*DATA*/" not in public and "/*PUBLIC*/" not in public
