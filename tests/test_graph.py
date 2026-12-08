import pathlib
import shutil

import pytest
import yaml

from graph import model as m
from graph.loader import Graph

SHARED = pathlib.Path(__file__).parent.parent / "facts" / "_shared.yaml"


def load(tmp_path, **files):
    """Load the shared facts plus extra yaml files given as name=dict."""
    shutil.copy(SHARED, tmp_path / "_shared.yaml")
    for name, data in files.items():
        (tmp_path / f"{name}.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return Graph.load(tmp_path)


def test_shared_facts_load(tmp_path):
    graph = load(tmp_path)
    assert graph.grape("riesling").style == "white"
    assert graph.style("white").color is m.Color.WHITE


def test_unknown_reference_and_wrong_type_fail(tmp_path):
    with pytest.raises(ValueError, match="unknown key"):
        load(tmp_path, a={"grapes": {"x": {"style": "nope"}}})
    with pytest.raises(ValueError, match="expected Place"):  # a synonym 'where' must be a Place
        load(tmp_path, b={"synonyms": {"riesling": [{"name": "y", "where": ["chardonnay"]}]}})


def test_places_form_a_tree_without_cycles(tmp_path):
    places = {"a": {"kind": "region", "located_in": "b"}, "b": {"kind": "region", "located_in": "a"}}
    with pytest.raises(ValueError, match="cycle"):
        load(tmp_path, a={"places": places})


def test_edge_roles_and_types_are_checked(tmp_path):
    land = {"places": {"l": {"kind": "country"}}}
    ok = {"id": "e", "type": "GrapeSet", "roles": {"area": "l", "grape": ["riesling"]}, "explanation": "x"}
    assert load(tmp_path, a={**land, "edges": [ok]}).edges_of("riesling")
    with pytest.raises(ValueError, match="unknown role"):
        load(tmp_path, a={**land, "edges": [{**ok, "roles": {"place": "l", "area": "l", "grape": ["riesling"]}}]})
    with pytest.raises(ValueError, match="expected Place"):
        load(tmp_path, a={**land, "edges": [{**ok, "roles": {"area": "riesling", "grape": "riesling"}}]})


def test_zone_is_not_a_parent(tmp_path):
    places = {"z": {"kind": "zone"}, "q": {"kind": "region", "located_in": "z"}}
    with pytest.raises(ValueError, match="zone"):
        load(tmp_path, a={"places": places})


def test_style_shares_must_point_at_styles_and_fit(tmp_path):
    with pytest.raises(ValueError, match="expected Style"):
        load(tmp_path, a={"places": {"l": {"kind": "country", "style_shares": {"riesling": 0.5}}}})
    with pytest.raises(ValueError, match="more than 1"):
        load(tmp_path, a={"places": {"l": {"kind": "country", "style_shares": {"white": 0.8, "red": 0.8}}}})


def test_unknown_section_and_bad_field_name_the_file(tmp_path):
    with pytest.raises(ValueError, match=r"a\.yaml: unknown section"):
        load(tmp_path, a={"grape": {"x": {"style": "white"}}})
    (tmp_path / "b").mkdir()
    with pytest.raises(ValueError, match=r"b\.yaml: grapes\.x: .*stlye"):
        load(tmp_path / "b", b={"grapes": {"x": {"stlye": "white"}}})


def test_required_roles_and_edge_types(tmp_path):
    land = {"places": {"l": {"kind": "country"}}}
    with pytest.raises(ValueError, match="missing required role"):
        load(tmp_path, a={**land, "edges": [{"id": "e", "type": "GrapeSet", "roles": {"grape": "riesling"},
                                             "explanation": "x"}]})
    with pytest.raises(ValueError, match="unknown edge type"):
        load(tmp_path, a={**land, "edges": [{"id": "e", "type": "Nope", "roles": {}, "explanation": "x"}]})


def test_keys_are_ascii_slugs(tmp_path):
    with pytest.raises(ValueError, match="slugs"):
        load(tmp_path, a={"places": {"Wachau": {"kind": "country"}}})


def test_folder_decides_country(tmp_path):
    (tmp_path / "austria").mkdir()
    (tmp_path / "austria" / "places.yaml").write_text("places:\n  austria: {kind: country}\n", encoding="utf-8")
    graph = load(tmp_path)
    assert graph.country("austria") == "austria"
    assert graph.country("riesling") == "general/grapes"   # _shared.yaml


def test_region_folder_inside_country(tmp_path):
    (tmp_path / "france" / "bordeaux").mkdir(parents=True)
    (tmp_path / "france" / "places.yaml").write_text("places:\n  france: {kind: country}\n", encoding="utf-8")
    (tmp_path / "france" / "bordeaux" / "places.yaml").write_text(
        "places:\n  bordeaux: {kind: region, located_in: france}\n", encoding="utf-8")
    graph = load(tmp_path)
    assert graph.country("france") == "france"
    assert graph.country("bordeaux") == "france/bordeaux"


def test_duplicate_key_in_one_file_is_rejected(tmp_path):
    (tmp_path / "a.yaml").write_text("grapes:\n  gamay: {style: red}\n  gamay: {style: white}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate key"):
        load(tmp_path)


def test_closed_zone_set_rejects_an_area_in_two_zones(tmp_path):
    places = {"l": {"kind": "country"}, "a": {"kind": "region", "located_in": "l"},
              "z1": {"kind": "zone"}, "z2": {"kind": "zone"}}
    edges = [{"id": "m1", "type": "ZoneMember", "roles": {"zone": "z1", "area": ["a"]}, "explanation": "x"},
             {"id": "m2", "type": "ZoneMember", "roles": {"zone": "z2", "area": ["a"]}, "explanation": "x"},
             {"id": "s", "type": "ZoneSet", "roles": {"area": "l", "zone": ["z1", "z2"]}, "explanation": "x"}]
    assert load(tmp_path, a={"places": places, "edges": edges}).edges["s"].closed is False   # open: fine
    edges[2]["closed"] = True
    with pytest.raises(ValueError, match="two zones"):
        load(tmp_path, a={"places": places, "edges": edges})


def test_measure_numbers_and_one_unit_per_quantity(tmp_path):
    ok = {"id": "m1", "type": "Measure", "roles": {"subject": "riesling"}, "quantity": "temperature", "low": 12,
          "high": 18, "unit": "°C", "explanation": "x"}
    assert load(tmp_path, a={"edges": [ok]}).edges["m1"].high == 18
    with pytest.raises(ValueError, match="larger number high"):
        load(tmp_path, a={"edges": [{**ok, "high": 10}]})
    with pytest.raises(ValueError, match="quantity slug, a unit"):
        load(tmp_path, a={"edges": [{**ok, "unit": ""}]})
    with pytest.raises(ValueError, match="measured in"):
        load(tmp_path, a={"edges": [ok, {**ok, "id": "m2", "unit": "°F"}]})


def test_causation_takes_concepts_and_aromas(tmp_path):
    facts = {"concepts": {"oak": {"kind": "winemaking"}}, "aromas": {"vanilla": {"depth": 3}}}
    edge = {"id": "c", "type": "Causation", "roles": {"cause": "oak", "effect": "vanilla"}, "explanation": "x"}
    assert load(tmp_path, a={**facts, "edges": [edge]}).edges["c"].roles["effect"] == ("vanilla",)
    with pytest.raises(ValueError, match="expected Factor/Concept"):
        load(tmp_path, a={**facts, "edges": [{**edge, "roles": {"cause": "riesling", "effect": "vanilla"}}]})


def test_group_sequence_and_month_checks(tmp_path):
    concepts = {"g": {"kind": "group"}, "x": {"kind": "disease", "group": "g"}}
    assert load(tmp_path, a={"concepts": concepts}).nodes["x"].group == "g"
    with pytest.raises(ValueError, match="not a concept of kind group"):
        load(tmp_path, a={"concepts": {**concepts, "g": {"kind": "method"}}})
    with pytest.raises(ValueError, match="needs a rank"):
        load(tmp_path, a={"concepts": {"p": {"kind": "method"}, "s": {"kind": "step", "sequence": "p"}}})
    month = {"id": "m", "type": "Measure", "roles": {"subject": "riesling"}, "quantity": "month", "low": 9, "high": 13,
             "unit": "maand", "explanation": "x"}
    with pytest.raises(ValueError, match="1-12"):
        load(tmp_path, a={"edges": [month]})


def test_profile_scales_and_aroma_edge(tmp_path):
    grape = {"g": {"style": "white", "profile": {"acidity": 9}}}
    assert load(tmp_path, a={"grapes": grape}).nodes["g"].profile == {"acidity": 9}
    with pytest.raises(ValueError, match="values 0-10"):
        load(tmp_path, a={"grapes": {"g": {"style": "white", "profile": {"zuur": 9}}}})
    with pytest.raises(ValueError, match="values 0-10"):
        load(tmp_path, a={"grapes": {"g": {"style": "white", "profile": {"acidity": 11}}}})
    edge = {"id": "h", "type": "HasAroma", "roles": {"subject": "riesling", "aroma": "lime"}, "explanation": "x"}
    with pytest.raises(ValueError, match="expected Aroma"):
        load(tmp_path, a={"edges": [{**edge, "roles": {"subject": "riesling", "aroma": "white"}}]})
