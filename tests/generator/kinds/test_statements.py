import pytest

from graph.nodes import Factor
from tests.conftest import by_id, edge, generate, generator, places_by_name, questions, world, wrong

MISCONCEPTION = "In de Kalkberg groeit vooral tinta."


@pytest.fixture(scope="module")
def made(tmp_path_factory) -> dict[str, dict]:
    edges = [edge("wl-grapes-kalkberg", "GrapeSet", {"area": "kalkberg", "grape": "alba"},
                  misconceptions=[MISCONCEPTION]),
             edge("wl-style-kalkberg", "AreaStyle", {"area": "kalkberg", "style": "white"})]
    return generate(world(tmp_path_factory.mktemp("facts"), edges), "statement")


def test_one_true_sentence_about_an_area(made):
    q = made["statement:kalkberg"]
    assert q["question"] == "Welke bewering over de Kalkberg is juist?" and q["taxonomy"] == "inzicht"
    true = {"In de Kalkberg wordt veel alba verbouwd.", "Wit is typisch voor de Kalkberg.",
            "In de Kalkberg groeien de druiven onder meer op leisteen.",
            "In de Kalkberg groeien de druiven onder meer op löss."}
    assert q["answer"] in true and not wrong(q) & true
    assert q["nodes"][0] == "kalkberg"


def test_misconceptions_go_first_and_wrong_values_come_from_other_facts(made):
    q = made["statement:kalkberg"]
    assert MISCONCEPTION in wrong(q)
    assert all(d["explanation"].startswith("Onjuist.") for d in q["distractors"])
    # the Laagland has one fact without misconceptions: every wrong sentence would come from the answer's own fact
    assert "statement:laagland" not in made


def test_wrong_soils_need_a_small_area_and_a_far_soil():
    # Médoc – kalkmergel and "Graves: onder meer op klei" are not clearly wrong: the Médoc and the Graves are districts
    gen, qs = generator(), by_id(questions())
    place = places_by_name(gen)
    soils = {n.name.lower(): k for k, n in gen.g.nodes.items() if isinstance(n, Factor) and n.kind == "soil"}
    for q in qs.values():
        for d in q["distractors"]:
            if q["kind"] == "statement" and " groeien de druiven onder meer op " in d["text"]:
                area, tail = q["nodes"][0], d["text"].lower().rstrip(".")
                soil = next(k for n, k in soils.items() if tail.endswith(" " + n))
            elif q["kind"] == "pair-soil":
                left, right = d["text"].lower().split(" – ")
                area, soil = place[left], soils[right]
            else:
                continue
            assert not gen.truth.big(area) and gen.truth.outliers([area], [soil], None), (q["id"], d["text"])
