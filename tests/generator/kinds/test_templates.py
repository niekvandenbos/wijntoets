import pytest

from generator.kinds.templates import TEMPLATES, Template
from graph.edges import GrapeSet
from tests.conftest import edge, generate, split, world, write_facts, wrong


@pytest.fixture(scope="module")
def made(tmp_path_factory) -> dict[str, dict]:
    return generate(world(tmp_path_factory.mktemp("facts")))


def test_one_question_per_template_edge_and_role(made):
    q = made["grape-set:wl-grapes-hoogland"]
    assert q["question"] == "Welke druif wordt veel verbouwd in het Hoogland?" and q["answer"] in {"Alba", "Nera"}
    assert q["explanation"] == "In het Hoogland groeien alba en nera."
    assert q["nodes"] == ["wl-grapes-hoogland", "hoogland", "alba", "nera"]
    assert made["grape-area:wl-grapes-laagland"]["answer"] == "Laagland"
    assert made["pair-soil:vl-soil-kustgebied"]["question"] == "Welke combinatie van gebied en bodem klopt?"
    assert {t.kind for t in TEMPLATES} >= {q["kind"] for q in made.values() if ":wl-" in q["id"] or ":vl-" in q["id"]}


def test_wrong_grapes_come_from_another_country(made):
    # bianca grows 200 km away in Wijnland itself: unstated, not wrong for the Hoogland
    assert wrong(made["grape-set:wl-grapes-hoogland"]) <= {"Ferra", "Gialla", "Rubra", "Tinta"}
    assert "Bianca" not in wrong(made["grape-set:wl-grapes-hoogland"])


def test_several_soils_are_asked_with_not_and_sets(made):
    assert "terroir-soil:wl-soil-kalkberg" not in made   # two soils in the fact: no single "which one"
    q = made["terroir-soil-not:wl-soil-kalkberg"]
    assert q["question"] == "Welke bodem hoort NIET bij de Kalkberg?"
    assert wrong(q) == {"Löss", "Leisteen"} and q["answer"] in {"Graniet", "Zand", "Kalk", "Klei"}
    assert made["terroir-soils:wl-soil-kalkberg"]["answer"] == "Leisteen en löss"


def test_template_roles_are_checked():
    with pytest.raises(ValueError, match="no role"):
        Template("x", GrapeSet, "grap", "?")
    with pytest.raises(ValueError, match="pair"):
        Template("x", GrapeSet, "grape", "?", form="pair")


def test_reverse_questions_only_when_the_grapes_have_one_place(made, tmp_path):
    assert made["grape-area:wl-grapes-hoogland"]["answer"] == "Hoogland"
    # alba also grows in the Kustgebied: "where do alba and nera grow" has no single answer
    elsewhere = generate(world(tmp_path, [edge("vl-grapes-alba", "GrapeSet", {"area": "kustgebied", "grape": "alba"})]))
    assert "grape-area:wl-grapes-hoogland" not in elsewhere and "grape-area:wl-grapes-laagland" in elsewhere


def test_one_soil_is_asked_directly_and_a_regions_soils_never_by_absence(made, tmp_path):
    assert made["terroir-soil:wl-soil-rivierdal"]["answer"] == "Klei"
    # a region's soil list is never complete: no NOT question and no all-wrong soil set
    soils = edge("wl-soil-hoogland", "Terroir", {"area": "hoogland", "factor": ["klei", "zand"]})
    qs = generate(world(tmp_path, [soils]))
    assert not {"terroir-soil:wl-soil-hoogland", "terroir-soil-not:wl-soil-hoogland",
                "terroir-soils:wl-soil-hoogland"} & set(qs)


def test_soil_sets_hold_only_wrong_soils(made):
    q = made["terroir-soils:wl-soil-kalkberg"]
    assert all(not split(d["text"]) & {"leisteen", "löss"} for d in q["distractors"])


