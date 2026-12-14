"""Integration suite on the real facts/: regenerating is a no-op, every generated question is well-formed and keeps
the fairness rules, and a few exam-term spot checks. The rules themselves are shown on hand-made graphs in the unit
tests; a content edit should only ever break this file."""
import functools
import math
import re
import shutil

from generator import Generator
from generator.build import term_of
from generator.dutch import cap
from generator.kinds.templates import TEMPLATES
from generator.output import N_DISTRACTORS, Question, read_previous, write
from graph import editor
from graph.edges import AreaStyle, Causation, HasAroma, LabelTerm
from graph.graph import Graph
from graph.nodes import Aroma, Concept, Factor, FactorKind, Grape, Level, Place, PlaceKind, Style
from tests.conftest import FACTS, by_id, options, places_by_name, split

SET_KINDS = {t.kind for t in TEMPLATES if t.form == "set"} | {"contains-all"}


@functools.cache
def generator() -> Generator:
    """The generator over the real facts, made once: generating every country takes seconds."""
    return Generator(Graph.load(FACTS))


@functools.cache
def questions() -> dict[str, list[Question]]:
    """Every question over the real facts by questions file (frozen models: a test can't change what the next one
    sees)."""
    return generator().all()


@functools.cache
def _by_id() -> dict[str, dict]:
    """Every real question by ID, as dicts (made once)."""
    return by_id(questions())


def of_kind(*kinds: str) -> list[dict]:
    """The real questions of these kinds, as dicts."""
    return [q for q in _by_id().values() if q["kind"] in kinds]


# Regeneration and the questions contract


def test_generating_from_committed_output_changes_nothing(tmp_path):
    """The CI check: running the generator on its own output is a no-op."""
    write(questions(), tmp_path)
    before = {p: p.read_text() for p in tmp_path.rglob("*.*")}
    write(Generator(generator().g, read_previous(tmp_path)).all(), tmp_path)
    assert before == {p: p.read_text() for p in tmp_path.rglob("*.*")}


def test_questions_are_well_formed():
    assert questions()
    for q in _by_id().values():
        assert tuple(q) == tuple(Question.model_fields)
        opts = options(q)
        assert len(q["distractors"]) == N_DISTRACTORS and len(set(opts)) == len(opts), q["id"]
        assert all(d["explanation"] for d in q["distractors"]), q["id"]


def test_no_size_ranking():
    assert not [i for i in _by_id() if i.startswith("order-size:")]   # only the largest, never a size ranking


def test_noop_editor_save_keeps_every_real_file_byte_identical(tmp_path):
    facts = shutil.copytree(FACTS, tmp_path / "facts")
    before = {p: p.read_bytes() for p in facts.rglob("*.yaml")}
    graph = Graph.load(facts)
    items = {**graph.nodes, **graph.edges}
    # a save reloads the graph (slow), so not every item: the last one of each type
    for key in {type(v): k for k, v in items.items()}.values():
        editor.save_item(facts, key, editor.item_info(facts, key)["fields"])
    assert {p: p.read_bytes() for p in facts.rglob("*.yaml")} == before


# Exam-term spot checks


def test_exam_terms():
    qs = _by_id()
    assert qs["terroir-soil-not:at-soil-wachau"]["exam_term"] == "2c.3"
    assert qs["definition:downy-mildew"]["exam_term"] == "2b.3"   # from its fact (vt-cause-humid-diseases)
    assert qs["definition:winter-pruning"]["exam_term"] == "2a.3"  # no fact: the topic's first term
    assert qs["definition:cuve-close"]["exam_term"] == "3b.3" and qs["definition:aop"]["exam_term"] == "5a.3"
    assert term_of(generator().g, "downy-mildew") == "2b.3"


# Fairness rules over every generated question


def test_similar_factors_never_appear_next_to_each_other():
    gen = generator()
    by_name = {n.name.lower(): k for k, n in gen.g.nodes.items()}
    for q in _by_id().values():
        answer, *others = [by_name.get(t.lower().removeprefix("een ")) for t in options(q)]
        if answer is None:   # not a node name (a set, row or statement)
            continue
        # in a NOT question the true options may be similar to each other, just not to the wrong answer
        assert not gen.truth.similar({answer}) & set(others), q["id"]


