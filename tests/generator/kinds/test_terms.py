import pytest

from generator.dutch import cap
from graph.edges import LabelTerm
from graph.nodes import Concept, Level
from tests.conftest import by_id, edge, generate, generator, questions, world, wrong

DEFINITIONS = {"halfdroog": "Met een beetje restsuiker.", "lieflijk": "Met merkbaar restsuiker.",
               "snoei": "Het wegknippen van hout.", "oogst": "Het plukken van de druiven."}


@pytest.fixture(scope="module")
def made(tmp_path_factory) -> dict[str, dict]:
    concepts = {k: {"kind": "label_term" if k in ("halfdroog", "lieflijk") else "method", "definition": text}
                for k, text in DEFINITIONS.items()}
    grapes = {"alba": {"style": "white", "synonyms": [{"name": "witling", "where": ["hoogland"]}]},
              "bianca": {"style": "white", "synonyms": [{"name": "blanca", "where": ["laagland"]}]},
              "gialla": {"style": "white", "synonyms": [{"name": "gele", "where": ["laagland"]}]}}
    edges = [edge("wl-term-halfdroog", "LabelTerm", {"term": "halfdroog", "area": "wijnland", "style": "sweet"}),
             edge("wl-term-lieflijk", "LabelTerm", {"term": "lieflijk", "area": "wijnland", "style": "sweet"})]
    return generate(world(tmp_path_factory.mktemp("facts"), edges, concepts=concepts, grapes=grapes))


def test_definition_options_are_definitions(made):
    q = made["definition:snoei"]
    assert q["question"] == "Wat betekent 'snoei'?" and q["answer"] == "Het wegknippen van hout."
    assert wrong(q) <= {cap(t) for t in DEFINITIONS.values()}


def test_terms_of_the_same_sweetness_are_never_wrong_for_each_other(made):
    assert "Met merkbaar restsuiker." not in wrong(made["definition:halfdroog"])
    assert wrong(made["definition:halfdroog"]) == {"Het wegknippen van hout.", "Het plukken van de druiven."}


def test_local_grape_names(made):
    q = made["synonym:alba:hoogland"]
    assert q["question"] == "Hoe heet alba in het Hoogland?" and q["answer"] == "Witling"
    assert wrong(q) == {"Blanca", "Gele"}   # other local names first
    q = made["synonym-of:alba:hoogland"]
    assert q["question"] == "Welke druif heet in het Hoogland witling?" and q["answer"] == "Alba"
    assert "synonym:gialla:laagland" in made and "synonym:bianca:laagland" in made


def test_definition_never_names_the_term():
    qs = by_id(questions())
    for q in (q for q in qs.values() if q["kind"] == "definition"):
        term = q["question"].split("'")[1].lower()
        assert all(term not in o.lower() for o in [q["answer"], *(d["text"] for d in q["distractors"])]), q["id"]


def test_definitions_never_offer_a_term_of_the_same_sweetness():
    # demi-sec, halbtrocken and feinherb all mean off-dry
    gen, qs = generator(), by_id(questions())
    sweet: dict[str, set] = {}
    for e in gen.g.of_type(LabelTerm):
        for t in e.roles["term"]:
            sweet.setdefault(t, set()).update(gen.g.style(s).sweetness for s in e.roles.get("style", ()))
    by_definition = {cap(n.definition): k for k, n in gen.g.nodes.items()
                     if isinstance(n, (Concept, Level)) and n.definition}
    for q in qs.values():
        if q["kind"] == "definition":
            term = q["id"].split(":", 1)[1]
            for d in q["distractors"]:
                same = sweet.get(by_definition[d["text"]], set()) & sweet.get(term, set()) - {None}
                assert not same, (q["id"], d["text"])
