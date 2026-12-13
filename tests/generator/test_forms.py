from dataclasses import replace
from typing import Any

from generator import Generator
from generator.build import Draft
from generator.forms import as_misconceptions, as_order, as_set
from tests.conftest import split, world


def draft(**changes: Any) -> Draft:
    """A question about two white grapes of the hand-made world."""
    base = Draft(id="test:x", kind="test", file="wijnland", text="Vraag?", answers=["alba", "bianca"],
                 wrong=["ferra", "gialla", "rubra", "tinta"], explanation="Uitleg.", nodes=[])
    return replace(base, **changes)


def test_set_form_on_a_small_graph(tmp_path):
    gen = Generator(world(tmp_path))
    assert as_set(gen, draft(answers=["alba"])) is None   # one member: no set
    made_set = as_set(gen, draft())
    assert made_set is not None
    made = gen.build(made_set)
    assert made is not None
    q = made[1]
    assert q.answer == "Alba en bianca"
    kept = [split(d.text) & {"alba", "bianca"} for d in q.distractors]
    assert all(len(k) == 1 for k in kept) and kept[0] != kept[1]   # each wrong set keeps a different true member


def test_order_form_swaps_neighbours(tmp_path):
    gen = Generator(world(tmp_path))
    made = gen.build(as_order(gen, draft(answers=[], wrong=[]), ["kalkberg", "steenrijk", "rivierdal"]))
    assert made is not None
    q = made[1]
    assert q.answer == "Kalkberg, Steenrijk, Rivierdal"
    assert {d.text for d in q.distractors} == {"Steenrijk, Kalkberg, Rivierdal", "Kalkberg, Rivierdal, Steenrijk"}


def test_misconceptions_form_needs_two(tmp_path):
    graph = world(tmp_path)
    gen = Generator(graph)
    edge = graph.edges["wl-soil-kalkberg"]
    assert as_misconceptions(gen, draft(answers=["leisteen"]), edge) is None
    told = edge.model_copy(update={"misconceptions": ("Door de wind.", "Door de regen.")})
    made_draft = as_misconceptions(gen, draft(answers=["leisteen"]), told)
    assert made_draft is not None
    made = gen.build(made_draft)
    assert made is not None
    assert {d.text for d in made[1].distractors} == {"Door de wind", "Door de regen"}
