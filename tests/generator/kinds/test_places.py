import pytest

from generator import Generator
from tests.conftest import by_id, generate, options, world, wrong


@pytest.fixture(scope="module")
def made(tmp_path_factory) -> dict[str, dict]:
    places = {"hoogland-noord": {"name": "Hoogland-Noord", "kind": "subregion", "located_in": "hoogland"}}
    return generate(world(tmp_path_factory.mktemp("facts"), places=places))


def test_located_in(made):
    q = made["located-in:kalkberg"]
    assert q["question"] == "In welke regio ligt de Kalkberg?" and q["answer"] == "Hoogland"
    assert wrong(q) <= {"Laagland", "Zandvlakte", "Oostrand"}            # other regions only
    assert "located-in:hoogland" not in made                             # the parent is the country
    assert "located-in:hoogland-noord" not in made                       # its name gives the region away


def test_contains_and_contains_all(made):
    q = made["contains:hoogland"]
    assert q["answer"] in {"Kalkberg", "Steenrijk"} and wrong(q) <= {"Rivierdal", "Moerasgrond"}
    assert made["contains-all:laagland"]["answer"] == "Moerasgrond en Rivierdal"
    assert "contains:wijnland" not in made                               # not for a country


def test_largest_compares_only_places_with_a_figure(made):
    q = made["largest:wijnland"]
    assert q["answer"] == "Hoogland" and wrong(q) == {"Laagland", "Zandvlakte"}   # the Oostrand has no hectares
    assert q["date_sensitive"] is True


def test_compass_needs_a_clear_north_south_difference(made):
    assert made["noordelijkst:wijnland"]["answer"] == "Hoogland"
    assert made["zuidelijkst:wijnland"]["answer"] == "Laagland"
    # the Oostrand lies 1° south of the Hoogland but 1.3° east: never an option
    assert all("Oostrand" not in options(made[i]) for i in ("noordelijkst:wijnland", "zuidelijkst:wijnland"))


def test_compass_leaves_out_islands_and_near_latitudes(tmp_path):
    places = {"eiland": {"name": "Eiland", "kind": "island", "located_in": "wijnland", "lat": 52.0, "lon": 15.0},
              "middenland": {"name": "Middenland", "kind": "region", "located_in": "wijnland",
                             "lat": 48.8, "lon": 15.0}}
    qs = generate(world(tmp_path, places=places))
    q = qs["noordelijkst:wijnland"]
    assert q["answer"] == "Hoogland"                 # the island lies further north, but is no option
    assert "Middenland" not in options(q)            # 0.2° south of the answer: too close to call
    assert "Eiland" not in options(qs["zuidelijkst:wijnland"])


def test_a_region_whose_parts_name_it_gets_no_contains(tmp_path):
    places = {"zandvlakte-oost": {"name": "Zandvlakte-Oost", "kind": "subregion", "located_in": "zandvlakte"},
              "zandvlakte-west": {"name": "Zandvlakte-West", "kind": "subregion", "located_in": "zandvlakte"}}
    qs = generate(world(tmp_path, places=places))
    assert not {"contains:zandvlakte", "contains-all:zandvlakte", "located-in:zandvlakte-oost"} & set(qs)


def test_located_in_never_offers_a_region_spreading_around_the_parent(tmp_path):
    # the Westrand's places lie on both sides of the Hoogland: the Kalkberg may well lie in it too
    places = {"westrand": {"name": "Westrand", "article": "de", "kind": "region", "located_in": "wijnland",
                           "lat": 49.0, "lon": 15.2},
              "west-a": {"name": "Westdorp", "kind": "subregion", "located_in": "westrand", "lat": 49.0, "lon": 13.0},
              "west-b": {"name": "Oostdorp", "kind": "subregion", "located_in": "westrand", "lat": 49.0, "lon": 17.4}}
    gen = Generator(world(tmp_path, places=places))
    assert gen.truth.overlaps("hoogland", "westrand") and not gen.truth.overlaps("laagland", "westrand")
    assert "Westrand" not in wrong(by_id(gen.all())["located-in:kalkberg"])


@pytest.mark.parametrize(("other", "asked"), [("laagland", False), ("kalkberg", True)])
def test_contains_never_offers_a_place_spanning_the_area(tmp_path, other, asked):
    # an appellation in the Laagland without a subregion may cover the Rivierdal too: no fair wrong option
    places = {"oeverdorp": {"name": "Oeverdorp", "kind": "appellation", "located_in": "rivierdal"},
              "veendorp": {"name": "Veendorp", "kind": "appellation", "located_in": "moerasgrond"},
              "anderdorp": {"name": "Anderdorp", "kind": "appellation", "located_in": other}}
    qs = generate(world(tmp_path, places=places))
    assert ("contains:rivierdal" in qs) is asked   # Veendorp alone is too few