def test_pair_rows_are_wrong_facts(made):
    q = made["pair-soil:vl-soil-kustgebied"]
    assert q["answer"] in {"Kustgebied – graniet", "Kustgebied – zand"}
    true = {("Kalkberg", "leisteen"), ("Kalkberg", "löss"), ("Rivierdal", "klei"), ("Bergstreek", "kalk")}
    for d in q["distractors"]:
        area, soil = d["text"].split(" – ")
        assert area != "Kustgebied" and (area, soil) not in true


def test_hand_picked_distractors_and_misconceptions_go_first(tmp_path):
    edges = [edge("wl-flagship", "Flagship", {"area": "hoogland", "grape": "alba"}, distractors=["bianca"]),
             edge("wl-cause", "Causation", {"cause": "meer", "effect": "mist", "context": "kalkberg"},
                  misconceptions=["Door de zure grond.", "Door de droge wind."])]
    qs = generate(world(tmp_path, edges, factors={"meer": {"kind": "location"}, "mist": {"kind": "climate"}}))
    assert "Bianca" in wrong(qs["flagship:wl-flagship"])   # same country: never picked without the hand
    # only misconceptions, without their period (the answer has none either)
    assert wrong(qs["cause:wl-cause"]) == {"Door de zure grond", "Door de droge wind"}


def test_styles_count_with_their_parts(tmp_path):
    edges = [edge("wl-style-alba", "GrapeStyle", {"grape": "alba", "style": "white-sweet"}),
             edge("wl-style-rivierdal", "AreaStyle", {"area": "rivierdal", "style": "white"}),
             edge("wl-style-kalkberg", "AreaStyle", {"area": "kalkberg", "style": ["white", "red"]})]
    qs = generate(world(tmp_path, edges, styles={"rose": {"name": "rosé", "color": "rose"}}))
    q = qs["grape-style:wl-style-alba"]
    assert q["answer"] == "Zoete witte wijn" and wrong(q) == {"Rood", "Rosé"}   # never its parts wit or zoet
    assert wrong(qs["area-style:wl-style-rivierdal"]) == {"Rood", "Rosé"}       # one stated colour: others are wrong
    assert "area-style:wl-style-kalkberg" not in qs   # red and white: rosé is unknown there, not wrong


def test_claim_within_takes_wrong_options_from_inside(tmp_path):
    edges = [edge("wl-best-kalkberg", "Claim", {"subject": "kalkberg", "trait": "best", "within": "hoogland"}),
             edge("wl-prestige-kalkberg", "Claim", {"subject": "kalkberg", "trait": "prestige", "within": "wijnland"})]
    factors = {"best": {"name": "beste gebied", "kind": "trait"},
               "prestige": {"name": "meeste aanzien", "kind": "trait"}}
    qs = generate(world(tmp_path, edges, factors=factors))
    assert "claim-within:wl-best-kalkberg" not in qs   # the Hoogland holds one other area: too few
    q = qs["claim-within:wl-prestige-kalkberg"]
    assert q["question"] == "Wat is binnen Wijnland het meeste aanzien?" and q["answer"] == "Kalkberg"
    assert wrong(q) <= {"Steenrijk", "Rivierdal", "Moerasgrond", "Hoogland", "Laagland", "Zandvlakte", "Oostrand"}


