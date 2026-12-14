import pytest

from graph.edges import GrapeSet, Terroir, ZoneSet
from graph.graph import Graph
from graph.nodes import Concept, Place
from tests.conftest import load_with_shared, world


def test_unknown_reference_and_wrong_type_fail(tmp_path):
    with pytest.raises(ValueError, match="unknown key"):
        load_with_shared(tmp_path, a={"grapes": {"x": {"style": "nope"}}})
    with pytest.raises(ValueError, match="expected Place"):  # a synonym 'where' must be a Place
        load_with_shared(tmp_path, b={"synonyms": {"riesling": [{"name": "y", "where": ["chardonnay"]}]}})


def test_places_form_a_tree_without_cycles(tmp_path):
    places = {"a": {"kind": "region", "located_in": "b"}, "b": {"kind": "region", "located_in": "a"}}
    with pytest.raises(ValueError, match="cycle"):
        load_with_shared(tmp_path, a={"places": places})


def test_zone_is_not_a_parent(tmp_path):
    places = {"z": {"kind": "zone"}, "q": {"kind": "region", "located_in": "z"}}
    with pytest.raises(ValueError, match="zone"):
        load_with_shared(tmp_path, a={"places": places})


def test_style_shares_must_point_at_styles_and_fit(tmp_path):
    with pytest.raises(ValueError, match="expected Style"):
        load_with_shared(tmp_path, a={"places": {"l": {"kind": "country", "style_shares": {"riesling": 0.5}}}})
    with pytest.raises(ValueError, match="more than 1"):
        load_with_shared(tmp_path, a={"places": {"l": {"kind": "country", "style_shares": {"white": 0.8, "red": 0.8}}}})


def test_folder_decides_country(tmp_path):
    (tmp_path / "austria").mkdir()
    (tmp_path / "austria" / "places.yaml").write_text("places:\n  austria: {kind: country}\n", encoding="utf-8")
    graph = load_with_shared(tmp_path)
    assert graph.questions_file("austria") == "austria"
    assert graph.questions_file("riesling") == "general/grapes"   # _shared.yaml


def test_region_folder_inside_country(tmp_path):
    (tmp_path / "france" / "bordeaux").mkdir(parents=True)
    (tmp_path / "france" / "places.yaml").write_text("places:\n  france: {kind: country}\n", encoding="utf-8")
    (tmp_path / "france" / "bordeaux" / "places.yaml").write_text(
        "places:\n  bordeaux: {kind: region, located_in: france}\n", encoding="utf-8")
    graph = load_with_shared(tmp_path)
    assert graph.questions_file("france") == "france"
    assert graph.questions_file("bordeaux") == "france/bordeaux"


def test_closed_zone_set_rejects_an_area_in_two_zones(tmp_path):
    places = {"l": {"kind": "country"}, "a": {"kind": "region", "located_in": "l"},
              "z1": {"kind": "zone"}, "z2": {"kind": "zone"}}
    edges = [{"id": "m1", "type": "ZoneMember", "roles": {"zone": "z1", "area": ["a"]}, "explanation": "x"},
             {"id": "m2", "type": "ZoneMember", "roles": {"zone": "z2", "area": ["a"]}, "explanation": "x"},
             {"id": "s", "type": "ZoneSet", "roles": {"area": "l", "zone": ["z1", "z2"]}, "explanation": "x"}]
    zone_set = load_with_shared(tmp_path, a={"places": places, "edges": edges}).edges["s"]
    assert isinstance(zone_set, ZoneSet) and zone_set.closed is False   # open: fine
    edges[2]["closed"] = True
    with pytest.raises(ValueError, match="two zones"):
        load_with_shared(tmp_path, a={"places": places, "edges": edges})


def test_group_sequence_and_month_checks(tmp_path):
    concepts = {"g": {"kind": "group"}, "x": {"kind": "disease", "group": "g"}}
    assert load_with_shared(tmp_path, a={"concepts": concepts}).get("x", Concept).group == "g"
    with pytest.raises(ValueError, match="not a concept of kind group"):
        load_with_shared(tmp_path, a={"concepts": {**concepts, "g": {"kind": "method"}}})
    with pytest.raises(ValueError, match="needs a rank"):
        step = {"kind": "sparkling_step", "sequence": "p"}
        load_with_shared(tmp_path, a={"concepts": {"p": {"kind": "method"}, "s": step}})
    month = {"id": "m", "type": "Measure", "roles": {"subject": "riesling"}, "quantity": "month", "low": 9, "high": 13,
             "unit": "maand", "explanation": "x"}
    with pytest.raises(ValueError, match="1-12"):
        load_with_shared(tmp_path, a={"edges": [month]})


def test_tree_lookups(tmp_path):
    graph = world(tmp_path)
    assert graph.ancestors("kalkberg") == ["hoogland", "wijnland"] and graph.ancestors("wijnland") == []
    assert graph.parent("kalkberg") == graph.place("hoogland") and graph.parent("wijnland") is None
    assert [p.key for p in graph.children("hoogland")] == ["kalkberg", "steenrijk"]
    assert {p.key for p in graph.descendants("wijnland")} >= {"hoogland", "kalkberg", "rivierdal"}
    assert "kustgebied" not in {p.key for p in graph.descendants("wijnland")}


def test_typed_lookups_and_edge_indexes(tmp_path):
    graph = world(tmp_path)
    assert isinstance(graph.place("hoogland"), Place)
    with pytest.raises(TypeError, match="not a Place"):
        graph.place("alba")
    assert [e.id for e in graph.of_type(Terroir)][:2] == ["wl-soil-kalkberg", "wl-soil-rivierdal"]
    assert [e.id for e in graph.edges_of("alba")] == ["wl-grapes-hoogland"]
    assert graph.edges_of("kalkberg", GrapeSet) == [] and graph.edges_of("kalkberg", Terroir)


def test_graph_from_nodes_and_edges_validates():
    with pytest.raises(ValueError, match="unknown key"):
        Graph({}, {"e": GrapeSet(id="e", explanation="x", area=("nowhere",), grape=("g",))})


def test_a_misconception_slug_must_name_a_node(tmp_path):
    cause = {"id": "wl-cause", "type": "Causation", "roles": {"cause": "graniet", "effect": "klei"},
             "explanation": "Uitleg.", "misconceptions": ["zand", "basalt"]}
    with pytest.raises(ValueError, match="unknown key 'basalt'"):
        world(tmp_path, [cause])
