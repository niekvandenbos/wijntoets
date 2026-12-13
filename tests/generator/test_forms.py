from dataclasses import replace
from typing import Any

from generator import Generator
from generator.build import Draft
from generator.forms import as_misconceptions, as_order, as_set
from generator.kinds.templates import TEMPLATES
from graph.nodes import Factor
from tests.conftest import by_id, generator, options, places_by_name, questions, split, world

SET_KINDS = {t.kind for t in TEMPLATES if t.form == "set"} | {"contains-all"}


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


def test_set_distractors_keep_one_true_member():
    q = by_id(questions())["grape-set-all:at-grapes-steiermark"]
    answer = split(q["answer"])
    assert answer <= {"welschriesling", "sauvignon blanc", "muscat", "chardonnay"}
    kept = [split(d["text"]) & answer for d in q["distractors"]]
    assert all(len(k) == 1 for k in kept) and kept[0] != kept[1]


def test_counting_set_members_never_gives_the_answer_away():
    """A one-swap set leaks: the answer is exactly the members seen in two options. Every option must score the same
    when each member counts how many options hold it."""
    qs = [q for q in by_id(questions()).values() if q["kind"] in SET_KINDS]
    assert {q["kind"] for q in qs} >= {"crossing-parents", "grape-set-all", "terroir-soils"}
    for q in qs:
        opts = [split(q["answer"]), *(split(d["text"]) for d in q["distractors"])]
        count = {x: sum(x in o for o in opts) for o in opts for x in o}
        scores = [sorted(count[x] for x in o) for o in opts]
        assert scores[0] == scores[1] == scores[2], (q["id"], opts)


def test_soil_sets_hold_only_wrong_soils():
    graph = generator().g
    for q in (q for q in by_id(questions()).values() if q["kind"] == "terroir-soils"):
        edge = graph.edges[q["id"].split(":", 1)[1]]
        true = {graph.nodes[k].name.lower() for k in edge.roles["factor"]}
        assert all(not split(d["text"]) & true for d in q["distractors"]), q["id"]


def test_pair_rows_are_wrong_facts():
    qs = by_id(questions())
    q = qs["pair-soil:at-soil-kremstal"]
    assert q["answer"] == "Kremstal – löss"
    for d in q["distractors"]:
        area, soil = d["text"].split(" – ")
        assert area != "Kremstal" and soil != "löss"
        assert (area, soil) not in {("Niederösterreich", "löss"), ("Kamptal", "löss"), ("Wachau", "graniet")}


def test_pair_rows_never_nest_areas():
    gen = generator()
    by_name = places_by_name(gen)
    for q in by_id(questions()).values():
        if q["kind"].startswith("pair-"):
            areas = [by_name[t.split(" – ")[0].lower()] for t in options(q)]
            assert not any(gen.truth.related(a, b) for a in areas for b in areas if a != b), q["id"]


def test_wrong_soils_come_from_far_away():
    # a soil from next door (gneis/graniet of the Wachau for the Kamptal) may grow there too: never "wrong"
    gen = generator()
    by_name = {n.name.lower(): k for k, n in gen.g.nodes.items()}
    for q in by_id(questions()).values():
        if q["kind"] == "pair-soil":
            for d in q["distractors"]:
                area, soil = (by_name[x.lower()] for x in d["text"].split(" – "))
                assert gen.truth.outliers([area], [soil], None), (q["id"], d["text"])


def test_multi_cause_options_have_equal_size():
    gen = generator()
    names = sorted((n.name for n in gen.g.nodes.values() if isinstance(n, Factor)), key=len, reverse=True)

    def count(text: str) -> int:
        """How many cause names an option holds (longest names first, so "dag en nacht" stays one)."""
        text, n = text.lower(), 0
        for name in names:
            if name.lower() in text:
                text, n = text.replace(name.lower(), ""), n + 1
        return n
    for q in by_id(questions()).values():
        if q["kind"] == "cause" and count(q["answer"]) > 1:
            assert len({count(o) for o in options(q)}) == 1, q["id"]


