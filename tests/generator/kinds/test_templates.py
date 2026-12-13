import pytest

from generator.dutch import cap
from generator.kinds.templates import TEMPLATES, Template
from graph.edges import Causation, GrapeSet
from graph.nodes import Aroma, Concept, Factor, Place
from tests.conftest import by_id, generate, generator, make, questions, world, wrong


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


def test_reverse_questions_only_when_the_place_is_unique(tmp_path):
    graph = generator().g
    qs = by_id(questions())
    for q in qs.values():   # the given grape is linked to the answer area only (or places inside/around it)
        if q["kind"] == "grape-area":
            edge = graph.edges[q["id"].split(":", 1)[1]]
            places = {k for e in graph.edges.values()
                      if e.in_scope and set(e.roles.get("grape", ())) & set(edge.roles["grape"])
                      for k in e.node_keys if isinstance(graph.nodes[k], Place)}
            area = edge.roles["area"][0]
            assert all(p == area or area in graph.ancestors(p) or p in graph.ancestors(area) for p in places), q["id"]
    extra = """grapes:
  test-grape: {style: red}
edges:
  - {id: at-test-unique, type: GrapeSet, roles: {area: kremstal, grape: test-grape}, explanation: "Test."}
"""
    assert make(tmp_path, extra)["grape-area:at-test-unique"]["answer"] == "Kremstal"


def test_several_values_of_one_kind_are_asked_with_not():
    graph = generator().g
    qs = by_id(questions())
    single = {t.kind: t.factor_kind for t in TEMPLATES if t.single}
    for q in qs.values():
        if q["kind"] in single:   # one right value in the fact, else no single question
            edge = graph.edges[q["id"].split(":", 1)[1]]
            asked = [k for k in edge.roles["factor"] if graph.get(k, Factor).kind == single[q["kind"]]]
            assert len(asked) == 1, q["id"]
    assert "terroir-soil:at-soil-burgenland" not in qs and "terroir-soil:at-soil-kremstal" in qs
    # a region's soil list is never complete (Burgenland: "lopen sterk uiteen"), so NOT and all-wrong soil sets are
    # only asked for subregions
    assert "terroir-soil-not:at-soil-burgenland" not in qs and "terroir-soils:at-soil-burgenland" not in qs
    q = qs["terroir-soil-not:at-soil-kamptal"]
    assert q["question"] == "Welke bodem hoort NIET bij het Kamptal?"
    true = {"löss", "kiezel", "rode zandsteen"}
    assert q["answer"].lower() not in true and {d["text"].lower() for d in q["distractors"]} <= true


def test_claim_within_distractors_lie_inside():
    graph = generator().g
    qs = by_id(questions())
    assert "claim-within:at-important-suedsteiermark" not in qs   # the Steiermark has one other area: too few
    by_name = {n.name: k for k, n in graph.nodes.items()}
    for d in qs["claim-within:at-prestige-wachau"]["distractors"]:
        assert "austria" in graph.ancestors(by_name[d["text"]])


def test_hand_picked_distractors_and_misconceptions_go_first(tmp_path):
    extra = """edges:
  - {id: at-test-flagship, type: Flagship, roles: {area: burgenland, grape: blaufraenkisch}, distractors: [merlot],
     explanation: "Test."}
  - {id: at-test-cause, type: Causation, roles: {cause: shallow-lake, effect: noble-rot, context: neusiedlersee},
     misconceptions: ["Door de zure grond.", "Door de droge wind."], explanation: "Test."}
"""
    qs = make(tmp_path, extra)
    assert "Merlot" in wrong(qs["flagship:at-test-flagship"])
    # only misconceptions, without their period (the answer has none either)
    assert wrong(qs["cause:at-test-cause"]) == {"Door de zure grond", "Door de droge wind"}


def test_general_causes_are_asked_without_a_place():
    general = by_id({"general/terroir": questions()["general/terroir"]})
    assert general["cause-effect-general:cause-terraces-erosion"]["answer"] == "Minder erosie"
    assert general["cause-general:cause-terraces-erosion"]["answer"] == "Terrassen"


def test_general_causes_take_wrong_options_from_their_own_topic():
    graph, files = generator().g, questions()
    for name in ("general/viticulture", "general/winemaking"):
        effects = {cap(graph.nodes[k].name) for e in graph.of_type(Causation)
                   if graph.questions_file(e.id) == name and "context" not in e.roles for k in e.roles["effect"]}
        asked = [q for q in files[name] if q.kind == "cause-effect-general" and not q.question.startswith("Welk aroma")]
        assert asked and all(d.text in effects for q in asked for d in q.distractors), name
    # aroma effects: wrong options are aromas (of other general causes), never "zachter zuur" next to vanille
    aromas = {cap(n.name) for n in graph.nodes.values() if isinstance(n, Aroma)}
    oak = by_id(files)["cause-effect-general:wm-cause-new-oak"]
    assert oak["question"] == "Welk aroma krijgt een wijn door de rijping op nieuw eikenhout?"
    assert wrong(oak) <= aromas


def test_remedies():
    qs = by_id(questions())
    remedy = qs["remedy:vt-remedy-oidium"]
    assert remedy["question"] == "Wat helpt tegen oïdium?" and remedy["answer"] == "Spuiten met zwavel"
    oxidation = qs["remedy:wm-remedy-oxidation"]
    assert oxidation["answer"] in {"Toevoegen van sulfiet (SO₂)", "Afdekken met inert gas (zoals stikstof)"}
    vineyard = {cap(n.name) for n in generator().g.nodes.values() if isinstance(n, Concept) and n.kind == "viticulture"}
    assert not wrong(oxidation) & vineyard   # a cellar problem: cellar options only
