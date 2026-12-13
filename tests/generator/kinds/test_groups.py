import pytest

from tests.conftest import edge, generate, world, wrong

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


def test_group_explanation_and_too_few_wrong_options(made, tmp_path):
    assert made["group:plagen"]["explanation"] == "Bij plagen horen phylloxera en wespen."
    concepts = {"schimmels": {"kind": "group"}, "plagen": {"kind": "group"},
                "meeldauw": {"kind": "disease", "group": "schimmels"},
                "grijsrot": {"kind": "disease", "group": "schimmels"},
                "phylloxera": {"kind": "disease", "group": "plagen"}}
    qs = generate(world(tmp_path, concepts=concepts))
    assert "group:schimmels" not in qs   # one pest: too few wrong options
    assert qs["group:plagen"]["explanation"] == "Bij plagen hoort phylloxera."


def test_open_zone_set_asks_only_the_zone(tmp_path):
    places = {z: {"name": z, "kind": "zone"} for z in ZONES}
    edges = [edge("wl-zone-noord", "ZoneMember", {"zone": "noordzone", "area": ["hoogland", "kalkberg"]}),
             edge("wl-zone-midden", "ZoneMember", {"zone": "middenzone", "area": ["oostrand", "zandvlakte"]}),
             edge("wl-zone-zuid", "ZoneMember", {"zone": "zuidzone", "area": ["laagland", "rivierdal"]}),
             edge("wl-zones", "ZoneSet", {"area": "wijnland", "zone": list(ZONES)})]
    qs = generate(world(tmp_path, edges, places=places))
    assert qs["zone:wl-zones:kalkberg"]["answer"] == "Noordzone"
    assert not [i for i in qs if i.startswith(("zone-member:", "zone-not:", "zone-all:"))]


def test_hemispheres_two_zones_of_countries(tmp_path):
    places = {"wereld": {"kind": "zone", "in_scope": False},
              "noord": {"name": "noordelijk halfrond", "kind": "zone", "article": "het", "preposition": "op"},
              "zuid": {"name": "zuidelijk halfrond", "kind": "zone", "article": "het", "preposition": "op"},
              "zuidland": {"name": "Zuidland", "kind": "country", "lat": -35.0, "lon": 20.0}}
    north = "Wijnland en Verland liggen op het noordelijk halfrond."
    edges = [edge("noord-leden", "ZoneMember", {"zone": "noord", "area": ["wijnland", "verland"]}, explanation=north),
             edge("zuid-leden", "ZoneMember", {"zone": "zuid", "area": "zuidland"}),
             edge("halfronden", "ZoneSet", {"area": "wereld", "zone": ["noord", "zuid"]}, closed=True)]
    qs = generate(world(tmp_path, edges, places=places))
    q = qs["zone-member:zuid"]
    assert q["answer"] == "Zuidland" and wrong(q) == {"Wijnland", "Verland"}
    # the member's own sentence, so plurals read right
    assert all(d["explanation"] == north for d in q["distractors"])
    assert "zone-not:noord" not in qs   # two zones: the same question as zone-member:zuid
    assert "zone-all:noord" not in qs   # no all-of over the countries of the world
