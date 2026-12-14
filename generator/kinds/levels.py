"""Kinds from ranked levels and steps: highest, order, below (a classification), order (the steps of a process), and
level(-member/-not/-all) from LevelOf edges (which class a château or area holds)."""
import re
from collections.abc import Iterator
from typing import TYPE_CHECKING

from generator.build import Draft, term_of
from generator.dutch import cap, join
from generator.forms import Members, Order, as_order, as_set
from generator.output import LABELS, N_DISTRACTORS, digest
from generator.rank import pick_any
from graph.edges import LevelOf
from graph.nodes import Concept, Level, Node, Place, Producer

if TYPE_CHECKING:
    from generator import Generator

WHICH = {Producer: ("Welk château", "Welke châteaus"), Place: ("Welk gebied", "Welke gebieden")}   # one, many
WHICH_OTHER = ("Welke wijn", "Welke wijnen")


def _rank(node: Level | Concept) -> int:
    """The rank of a level or step that has one (the callers keep only those)."""
    assert node.rank is not None
    return node.rank


def ladders(ctx: Generator) -> Iterator[Draft[str] | Draft[Order]]:
    """The levels of a classification, low to high: the highest one, the order, and the level directly below one."""
    by_cls: dict[str, list[Level]] = {}   # classification -> its ranked levels
    for n in ctx.g.nodes_of(Level):
        if n.rank is not None:
            by_cls.setdefault(n.classification, []).append(n)
    for cls, levels in by_cls.items():
        ranked = sorted(levels, key=_rank)
        if len(ranked) >= 1 + N_DISTRACTORS:
            yield from _ladder(ctx, cls, ranked)


def _ladder(ctx: Generator, cls: str, ranked: list[Level]) -> Iterator[Draft[str] | Draft[Order]]:
    """highest, order and below questions about one classification, its levels ranked low to high."""
    g, words = ctx.g, ctx.words
    order = f"Van laag naar hoog: {join([lv.name for lv in ranked])}."
    keys = [lv.key for lv in ranked]
    top = keys[-1]

    def lower(k: str) -> str:
        """A wrong option for the highest is a lower level."""
        return f"{cap(words.name(k))} staat lager dan {words.name(top)}."

    yield Draft(id=f"highest:{cls}", kind="highest", file=g.questions_file(cls),
                text=f"Wat is de hoogste trap van {words.the(cls)}?", answers=[top], wrong=keys,
                explanation=order, nodes=[cls, *keys], exam_term=LABELS, why=lower)
    yield as_order(ctx, Draft(id=f"order:{cls}", kind="order", file=g.questions_file(cls),
                              text=f"In welke regel staan de trappen van {words.the(cls)} van laag naar hoog?",
                              answers=[], wrong=[], explanation=order, nodes=[cls, *keys], exam_term=LABELS), keys)
    for below, level in zip(ranked, ranked[1:], strict=False):   # the level directly below
        # one wrong level above and one further below: only-above options would give the lowest one away; below the
        # top both come from further below
        up = [lv.key for lv in ranked if _rank(lv) > _rank(level)]
        down = [lv.key for lv in ranked if _rank(lv) < _rank(below)]
        if not down or len(up + down) < N_DISTRACTORS:
            continue

        def pick(qid: str, answer: str, cands: list[str], file: str,
                 up: list[str] = up, down: list[str] = down) -> list[str]:
            """One option from above and one from further below, each the first by digest (two from below when
            nothing is above)."""
            sides = [[k for k in ks if k in cands] for ks in (up, down)]
            if not sides[0]:
                return sorted(sides[1], key=lambda k: digest(qid, k))[:N_DISTRACTORS]
            return [min(side, key=lambda k: digest(qid, k)) for side in sides if side]

        def step(k: str, below: Level = below) -> str:
            """Where a wrong level sits next to the answer."""
            where = "hoger" if _rank(g.get(k, Level)) > _rank(below) else "lager"
            return f"{cap(words.name(k))} staat {where} dan {below.name}."

        yield Draft(id=f"below:{level.key}", kind="below", file=g.questions_file(level.key),
                    text=f"Wat komt in {words.the(cls)} direct onder {level.name}?", answers=[below.key],
                    wrong=up + down, explanation=order, nodes=[cls, level.key, below.key], exam_term=LABELS, why=step,
                    pick=pick)


