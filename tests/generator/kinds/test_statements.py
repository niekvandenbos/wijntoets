import pytest

from tests.conftest import edge, generate, world, wrong

MISCONCEPTION = "In de Kalkberg wordt veel tinta verbouwd."   # the fact's sentence with its hand-picked wrong grape


@pytest.fixture(scope="module")
def made(tmp_path_factory) -> dict[str, dict]:
    edges = [edge("wl-grapes-kalkberg", "GrapeSet", {"area": "kalkberg", "grape": "alba"},
                  misconceptions=["tinta"]),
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