def test_reverse_questions_only_when_the_place_is_unique():
    graph = generator().g
    for q in of_kind("grape-area"):   # the given grape is linked to the answer area only (or places inside/around it)
        edge = graph.edges[q["id"].split(":", 1)[1]]
        places = {k for e in graph.edges.values()
                  if e.in_scope and set(e.roles.get("grape", ())) & set(edge.roles["grape"])
                  for k in e.node_keys if isinstance(graph.nodes[k], Place)}
        area = edge.roles["area"][0]
        assert all(p == area or area in graph.ancestors(p) or p in graph.ancestors(area) for p in places), q["id"]


def test_several_values_of_one_kind_are_asked_with_not():
    graph = generator().g
    single = {t.kind: t.factor_kind for t in TEMPLATES if t.single}
    for q in of_kind(*single):   # one right value in the fact, else no single question
        edge = graph.edges[q["id"].split(":", 1)[1]]
        asked = [k for k in edge.roles["factor"] if graph.get(k, Factor).kind == single[q["kind"]]]
        assert len(asked) == 1, q["id"]


def test_no_downstream_effect_or_upstream_cause_is_a_distractor():
    graph = generator().g
    causation = graph.of_type(Causation)

    def reach(start: tuple[str, ...], src: str, dst: str) -> set[str]:
        """Names of every node reachable from start along cause -> effect (or back)."""
        out, step = set(), set(start)
        while step:
            step = {k for e in causation if set(e.roles[src]) & step for k in e.roles[dst]} - out
            out |= step
        return {graph.nodes[k].name.lower() for k in out}
    for q in of_kind("cause-effect", "cause"):
        edge = graph.edges[q["id"].split(":", 1)[1]]
        ask, src, dst = ("effect", "cause", "effect") if q["kind"] == "cause-effect" else ("cause", "effect", "cause")
        chained = reach(edge.roles[ask], src, dst)
        assert not {d["text"].lower().removeprefix("een ") for d in q["distractors"]} & chained, q["id"]


def test_other_causes_and_effects_of_one_story_are_never_wrong():
    gen = generator()
    causation = [e for e in gen.g.of_type(Causation) if e.in_scope]
    name = {cap(gen.g.nodes[k].name): k for e in causation for k in e.node_keys}
    for q in of_kind("cause-effect"):
        edge = gen.g.edges[q["id"].split(":", 1)[1]]
        ctx = edge.roles.get("context", ())
        story = {k for e in causation if any(gen.truth.related(c, x) or gen.truth.related(x, c)
                                             for c in e.roles.get("context", ()) for x in ctx)
                 for k in (*e.roles["cause"], *e.roles["effect"])}
        story |= {k for e in causation if set(e.roles["cause"]) & set(edge.roles["cause"]) for k in e.roles["effect"]}
        assert not {name.get(d["text"]) for d in q["distractors"]} & story, q["id"]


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
    for q in of_kind("cause"):
        if count(q["answer"]) > 1:
            assert len({count(o) for o in options(q)}) == 1, q["id"]


def test_general_causes_take_wrong_options_from_their_own_topic():
    graph, files = generator().g, questions()
    for name in ("general/viticulture", "general/winemaking"):
        effects = {cap(graph.nodes[k].name) for e in graph.of_type(Causation)
                   if graph.questions_file(e.id) == name and "context" not in e.roles for k in e.roles["effect"]}
        asked = [q for q in files[name] if q.kind == "cause-effect-general" and not q.question.startswith("Welk aroma")]
        assert asked and all(d.text in effects for q in asked for d in q.distractors), name


def test_country_grapes_are_never_wrong_rows_for_an_area():
    gen = generator()
    place = places_by_name(gen)
    grape = {n.name.lower(): k for k, n in gen.g.nodes.items() if isinstance(n, Grape)}
    for q in of_kind("pair-grape"):
        for d in q["distractors"]:
            area, name = d["text"].rsplit(" – ", 1)
            assert grape[name.lower()] not in gen.truth.country_grapes([place[area.lower()]]), (q["id"], d["text"])