def sequences(ctx: Generator) -> Iterator[Draft[Order]]:
    """The steps of a process in order (traditional method), from Concept.sequence and rank."""
    g, words = ctx.g, ctx.words
    by_seq: dict[str, list[Concept]] = {}   # process -> its steps
    for n in g.nodes_of(Concept):
        if n.sequence and n.in_scope:
            by_seq.setdefault(n.sequence, []).append(n)
    for seq, steps in by_seq.items():
        keys = [n.key for n in sorted(steps, key=_rank)]
        if len(keys) < 1 + N_DISTRACTORS:
            continue
        explanation = f"De volgorde: {join([words.name(k) for k in keys])}."
        yield as_order(ctx, Draft(id=f"order:{seq}", kind="order", file=g.questions_file(seq),
                                  text=f"In welke regel staan de stappen van {words.the(seq)} in de goede volgorde?",
                                  answers=[], wrong=[], explanation=explanation, nodes=[seq, *keys],
                                  exam_term=term_of(g, seq)), keys)


def level_of(ctx: Generator) -> Iterator[Draft[str] | Draft[Members] | None]:
    """LevelOf: which class a château or area has (level), which château or area has a class (level-member), and for
    closed levels also NOT and all-of. Château questions end in `:producer`, so their IDs stay when a level gains a
    place."""
    g = ctx.g
    holders: dict[str, dict[str, LevelOf]] = {}   # level -> subject -> its LevelOf edge (Mouton has its own edge)
    for e in g.of_type(LevelOf):
        if e.in_scope:
            for lv in e.level:
                holders.setdefault(lv, {}).update({k: e for k in e.wine if g.nodes[k].in_scope})
    for lv, held in holders.items():
        if not held:
            continue
        level = g.get(lv, Level)
        # subject -> its level, for every level of this classification
        subjects = {k: lv2 for lv2, h in holders.items() if g.get(lv2, Level).classification == level.classification
                    for k in h}
        yield from _which_class(ctx, level, held, holders, subjects)
        yield from _which_holder(ctx, level, held, holders, subjects)


def _which_class(ctx: Generator, level: Level, held: dict[str, LevelOf], holders: dict[str, dict[str, LevelOf]],
                 subjects: dict[str, str]) -> Iterator[Draft[str]]:
    """level: which class this château or area has, for every holder of the level."""
    g, words = ctx.g, ctx.words
    lv, cls = level.key, level.classification
    levels = [n for n in g.nodes_of(Level) if n.classification == cls]
    # a château class sits on top of the appellation pyramid (Latour's wine is also a Pauillac): for a
    # château only the levels above every level a place holds are wrong, for a place only those up to there
    place_ranks = [g.get(subjects[k], Level).rank or 0 for k in subjects if isinstance(g.nodes[k], Place)]
    producers = any(isinstance(g.nodes[k], Producer) for k in subjects)
    split_at = max(place_ranks) if place_ranks and producers else None

    def why(k: str) -> str:
        """Another class (and who holds it) or another level of the classification."""
        if holders.get(k):
            return (f"{cap(words.name(k))} is een andere klasse; die hoort bij "
                    f"{join([words.name(x) for x in list(holders[k])[:3]])}.")
        return f"{cap(words.name(k))} is een andere trap van {words.the(cls)}."

    for k, e in held.items():
        producer = isinstance(g.nodes[k], Producer)
        others = [n.key for n in levels if n.key != lv and (
            split_at is None or n.rank is not None and (n.rank > split_at) == producer)]
        yield Draft(id=f"level:{e.id}:{k}", kind="level", file=g.questions_file(e.id),
                    text=f"Welke klasse heeft {words.the(k)} in {words.the(cls)}?", answers=[lv],
                    exclude={x for x, h in holders.items() if k in h}, wrong=others, explanation=e.explanation,
                    nodes=[e.id, k, lv, cls], why=why, avoid=(words.name(k),),
                    exam_term=e.exam_term or LABELS, date_sensitive=e.date_sensitive)


def _alike(ctx: Generator, level: Level) -> set[str]:
    """Châteaus holding a level with this level's name anywhere, out of scope too: Cheval Blanc holds Saint-Émilion
    Premier Grand Cru Classé, so it is never a wrong option for the 1855 Premier Grand Cru Classé."""
    g, words = ctx.g, ctx.words
    pattern = rf"\b{re.escape(level.name)}\b"
    out = set()
    for e in g.of_type(LevelOf):
        if any(re.search(pattern, words.name(x), re.I) for x in e.level):
            out.update(k for k in e.wine if isinstance(g.nodes[k], Producer))
    return out


