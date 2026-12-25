from dataclasses import replace
from typing import Any

import pytest

from generator import Generator
from generator.build import Draft
from graph.graph import GENERAL
from tests.conftest import edge, generate, world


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


def test_out_of_scope_places_get_no_questions(tmp_path):
    places = {"buitenland": {"name": "Buitenland", "kind": "subregion", "located_in": "hoogland", "lat": 49.2,
                             "lon": 15.1, "in_scope": False}}
    edges = [edge("wl-grapes-buitenland", "GrapeSet", {"area": "buitenland", "grape": "alba"})]
    assert not [i for i in generate(world(tmp_path, edges, places=places)) if "buitenland" in i]


def test_kept_distractors_that_read_the_same_are_repicked(tmp_path):
    factors = {k: {"kind": "climate", "name": n} for k, n in
               [("heet", "heet klimaat"), ("zwoel", "zwoele zomers"), ("guur", "gure wind"), ("nat", "natte herfst")]}
    draft = Draft(id="t:x", kind="t", file="wijnland", text="?", answers=["nat"], wrong=["heet", "zwoel", "guur"],
                  explanation="", nodes=["nat"])
    built = Generator(world(tmp_path / "a", factors=factors)).build(replace(draft, wrong=["heet", "zwoel"]))
    assert built is not None
    similar = factors | {"zwoel": factors["zwoel"] | {"similar": ["heet"]}}
    again = Generator(world(tmp_path / "b", factors=similar), previous={"t:x": built[1]}).build(draft)
    assert again is not None
    texts = [d.text for d in again[1].distractors]
    assert "Gure wind" in texts and len(texts) == 2
