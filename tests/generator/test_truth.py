"""The fairness rules of generator/truth.py on a small hand-made graph: two countries, a region with a subregion,
places far apart and close together."""
import pytest
import yaml

from generator.truth import Truth
from graph.graph import Graph
from tests.conftest import edge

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
                "lake": {"kind": "location"}, "rot": {"kind": "trait"}, "sweet-wine": {"kind": "trait"},
                "hot": {"kind": "climate"}, "hotter": {"kind": "climate", "relative": True},
                "hills": {"kind": "location", "similar": ["slopes"]}, "slopes": {"kind": "location"}},
    "edges": [
        edge("e-local", "GrapeSet", {"area": "sub", "grape": "local"}),
        edge("e-neighbour", "GrapeSet", {"area": "next-door", "grape": "neighbour"}),
        edge("e-southern", "GrapeSet", {"area": "far-same-land", "grape": "southern"}),
        edge("e-foreign", "GrapeSet", {"area": "abroad-region", "grape": "foreign"}),
        edge("e-national", "GrapeSet", {"area": "land", "grape": "national"}),
        edge("e-slate", "Terroir", {"area": "sub", "factor": "slate"}),
        edge("e-granite", "Terroir", {"area": "abroad-region", "factor": "granite"}),
        edge("e-hot", "Terroir", {"area": "abroad-region", "factor": ["hot", "hotter"]}),
        edge("c1", "Causation", {"cause": "lake", "effect": "fog", "context": "sub"}),
        edge("c2", "Causation", {"cause": "fog", "effect": "rot", "context": "sub"}),
        edge("c3", "Causation", {"cause": "rot", "effect": "sweet-wine"}),
        edge("z", "ZoneMember", {"zone": "zone", "area": ["sub", "far-same-land"]}),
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
    # a relative climate only means something next to its own place, however far away that is
    assert truth.not_wrong_here(["sub"], ["hot", "hotter"]) == {"hotter"}


def test_country_grapes_are_right_everywhere_in_the_country(truth):
    assert truth.country_grapes(["sub"]) == {"national"}
    assert truth.country_grapes(["abroad-region"]) == set()


def test_styles_count_with_their_parts(truth):
    assert truth.parts("white-dry") == {"white-dry", "white", "dry"}
    assert truth.nested("white", "white-dry") and not truth.nested("white", "dry")


def test_cause_chain_and_story_of_the_place_are_right(truth):
    edge = truth.g.edges["c1"]
    right = truth.also_correct(edge, "effect", {"cause": ("lake",), "context": ("sub",)})
    assert {"fog", "rot", "sweet-wine"} <= right   # downstream effects count as effects of the lake


def test_zone_mates_overlap(truth):
    assert truth.overlaps("sub", "far-same-land")      # same informal zone
    assert not truth.overlaps("sub", "abroad-region")


def test_big_and_country_of(truth):
    assert truth.big("land") and truth.big("region") and not truth.big("sub")
    assert truth.absence_fair(["sub"]) and not truth.absence_fair(["sub", "region"])
    assert truth.g.country_of("sub") == "land" and truth.g.country_of("zone") is None
    assert truth.g.km("sub", "sub") == 0 and truth.g.km("sub", "local") is None


def test_similar_factors_read_as_the_same_both_ways(truth):
    assert truth.similar({"hills"}) == {"slopes"} and truth.similar({"slopes"}) == {"hills"}
    assert truth.similar({"slate"}) == set()
