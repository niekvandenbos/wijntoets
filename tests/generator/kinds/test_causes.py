import pytest

from graph.edges import Causation
from tests.conftest import by_id, edge, generate, generator, questions, world, wrong


@pytest.fixture(scope="module")
def made(tmp_path_factory) -> dict[str, dict]:
    edges = [edge("wl-cause-1", "Causation", {"cause": "meer", "effect": "mist", "context": "kalkberg"}),
             edge("wl-cause-2", "Causation", {"cause": "mist", "effect": "edelrot", "context": "kalkberg"}),
             # zon gives warmte and rijpheid, warmte gives rijpheid: zon → warmte → rijpheid is partly true
             edge("wl-cause-3", "Causation",
                  {"cause": "zon", "effect": ["warmte", "rijpheid"], "context": "rivierdal"}),
             edge("wl-cause-4", "Causation", {"cause": "warmte", "effect": "rijpheid", "context": "rivierdal"})]
    factors = {"meer": {"kind": "location"}, "mist": {"kind": "climate"}, "edelrot": {"kind": "trait"},
               "zon": {"kind": "climate"}, "warmte": {"kind": "climate"}, "rijpheid": {"kind": "trait"}}
    return generate(world(tmp_path_factory.mktemp("facts"), edges, factors=factors), "chain")


def test_chain_of_two_facts_in_one_place(made):
    q = made["chain:wl-cause-1+wl-cause-2"]
    assert q["question"] == "Welke keten van oorzaak en gevolg leidt in de Kalkberg tot edelrot?"
    assert q["answer"] == "Meer → mist → edelrot"
    assert wrong(q) == {"Mist → meer → edelrot", "Meer → edelrot → mist"}   # only the order changes
    assert q["explanation"] == "Uitleg bij wl-cause-1. Uitleg bij wl-cause-2."


def test_no_chain_through_two_effects_of_one_cause(made):
    assert set(made) == {"chain:wl-cause-1+wl-cause-2"}


def test_chain_and_order_distractors():
    qs = by_id(questions())
    chain = qs["chain:at-cause-neusiedlersee-1+at-cause-neusiedlersee-2"]
    assert chain["answer"] == "Ondiep meer dichtbij → herfstmist → edelrot"
    assert "Herfstmist → ondiep meer dichtbij → edelrot" in wrong(chain)
    order = qs["order:at-wachau-categories"]
    assert order["answer"] == "Steinfeder, Federspiel, Smaragd"
    assert all(sorted(d["text"].split(", ")) == sorted(order["answer"].split(", ")) for d in order["distractors"])


def test_chain_options_only_swap_the_order():
    for q in by_id(questions()).values():
        if q["kind"] == "chain":
            steps = sorted(q["answer"].lower().split(" → "))
            assert all(sorted(d["text"].lower().split(" → ")) == steps for d in q["distractors"]), q["id"]


def test_chains_never_put_two_effects_of_one_cause_side_by_side():
    gen, qs = generator(), by_id(questions())
    causation = gen.g.of_type(Causation)
    for q in qs.values():
        if q["kind"] == "chain":
            steps = set(q["nodes"][2:5])
            assert all(len(steps & set(e.roles[r])) < 2 for e in causation for r in ("cause", "effect")), q["id"]
