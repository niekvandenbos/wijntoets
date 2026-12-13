import math
import re

import pytest

from graph.nodes import Place, PlaceKind
from tests.conftest import by_id, generate, generator, options, places_by_name, questions, split, world, wrong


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


def test_structure_rules():
    qs = by_id(questions())
    assert not [i for i in qs if i.startswith("order-size:")]          # only the largest, never a size ranking
    assert "contains:steiermark" not in qs                               # Südsteiermark gives itself away
    place = {n.name: n for n in generator().g.nodes.values() if isinstance(n, Place)}
    for q in qs.values():
        if q["kind"] in ("noordelijkst", "zuidelijkst"):
            a = place[q["answer"]].lat
            for d in q["distractors"]:
                b = place[d["text"]].lat
                assert a is not None and b is not None and abs(a - b) >= 0.3, q["id"]


def test_direction_is_the_main_difference():
    place = {n.name: n for n in generator().g.nodes.values() if isinstance(n, Place)}
    for q in by_id(questions()).values():
        if q["kind"] in ("noordelijkst", "zuidelijkst"):
            a = place[q["answer"]]
            for d in q["distractors"]:
                b = place[d["text"]]
                assert a.lat is not None and a.lon is not None and b.lat is not None and b.lon is not None
                assert abs(a.lon - b.lon) * math.cos(math.radians(a.lat)) <= abs(a.lat - b.lat), q["id"]


def test_direction_compares_places_of_one_kind():
    gen, qs = generator(), by_id(questions())
    place = places_by_name(gen)
    for q in qs.values():
        if q["kind"] in ("noordelijkst", "zuidelijkst"):
            assert len({gen.g.place(place[o.lower()]).kind for o in options(q)}) == 1, q["id"]
    assert "noordelijkst:rhone" not in qs


def test_located_in_never_offers_an_overlapping_region():
    # Zuidwest-Frankrijk spreads around Bordeaux; the Graves shares the left bank with the Médoc
    gen, qs = generator(), by_id(questions())
    place = places_by_name(gen)
    for q in qs.values():
        if q["kind"] == "located-in":
            parent = place[q["answer"].lower()]
            assert not any(gen.truth.overlaps(parent, place[d["text"].lower()]) for d in q["distractors"]), q["id"]
    assert "Zuidwest-Frankrijk" not in wrong(qs["located-in:medoc"])


def test_names_never_give_the_answer_away():
    gen, qs = generator(), by_id(questions())
    place = places_by_name(gen)
    for q in qs.values():
        if q["kind"] == "located-in":
            assert not gen.words.named(q["nodes"][0], place[q["answer"].lower()]), q["id"]
        elif q["kind"] in ("contains", "contains-all"):
            assert not any(gen.words.named(place[x], q["nodes"][0]) for x in split(q["answer"])), q["id"]
        elif q["kind"].startswith("pair-"):
            area, value = q["answer"].lower().split(" – ")
            assert not re.search(rf"\b{re.escape(value)}\b", area), q["id"]
    for gone in ("located-in:nuits-saint-georges", "located-in:macon-villages", "located-in:languedoc",
                 "contains:alsace", "contains-all:languedoc-roussillon", "pair-grape:fr-grapes-muscat-de-rivesaltes"):
        assert gone not in qs


def test_contains_never_offers_the_area_or_a_place_spanning_it():
    # Côtes du Rhône lies in the Rhône without a closer location: it may cover the Noordelijke Rhône too
    gen, qs = generator(), by_id(questions())
    place = places_by_name(gen)
    for q in qs.values():
        if q["kind"] not in ("contains", "contains-all"):
            continue
        p = q["nodes"][0]
        line = [p, *gen.g.ancestors(p)]
        part = {a: gen.g.place(c).kind for c, a in zip(line, line[1:], strict=False)
                if gen.g.place(a).kind is not PlaceKind.COUNTRY}
        inside = {d.key for d in gen.g.descendants(p)}
        for d in q["distractors"]:
            for x in (place[t] for t in split(d["text"])):
                node = gen.g.place(x)
                assert x not in line, (q["id"], x)
                assert x in inside or node.located_in not in part or node.kind is part[node.located_in], (q["id"], x)
    assert "Côtes du Rhône" not in wrong(qs["contains:northern-rhone"])