def test_not_answers_belong_far_away():
    gen = generator()
    by_name = {n.name.lower(): k for k, n in gen.g.nodes.items()}
    for q in _by_id().values():
        if q["kind"].endswith("-not") and q["kind"] not in ("zone-not", "level-not", "group-not"):   # closed sets
            area = next(n for n in q["nodes"] if n in gen.g.nodes and isinstance(gen.g.nodes[n], Place))
            assert gen.truth.outliers([area], [by_name[q["answer"].lower()]]), q["id"]


def test_wrong_grapes_and_climates_are_placed_far_away_in_another_country():
    gen = generator()
    by_name = {n.name.lower(): k for k, n in gen.g.nodes.items()}
    for q in of_kind("grape-set", "terroir-climate"):
        area = next(n for n in q["nodes"] if isinstance(gen.g.nodes.get(n), Place))
        for d in q["distractors"]:
            assert gen.truth.far((area,), by_name[d["text"].lower()]), (q["id"], d["text"])


def test_wrong_soils_need_a_small_area_and_a_far_soil():
    # Médoc – kalkmergel and "Graves: onder meer op klei" are not clearly wrong: the Médoc and the Graves are districts
    gen = generator()
    place = places_by_name(gen)
    soils = {n.name.lower(): k for k, n in gen.g.nodes.items() if isinstance(n, Factor) and n.kind == "soil"}
    for q in of_kind("statement", "pair-soil"):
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


def test_soil_sets_hold_only_wrong_soils():
    graph = generator().g
    for q in of_kind("terroir-soils"):
        edge = graph.edges[q["id"].split(":", 1)[1]]
        true = {graph.nodes[k].name.lower() for k in edge.roles["factor"]}
        assert all(not split(d["text"]) & true for d in q["distractors"]), q["id"]


def test_counting_set_members_never_gives_the_answer_away():
    """A one-swap set leaks: the answer is exactly the members seen in two options. Every option must score the same
    when each member counts how many options hold it."""
    qs = of_kind(*SET_KINDS)
    assert {q["kind"] for q in qs} >= {"crossing-parents", "grape-set-all", "terroir-soils"}
    for q in qs:
        opts = [split(o) for o in options(q)]
        count = {x: sum(x in o for o in opts) for o in opts for x in o}
        scores = [sorted(count[x] for x in o) for o in opts]
        assert scores[0] == scores[1] == scores[2], (q["id"], opts)


def test_pair_rows_never_nest_areas():
    gen = generator()
    by_name = places_by_name(gen)
    for q in _by_id().values():
        if q["kind"].startswith("pair-"):
            areas = [by_name[t.split(" – ")[0].lower()] for t in options(q)]
            assert not any(gen.truth.related(a, b) for a in areas for b in areas if a != b), q["id"]


def test_a_style_never_appears_next_to_its_part():
    gen = generator()
    style = {n.name.lower(): k for k, n in gen.g.nodes.items() if isinstance(n, Style)}
    for q in _by_id().values():
        opts = [[style.get(x) for x in split(o)] for o in options(q)]
        if not all(all(o) for o in opts):
            continue
        for i, a in enumerate(opts):
            assert not any(gen.truth.nested(x, y) for b in opts[i + 1:] for x in a for y in b), q["id"]


def test_an_unstated_colour_is_never_wrong():
    gen = generator()
    style = {n.name.lower(): k for k, n in gen.g.nodes.items() if isinstance(n, Style)}
    for q in of_kind("area-style", "area-styles"):
        areas = gen.g.edges[q["id"].split(":", 1)[1]].roles["area"]
        colors = {gen.g.style(s).color for e in gen.g.of_type(AreaStyle) if e.in_scope
                  and any(gen.truth.related(a, x) for a in e.roles["area"] for x in areas)
                  for s in e.roles["style"]} - {None}
        wrong_colors = {gen.g.style(style[x]).color for d in q["distractors"] for x in split(d["text"])}
        wrong_colors -= colors | {None}
        assert not wrong_colors or len(colors) == 1, q["id"]


