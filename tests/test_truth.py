"""The fairness rules of generator/truth.py on a small hand-made graph: two countries, a region with a subregion,
places far apart and close together."""
import pytest
import yaml

from generator.kinds.templates import Template
from generator.truth import Truth
from graph import model as m
from graph.loader import Graph

FACTS = {
    "styles": {"white": {"color": "white"}, "dry": {"sweetness": "dry"},
               "white-dry": {"color": "white", "sweetness": "dry", "components": ["white", "dry"]}},
    "places": {
        "land": {"kind": "country", "lat": 48.0, "lon": 15.0},
        "region": {"kind": "region", "located_in": "land", "lat": 48.4, "lon": 15.5},
        "sub": {"kind": "subregion", "located_in": "region", "lat": 48.4, "lon": 15.4},
        "next-door": {"kind": "subregion", "located_in": "region", "lat": 48.45, "lon": 15.6},   # ~15 km from sub
        "far-same-land": {"kind": "region", "located_in": "land", "lat": 46.6, "lon": 15.4},   # ~200 km, same country
        "abroad": {"kind": "country", "lat": 40.0, "lon": -4.0},
        "abroad-region": {"kind": "region", "located_in": "abroad", "lat": 40.0, "lon": -4.0},   # ~1700 km
        "zone": {"kind": "zone"},
    },
    "grapes": {"local": {"style": "white"}, "neighbour": {"style": "white"}, "southern": {"style": "white"},
               "foreign": {"style": "white"}, "national": {"style": "white"}},
    "factors": {"slate": {"kind": "soil"}, "granite": {"kind": "soil"}, "fog": {"kind": "climate"},
                "lake": {"kind": "location"}, "rot": {"kind": "trait"}, "sweet-wine": {"kind": "trait"}},
    "edges": [
        {"id": "e-local", "type": "GrapeSet", "roles": {"area": "sub", "grape": "local"}, "explanation": "x"},
        {"id": "e-neighbour", "type": "GrapeSet", "roles": {"area": "next-door", "grape": "neighbour"}, "explanation": "x"},
        {"id": "e-southern", "type": "GrapeSet", "roles": {"area": "far-same-land", "grape": "southern"}, "explanation": "x"},
        {"id": "e-foreign", "type": "GrapeSet", "roles": {"area": "abroad-region", "grape": "foreign"}, "explanation": "x"},
        {"id": "e-national", "type": "GrapeSet", "roles": {"area": "land", "grape": "national"}, "explanation": "x"},
        {"id": "e-slate", "type": "Terroir", "roles": {"area": "sub", "factor": "slate"}, "explanation": "x"},
        {"id": "e-granite", "type": "Terroir", "roles": {"area": "abroad-region", "factor": "granite"}, "explanation": "x"},
        {"id": "c1", "type": "Causation", "roles": {"cause": "lake", "effect": "fog", "context": "sub"}, "explanation": "x"},
        {"id": "c2", "type": "Causation", "roles": {"cause": "fog", "effect": "rot", "context": "sub"}, "explanation": "x"},
        {"id": "c3", "type": "Causation", "roles": {"cause": "rot", "effect": "sweet-wine"}, "explanation": "x"},
        {"id": "z", "type": "ZoneMember", "roles": {"zone": "zone", "area": ["sub", "far-same-land"]}, "explanation": "x"},
    ],
}


@pytest.fixture(scope="module")
def truth(tmp_path_factory):
    folder = tmp_path_factory.mktemp("facts")
    (folder / "facts.yaml").write_text(yaml.safe_dump(FACTS, allow_unicode=True), encoding="utf-8")
    return Truth(Graph.load(folder))


def test_related_is_inside_or_a_region_around_below_country(truth):
    assert truth.related("sub", "sub") and truth.related("sub", "region")   # a place inside the given one
    assert truth.related("region", "sub")                                    # the region around it
    assert not truth.related("land", "sub")                                  # the country is too broad
    assert not truth.related("next-door", "sub") and not truth.related("local", "sub")


def test_outliers_are_placed_far_away(truth):
    assert truth.outliers(["sub"], ["granite", "slate"], None) == ["granite"]
    assert truth.outliers(["sub"], ["neighbour"], None) == []    # 15 km: may well grow here too
    assert truth.outliers(["sub"], ["fog"], None) == []          # placed nowhere else: unstated, not false


def test_far_needs_distance_and_another_country(truth):
    assert truth.far(("sub",), "foreign")
    assert not truth.far(("sub",), "southern")    # 200 km away, but in the same country
    assert {"neighbour", "southern"} <= truth.not_wrong_here(["sub"], ["neighbour", "southern", "foreign"])
    assert "foreign" not in truth.not_wrong_here(["sub"], ["foreign"])


def test_country_grapes_are_right_everywhere_in_the_country(truth):
    assert truth.country_grapes(["sub"]) == {"national"}
    assert truth.country_grapes(["abroad-region"]) == set()


def test_styles_count_with_their_parts(truth):
    assert truth.parts("white-dry") == {"white-dry", "white", "dry"}
    assert truth.nested("white", "white-dry") and not truth.nested("white", "dry")


def test_cause_chain_and_story_of_the_place_are_right(truth):
    edge = truth.g.edges["c1"]
    right = truth.also_correct(edge, "effect", {"cause": ("lake",), "context": ("sub",)}, superlative=False)
    assert {"fog", "rot", "sweet-wine"} <= right   # downstream effects count as effects of the lake


def test_zone_mates_overlap(truth):
    assert truth.overlaps("sub", "far-same-land")      # same informal zone
    assert not truth.overlaps("sub", "abroad-region")


def test_template_roles_are_checked():
    with pytest.raises(ValueError, match="no role"):
        Template("x", m.GrapeSet, "grap", "?")
    with pytest.raises(ValueError, match="pair"):
        Template("x", m.GrapeSet, "grape", "?", form="pair")