def _which_holder(ctx: Generator, level: Level, held: dict[str, LevelOf], holders: dict[str, dict[str, LevelOf]],
                  subjects: dict[str, str]) -> Iterator[Draft[str] | Draft[Members] | None]:
    """level-member (and for a closed level level-not and level-all): which château or area has this class, per sort
    of holder."""
    g, words, truth = ctx.g, ctx.words, ctx.truth
    lv, cls = level.key, level.classification
    held_by = {k: x for x, h in holders.items() for k in h}
    edges = list({e.id: e for e in held.values()}.values())
    exam_term = edges[0].exam_term or LABELS
    date_sensitive = any(e.date_sensitive for e in edges)
    explanation = " ".join(e.explanation for e in edges)
    nodes = [*(e.id for e in edges), lv, cls]
    in_cls, called = f"in {words.the(cls)}", cap(level.name)   # as the options write it
    alike = _alike(ctx, level)
    # members whose name is in the level's name (gemeente (zoals Pauillac)) would give the answer away
    members = [k for k in held if words.name(k).lower() not in level.name.lower()]

    def why(k: str) -> str:
        """The class a wrong holder does have."""
        return f"{cap(words.name(k))} heeft de klasse {words.name(held_by[k])}."

    for sort in dict.fromkeys(type(g.nodes[k]) for k in members):
        mine = [k for k in members if isinstance(g.nodes[k], sort)]
        one, many = WHICH.get(sort, WHICH_OTHER)
        same = [k for k in subjects if k not in held and isinstance(g.nodes[k], sort)]
        # other classifications only for châteaus: a place may hold a like level there (Saint-Émilion is a
        # commune too)
        rest = []
        if sort is not Place:
            rest = [k for h in holders.values() for k in h if k not in held and k not in same
                    and isinstance(g.nodes[k], sort) and truth.in_country(k, g.questions_file(lv))]
        exclude = {x for x in [*same, *rest] if any(truth.related(x, k) or truth.related(k, x) for k in held)}
        exclude |= alike
        suffix = ":producer" if sort is Producer else ""
        wrong = same if len(set(same) - exclude) >= N_DISTRACTORS else [*same, *rest]
        yield Draft(id=f"level-member:{lv}{suffix}", kind="level-member", file=g.questions_file(lv),
                    text=f"{one} heeft de klasse {called} {in_cls}?", answers=mine, exclude=exclude,
                    wrong=wrong, explanation=explanation, nodes=nodes + mine, exam_term=exam_term,
                    date_sensitive=date_sensitive, why=why)
        if not any(e.closed for e in edges) or len(mine) < N_DISTRACTORS:
            continue
        # closed: the edges list every member, so any other node of the same sort lacks this class
        outside = [n.key for n in g.nodes.values() if _lacks(n, sort, held, alike, subjects, rest)]

        def say(k: str, verdict: str) -> str:
            """"Château X heeft (niet) de klasse Y."""
            return f"{cap(words.name(k))} heeft {verdict} de klasse {cap(level.name)}."

        def not_explanation(answer: str) -> str:
            """The answer lacks the class, then the facts."""
            return f"{say(answer, 'niet')} {explanation}"

        def has_it(k: str) -> str:
            """A wrong option does have the class."""
            return say(k, "wel")

        yield Draft(id=f"level-not:{lv}{suffix}", kind="level-not", file=g.questions_file(lv),
                    text=f"{one} heeft NIET de klasse {called} {in_cls}?", answers=outside, wrong=mine,
                    explanation=not_explanation, nodes=nodes, pick=pick_any, why=has_it, exam_term=exam_term,
                    date_sensitive=date_sensitive)
        yield as_set(ctx, Draft(id=f"level-all:{lv}{suffix}", kind="level-all", file=g.questions_file(lv),
                                text=f"{many} hebben de klasse {called} {in_cls}?", answers=mine, wrong=outside,
                                explanation=explanation, nodes=nodes + mine, exam_term=exam_term,
                                date_sensitive=date_sensitive))


def _lacks(n: Node, sort: type[Node], held: dict[str, LevelOf], alike: set[str], subjects: dict[str, str],
           rest: list[str]) -> bool:
    """Whether a node of this sort surely lacks a closed class: in scope, not a holder or a like-named holder, and
    for places only those holding another level of the classification or of another one."""
    if not isinstance(n, sort) or not n.in_scope or n.key in held or n.key in alike:
        return False
    return sort is not Place or n.key in subjects or n.key in rest