def test_definition_never_names_the_term():
    for q in of_kind("definition"):
        term = q["question"].split("'")[1].lower()
        assert all(term not in o.lower() for o in options(q)), q["id"]


def test_definitions_never_offer_a_term_of_the_same_sweetness():
    gen = generator()
    sweet: dict[str, set] = {}
    for e in gen.g.of_type(LabelTerm):
        for t in e.roles["term"]:
            sweet.setdefault(t, set()).update(gen.g.style(s).sweetness for s in e.roles.get("style", ()))
    by_definition = {cap(n.definition): k for k, n in gen.g.nodes.items()
                     if isinstance(n, (Concept, Level)) and n.definition}
    for q in of_kind("definition"):
        term = q["id"].split(":", 1)[1]
        for d in q["distractors"]:
            same = sweet.get(by_definition[d["text"]], set()) & sweet.get(term, set()) - {None}
            assert not same, (q["id"], d["text"])


def test_below_offers_one_level_above_and_one_further_below():
    """Or two further below for the level under the top; the asked level itself is never an option."""
    gen = generator()
    for q in of_kind("below"):
        level = gen.g.get(q["id"].split(":", 1)[1], Level)
        rank = {cap(n.name): n.rank for n in gen.g.nodes.values()
                if isinstance(n, Level) and n.classification == level.classification and n.rank is not None}
        answer = rank[q["answer"]]
        ranks = sorted(rank[d["text"]] for d in q["distractors"])
        assert level.rank is not None and ranks[0] < answer and level.rank not in ranks, q["id"]
        top = max(rank.values())
        assert ranks[1] > level.rank or (level.rank == top and ranks[1] < answer), q["id"]


def test_highest_explains_that_the_others_rank_lower():
    for q in of_kind("highest"):
        assert all("staat lager dan" in d["explanation"] for d in q["distractors"]), q["id"]


def test_compass_options_differ_mainly_north_south_and_are_of_one_kind():
    gen = generator()
    place = places_by_name(gen)
    for q in of_kind("noordelijkst", "zuidelijkst"):
        a = gen.g.place(place[q["answer"].lower()])
        assert len({gen.g.place(place[o.lower()]).kind for o in options(q)}) == 1, q["id"]
        for d in q["distractors"]:
            b = gen.g.place(place[d["text"].lower()])
            assert a.lat is not None and a.lon is not None and b.lat is not None and b.lon is not None
            assert abs(a.lat - b.lat) >= 0.3, q["id"]
            assert abs(a.lon - b.lon) * math.cos(math.radians(a.lat)) <= abs(a.lat - b.lat), q["id"]


def test_located_in_never_offers_an_overlapping_region():
    gen = generator()
    place = places_by_name(gen)
    for q in of_kind("located-in"):
        parent = place[q["answer"].lower()]
        assert not any(gen.truth.overlaps(parent, place[d["text"].lower()]) for d in q["distractors"]), q["id"]


def test_names_never_give_the_answer_away():
    gen = generator()
    place = places_by_name(gen)
    for q in _by_id().values():
        if q["kind"] == "located-in":
            assert not gen.words.named(q["nodes"][0], place[q["answer"].lower()]), q["id"]
        elif q["kind"] in ("contains", "contains-all"):
            assert not any(gen.words.named(place[x], q["nodes"][0]) for x in split(q["answer"])), q["id"]
        elif q["kind"].startswith("pair-"):
            area, value = q["answer"].lower().split(" – ")
            assert not re.search(rf"\b{re.escape(value)}\b", area), q["id"]


def test_contains_never_offers_the_area_or_a_place_spanning_it():
    gen = generator()
    place = places_by_name(gen)
    for q in of_kind("contains", "contains-all"):
        p = q["nodes"][0]
        line = [p, *gen.g.ancestors(p)]
        part = {a: gen.g.place(c).kind for c, a in zip(line, line[1:], strict=False)
                if gen.g.place(a).kind is not PlaceKind.COUNTRY}
        inside = {d.key for d in gen.g.descendants(p)}
        for d in q["distractors"]:
            for x in (place[t] for t in split(d["text"])):
                node = gen.g.place(x)
                assert x not in line, (q["id"], x)
                assert x in inside or node.located_in not in part or node.kind is part[node.located_in], (q["id"], x)