# General facts: causes without a place and remedies, each in a shared topic file
TERROIR = {
    "factors": {"terrassen": {"kind": "location"}, "minder-erosie": {"name": "minder erosie", "kind": "trait"},
                "wind": {"kind": "climate"}, "drogere-druiven": {"name": "drogere druiven", "kind": "trait"},
                "zon": {"kind": "climate"}, "rijpere-druiven": {"name": "rijpere druiven", "kind": "trait"}},
    "edges": [edge("cause-terrassen", "Causation", {"cause": "terrassen", "effect": "minder-erosie"},
                   misconceptions=["Door de wind.", "Door de zon."]),
              edge("cause-wind", "Causation", {"cause": "wind", "effect": "drogere-druiven"}),
              edge("cause-zon", "Causation", {"cause": "zon", "effect": "rijpere-druiven"})],
}
VITICULTURE = {
    "concepts": {"oidium": {"kind": "disease"}, "meeldauw": {"kind": "disease"}, "snoeien": {"kind": "viticulture"},
                 "zwavel": {"name": "spuiten met zwavel", "kind": "viticulture"},
                 "koper": {"name": "spuiten met koper", "kind": "viticulture"},
                 "koel-klimaat": {"name": "koel klimaat", "kind": "viticulture"},
                 "trage-rijping": {"name": "trage rijping", "kind": "viticulture"}},
    "edges": [edge("vt-remedy-oidium", "Remedy", {"problem": "oidium", "remedy": "zwavel"}),
              edge("vt-remedy-meeldauw", "Remedy", {"problem": "meeldauw", "remedy": "koper"}),
              edge("vt-cause-cool", "Causation", {"cause": "koel-klimaat", "effect": "trage-rijping"})],
}
WINEMAKING = {
    "concepts": {"oxidatie": {"kind": "winemaking"}, "filteren": {"kind": "winemaking"},
                 "sulfiet": {"name": "toevoegen van sulfiet", "kind": "winemaking"},
                 "gas": {"name": "afdekken met gas", "kind": "winemaking"},
                 "eik": {"name": "rijping op nieuw eikenhout", "kind": "winemaking"},
                 "staal": {"name": "rijping op staal", "kind": "winemaking"},
                 "kou": {"name": "koude gisting", "kind": "winemaking"}},
    "aromas": {"vanille": {"depth": 3}, "fris-fruit": {"name": "fris fruit", "depth": 3}, "peer": {"depth": 3}},
    "edges": [edge("wm-remedy-oxidatie", "Remedy", {"problem": "oxidatie", "remedy": ["sulfiet", "gas"]}),
              edge("wm-cause-eik", "Causation", {"cause": "eik", "effect": "vanille"},
                   misconceptions=["Door de koude gisting.", "Door de rijping op staal."]),
              edge("wm-cause-staal", "Causation", {"cause": "staal", "effect": "fris-fruit"}),
              edge("wm-cause-kou", "Causation", {"cause": "kou", "effect": "peer"})],
}


@pytest.fixture(scope="module")
def general(tmp_path_factory) -> dict[str, dict]:
    folder = tmp_path_factory.mktemp("facts")
    write_facts(folder, {"_terroir.yaml": TERROIR, "_viticulture.yaml": VITICULTURE, "_winemaking.yaml": WINEMAKING})
    return generate(world(folder))


def test_general_causes_are_asked_without_a_place(general):
    q = general["cause-effect-general:cause-terrassen"]
    assert q["question"] == "Wat is een gevolg van terrassen?" and q["answer"] == "Minder erosie"
    assert wrong(q) == {"Drogere druiven", "Rijpere druiven"}   # effects of its own topic: not "trage rijping"
    assert general["cause-general:cause-terrassen"]["answer"] == "Terrassen"


def test_aroma_effects_take_aromas_as_wrong_options(general):
    q = general["cause-effect-general:wm-cause-eik"]
    assert q["question"] == "Welk aroma krijgt een wijn door rijping op nieuw eikenhout?"
    assert q["answer"] == "Vanille" and wrong(q) == {"Fris fruit", "Peer"}
    assert general["cause-general:wm-cause-eik"]["question"] == "Waardoor krijgt een wijn tonen van vanille?"


def test_remedies_take_options_of_their_own_topic(general):
    q = general["remedy:vt-remedy-oidium"]
    assert q["question"] == "Wat helpt tegen oidium?" and q["answer"] == "Spuiten met zwavel"
    oxidation = general["remedy:wm-remedy-oxidatie"]
    assert oxidation["answer"] in {"Toevoegen van sulfiet", "Afdekken met gas"}
    assert not wrong(oxidation) & {"Spuiten met zwavel", "Spuiten met koper", "Snoeien"}   # a cellar problem
