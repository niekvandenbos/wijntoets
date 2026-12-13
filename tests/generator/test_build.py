from dataclasses import replace
from typing import Any

import pytest

from generator import Generator
from generator.build import Draft, term_of
from graph.graph import GENERAL
from tests.conftest import by_id, generator, questions, world


def draft(**changes: Any) -> Draft:
    """A grape question about the Hoogland of the hand-made world."""
    base = Draft(id="test:hoogland", kind="test", file="wijnland", text="Welke druif groeit in het Hoogland?",
                 answers=["alba"], wrong=["ferra", "gialla", "rubra"], explanation="Uitleg.",
                 nodes=["hoogland", "alba"])
    return replace(base, **changes)


def test_build_picks_answer_and_distractors(tmp_path):
    gen = Generator(world(tmp_path))
    made = gen.build(draft())
    assert made is not None
    file, q = made
    assert file == "wijnland" and q.answer == "Alba" and q.kind == "test"
    assert {d.text for d in q.distractors} <= {"Ferra", "Gialla"}   # Rubra is red: white wrong options rank first
    assert q.topic == "Wijnland – Hoogland" and q.exam_term == "4.3" and q.taxonomy == "kennis"
    assert all(d.explanation for d in q.distractors)


def test_a_form_needs_the_explanation_as_text():
    assert draft().with_options([("alba",)], [], str, str).answers == [("alba",)]
    with pytest.raises(TypeError, match="explanation as text"):
        draft(explanation=str.upper).with_options([("alba",)], [], str, str)


def test_build_skips_unfair_questions(tmp_path):
    gen = Generator(world(tmp_path))
    assert gen.build(draft(text="Groeit alba in het Hoogland?")) is None    # the question names the answer
    assert gen.build(draft(wrong=["ferra"])) is None                       # too few wrong options
    assert gen.build(draft(exclude={"ferra", "gialla"})) is None           # the rest is also right
    assert gen.build(draft(avoid=("alb",))) is None                        # the answer repeats the term


def test_build_uses_labels_explanation_functions_and_general_file(tmp_path):
    gen = Generator(world(tmp_path))
    made = gen.build(draft(file=GENERAL, label=lambda k: f"druif {k}", explanation=lambda a: f"Het is {a}.",
                           pick=lambda qid, a, cands, file: sorted(cands)[:2]))
    assert made is not None
    file, q = made
    assert file == GENERAL and q.answer == "Druif alba" and q.explanation == "Het is alba."
    assert [d.text for d in q.distractors] == ["Druif ferra", "Druif gialla"]


def test_out_of_scope_places_get_no_questions():
    ids = by_id(questions())
    assert not [i for i in ids if "weinviertel" in i or "carnuntum" in i or i.endswith(":wien")]


def test_metadata_and_distractor_explanations():
    qs = by_id(questions())
    q = qs["terroir-soil-not:at-soil-wachau"]
    assert q["exam_term"] == "2c.3" and q["topic"] == "Oostenrijk – Niederösterreich"
    assert all(d["explanation"] for d in q["distractors"])
    assert qs["largest:austria"]["date_sensitive"] is True
    assert qs["statement:wachau"]["taxonomy"] == "inzicht"


def test_definitions_take_the_exam_term_of_their_topic():
    qs = by_id(questions())
    assert qs["definition:downy-mildew"]["exam_term"] == "2b.3"   # from its fact (vt-cause-humid-diseases)
    assert qs["definition:winter-pruning"]["exam_term"] == "2a.3"  # no fact: the topic's first term
    assert qs["definition:cuve-close"]["exam_term"] == "3b.3" and qs["definition:aop"]["exam_term"] == "5a.3"
    assert term_of(generator().g, "downy-mildew") == "2b.3"