def test_aromas_take_wrong_options_from_other_groups_of_the_same_colour():
    graph = generator().g
    by_name = {cap(n.name): n for n in graph.nodes.values() if isinstance(n, Aroma) and n.depth == 3}
    for q in of_kind("aroma"):
        subject = graph.nodes[graph.edges[q["nodes"][0]].roles["subject"][0]]
        mine = {a for e in graph.of_type(HasAroma) if subject.key in e.roles["subject"] for a in e.roles["aroma"]}
        for d in q["distractors"]:
            wrong_aroma = by_name[d["text"]]
            assert wrong_aroma.key not in mine, q["id"]
            assert wrong_aroma.parent not in {graph.get(a, Aroma).parent for a in mine}, q["id"]
            owners = [graph.nodes[e.roles["subject"][0]] for e in graph.of_type(HasAroma)
                      if wrong_aroma.key in e.roles["aroma"]]
            # same colour, or "which one is a white-wine aroma" gives it away (every subject here has enough)
            assert any(isinstance(o, Grape) and isinstance(subject, Grape) and o.style == subject.style
                       for o in owners), q["id"]


def test_profile_most_offers_only_grapes_well_below_the_top():
    graph = generator().g
    score = {cap(n.name): n.profile for n in graph.nodes.values() if isinstance(n, Grape) and n.profile}
    for q in of_kind("profile-most"):
        scale = q["id"].split(":", 1)[1]
        top = score[q["answer"]][scale]
        assert all(score[d["text"]][scale] <= top - 3 for d in q["distractors"]), q["id"]


def test_a_soil_effect_gets_other_soil_effects_as_wrong_options():
    q = next(q for q in of_kind("cause-effect") if q["id"] == "cause-effect:es-cause-jerez")
    gen = generator()
    soil_effects = {cap(gen.g.nodes[k].name) for e in gen.g.of_type(Causation) if e.in_scope
                    and any(getattr(gen.g.nodes[c], "kind", None) == FactorKind.SOIL for c in e.roles["cause"])
                    for k in e.roles["effect"]}
    assert {d["text"] for d in q["distractors"]} <= soil_effects


def test_pair_rows_use_areas_of_the_same_country():
    q = next(q for q in of_kind("pair-grape") if q["answer"] == "Veneto – corvina")
    gen = generator()
    names = {cap(n.name): n.key for n in gen.g.nodes.values()}
    assert all(gen.g.country_of(names[d["text"].split(" – ")[0]]) == "italy" for d in q["distractors"])


def test_area_style_asks_the_main_style_only():
    gen = generator()
    for q in of_kind("area-style"):
        edge = gen.g.edges[q["id"].split(":", 1)[1]]
        assert q["answer"] == cap(gen.g.nodes[edge.roles["style"][0]].name), q["id"]   # Hermitage: rood, not wit


def test_not_climate_options_are_stated_for_the_place():
    gen = generator()
    for q in of_kind("terroir-climate-not"):
        edge = gen.g.edges[q["id"].split(":", 1)[1]]
        here = {a for area in edge.roles["area"] for a in (area, *gen.g.ancestors(area))}
        stated = {cap(gen.g.nodes[k].name) for e in gen.g.of_type(type(edge)) if here & set(e.roles["area"])
                  for k in e.roles["factor"] if not getattr(gen.g.nodes[k], "relative", False)}
        assert {d["text"] for d in q["distractors"]} <= stated, q["id"]


def test_wrong_grapes_come_from_different_places():
    gen = generator()
    names = {cap(n.name): n.key for n in gen.g.nodes_of(Grape)}
    for q in of_kind("grape-set"):
        a, b = (gen.truth.places_of.get(names[d["text"]], set()) for d in q["distractors"])
        assert not a & b, q["id"]   # xarel·lo and parellada together point at the odd one out


def test_a_flagship_never_offers_a_grape_grown_there():
    q = _by_id()["flagship:za-flagship-stellenbosch"]
    assert not {d["text"] for d in q["distractors"]} & {"Merlot", "Syrah", "Shiraz"}
