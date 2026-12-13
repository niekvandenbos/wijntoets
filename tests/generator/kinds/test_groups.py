import json

import pytest

from graph.edges import ZoneMember
from tests.conftest import by_id, edge, generate, generator, questions, world, wrong

ZONES = {"noordzone": ("Hoogland", "Kalkberg"), "middenzone": ("Oostrand", "Zandvlakte"),
         "zuidzone": ("Laagland", "Rivierdal")}


@pytest.fixture(scope="module")
def made(tmp_path_factory) -> dict[str, dict]:
    concepts = {"schimmels": {"kind": "group", "closed": True}, "plagen": {"kind": "group"},
                "meeldauw": {"kind": "disease", "group": "schimmels"},
                "grijsrot": {"kind": "disease", "group": "schimmels"},
                "phylloxera": {"kind": "disease", "group": "plagen"}, "wespen": {"kind": "disease", "group": "plagen"}}
    places = {z: {"name": z, "kind": "zone"} for z in ZONES}
    edges = [edge("wl-zone-noord", "ZoneMember", {"zone": "noordzone", "area": ["hoogland", "kalkberg"]}),
             edge("wl-zone-midden", "ZoneMember", {"zone": "middenzone", "area": ["oostrand", "zandvlakte"]}),
             edge("wl-zone-zuid", "ZoneMember", {"zone": "zuidzone", "area": ["laagland", "rivierdal"]}),
             edge("wl-zones", "ZoneSet", {"area": "wijnland", "zone": list(ZONES)}, closed=True)]
    return generate(world(tmp_path_factory.mktemp("facts"), edges, concepts=concepts, places=places))


def test_group_takes_wrong_options_from_sibling_groups(made):
    q = made["group:schimmels"]
    assert q["question"] == "Wat hoort bij schimmels?" and q["answer"] in {"Meeldauw", "Grijsrot"}
    assert wrong(q) == {"Phylloxera", "Wespen"}
    assert made["group-not:schimmels"]["answer"] in {"Phylloxera", "Wespen"}
    assert made["group-all:schimmels"]["answer"] == "Grijsrot en meeldauw"
    assert "group-not:plagen" not in made and "group-all:plagen" not in made   # open group


def test_zone_questions_of_a_closed_set(made):
    q = made["zone:wl-zones:kalkberg"]
    assert q["question"] == "In welk deel van Wijnland ligt de Kalkberg?"
    assert q["answer"] == "Noordzone" and wrong(q) == {"Middenzone", "Zuidzone"}
    member = made["zone-member:noordzone"]
    assert member["answer"] in ZONES["noordzone"] and not wrong(member) & set(ZONES["noordzone"])
    q = made["zone-not:noordzone"]   # three zones: NOT is a question of its own
    assert q["answer"] not in ZONES["noordzone"] and wrong(q) == set(ZONES["noordzone"])
    assert made["zone-all:zuidzone"]["answer"] == "Laagland en Rivierdal"


def test_zone_sets_ask_the_zone_and_closed_sets_also_not_and_all():
    qs = by_id(questions())
    zone = qs["zone:cl-zones:casablanca"]
    assert zone["answer"] == "Costa" and wrong(zone) == {"Andes", "Entre Cordilleras"}
    assert not any(i.startswith(("zone-not:costa", "zone-all:costa")) for i in qs)   # the Chile set is open
    left, right = {"Hermitage", "Crozes-Hermitage"}, {"Côte-Rôtie", "Condrieu"}
    q = qs["zone-member:rhone-right-bank"]
    assert q["answer"] in right and wrong(q) <= left
    assert "zone-not:rhone-left-bank" not in qs   # two zones: the same question as zone-member:rhone-right-bank
    assert qs["zone-all:rhone-left-bank"]["answer"] == "Crozes-Hermitage en Hermitage"
    # the member's own sentence, so plurals read right; no all-of over the countries of the world
    said = {e.explanation for e in generator().g.of_type(ZoneMember)}
    assert "De Verenigde Staten liggen op het noordelijk halfrond." in said
    assert all(d["explanation"] in said for d in qs["zone-member:southern-hemisphere"]["distractors"])
    assert "zone-all:northern-hemisphere" not in qs
    assert not any("De Verenigde Staten ligt" in json.dumps(q, ensure_ascii=False) for q in qs.values())


def test_groups():
    qs = by_id(questions())
    mandatory = {"Alcoholpercentage", "Allergenen (zoals sulfieten)", "Botteleerder", "Nominale inhoud", "Herkomst"}
    q = qs["group:label-mandatory"]
    assert q["answer"] in mandatory and not wrong(q) & mandatory
    q = qs["group-not:label-mandatory"]
    assert q["answer"] not in mandatory and wrong(q) <= mandatory
    pests = qs["group:pests"]
    assert pests["answer"] == "Phylloxera" and pests["explanation"] == "Bij de plagen hoort phylloxera."
    assert "group-not:pests" not in qs and "group:fungal-diseases" not in qs   # open; one pest: too few wrong options
