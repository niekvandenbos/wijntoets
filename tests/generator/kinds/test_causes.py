import pytest

from tests.conftest import edge, generate, world, wrong


@pytest.fixture(scope="module")
def made(tmp_path_factory) -> dict[str, dict]:
    edges = [edge("wl-cause-1", "Causation", {"cause": "meer", "effect": "mist", "context": "kalkberg"}),
             edge("wl-cause-2", "Causation", {"cause": "mist", "effect": "edelrot", "context": "kalkberg"}),
             # zon gives warmte and rijpheid, warmte gives rijpheid
             edge("wl-cause-3", "Causation",
                  {"cause": "zon", "effect": ["warmte", "rijpheid"], "context": "rivierdal"}),
             edge("wl-cause-4", "Causation", {"cause": "warmte", "effect": "rijpheid", "context": "rivierdal"}),
             # far away in Verland: their effects are fair wrong options
             edge("vl-cause-5", "Causation", {"cause": "wind", "effect": "droogte", "context": "kustgebied"}),
             edge("vl-cause-6", "Causation", {"cause": "kou", "effect": "zuur", "context": "bergstreek"})]
    factors = {"meer": {"kind": "location"}, "mist": {"kind": "climate"}, "edelrot": {"kind": "trait"},
               "zon": {"kind": "climate"}, "warmte": {"kind": "climate"}, "rijpheid": {"kind": "trait"},
               "wind": {"kind": "climate"}, "droogte": {"kind": "trait"}, "kou": {"kind": "climate"},
               "zuur": {"kind": "trait"}}
    return generate(world(tmp_path_factory.mktemp("facts"), edges, factors=factors))


def test_effects_further_down_the_chain_are_no_distractors(made):
    q = made["cause-effect:wl-cause-1"]
    assert q["question"] == "Wat is in de Kalkberg het gevolg van meer?" and q["answer"] == "Mist"
    assert "Edelrot" not in wrong(q)   # the lake causes the rot too, through the fog


def test_other_effects_of_the_same_cause_are_no_distractors(made):
    q = made["cause-effect:wl-cause-3"]
    assert q["answer"] == "Warmte" and "Rijpheid" not in wrong(q)
