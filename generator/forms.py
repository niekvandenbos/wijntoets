"""Option forms beyond "one node": each takes a Draft whose `answers` are the right values and `wrong` the wrong
values, and returns the Draft with tuple options (sets, table rows, misconception texts, orders), or None when the form
can't be made fairly."""
import re
from collections.abc import Sequence
from dataclasses import replace
from itertools import combinations
from typing import TYPE_CHECKING

from generator.build import Draft, Option
from generator.dutch import cap, join
from generator.output import N_DISTRACTORS, digest
from graph.edges import Edge
from graph.nodes import Concept, Factor, Place

if TYPE_CHECKING:   # both import this module
    from generator import Generator
    from generator.kinds.templates import Template

SET_SIZE = 3                 # members shown in a set option (fewer when the fact has fewer)

type Row = tuple[str, str]   # a table row: (left, right)


def as_set(ctx: Generator, d: Draft, all_wrong: bool = False, areas: Sequence[str] = ()) -> Draft | None:
    """Answer: SET_SIZE members of the fact. Each wrong set keeps one different true member, shares one wrong
    member with the other wrong set and fills up with its own wrong members ({A, B}: {A, w} and {B, w}). Then every
    option holds members that appear equally often, so counting members gives nothing away (one-swap sets do:
    the answer is exactly the members seen twice). all_wrong: the wrong sets hold only wrong members, no overlap."""
    members = d.answers
    if len(members) < 2:
        return None
    size = min(len(members), SET_SIZE)
    wrong = _set_wrong(ctx, d, all_wrong, areas)
    answers = [tuple(sorted(c)) for c in combinations(sorted(members), size)]
    keep = 0 if all_wrong else 1   # true members per wrong set

    def pool(ans: tuple[str, ...]) -> list[tuple[str, ...]]:
        """Every wrong set for this answer: `keep` of its members plus wrong members."""
        return [tuple(sorted(t + w)) for t in combinations(ans, keep) for w in combinations(wrong, size - keep)]

    def pick(qid: str, ans: tuple[str, ...], cands: list[Option], country: str | None) -> list[Option]:
        """The two wrong sets built from the best ranked wrong members; none when either isn't a candidate."""
        rank = ctx.rank.ranked(qid, ans[0], wrong, country)
        if all_wrong:
            out = [rank[:size], rank[size:2 * size]]
        else:
            t1, t2 = sorted(ans, key=lambda k: digest(qid, k))[:2]
            shared, rest = rank[:1], rank[1:]
            out = [[t1, *shared, *rest[:size - 2]], [t2, *shared, *rest[size - 2:2 * size - 4]]]
        sets = [tuple(sorted(c)) for c in out if len(c) == size]
        return sets if all(c in cands for c in sets) else []

    def why(c: tuple[str, ...]) -> str:
        """Why a set is wrong: what its first wrong member belongs to."""
        return ctx.words.why(next(x for x in c if x not in members))

    return replace(d, answers=answers, exclude=set(), wrong=pool, label=ctx.words.names, pick=pick, why=why,
                   together=True)


def _set_wrong(ctx: Generator, d: Draft, all_wrong: bool, areas: Sequence[str]) -> list[str]:
    """The wrong members of a set: not excluded, not true, no style nested in a true one. all_wrong with areas: only
    values the facts place far away, since a set without any true member claims "none of these grow here"."""
    if d.wrong is None or callable(d.wrong):
        raise TypeError(f"{d.id}: a set question needs its wrong values as a list")
    wrong: list[str] = []
    for w in d.wrong:
        if w in d.exclude or w in d.answers:
            continue
        if not any(ctx.truth.nested(w, k) for k in d.answers):
            wrong.append(w)
    if all_wrong and areas:
        far = set(ctx.truth.outliers(areas, wrong, None))
        wrong = [w for w in wrong if w in far]
    return wrong


def as_pair(ctx: Generator, d: Draft, edge: Edge, t: Template) -> Draft | None:
    """A table row "gebied – druif". Answer: (left, right) from this edge (t.pair, t.ask). Distractors: rows made of
    lefts and rights of other edges of the same type that don't belong together, each with a left and a right not used
    elsewhere in the question."""
    if t.pair is None:
        raise ValueError(f"template {t.kind}: a pair question needs `pair`")
    left_role = t.pair
    same = [e for e in ctx.g.of_type(type(edge))
            if e.in_scope and all(r in e.roles for r in t.needs) and _pair_values(ctx, t, e, t.ask)]
    lefts = list(dict.fromkeys(k for e in same for k in _pair_values(ctx, t, e, left_role)))
    rights = list(dict.fromkeys(k for e in same for k in _pair_values(ctx, t, e, t.ask)))
    answers = _pair_answers(ctx, t, edge, left_role)
    if not answers or len(lefts) < 1 + N_DISTRACTORS:
        return None
    partner_map = _partner_map(ctx, t, left_role)

    def partners(b: str) -> list[str]:
        """The lefts that b is the right of in any fact."""
        return partner_map.get(b, [])

    def linked(a: str, b: str) -> bool:
        """True for a, a place in it or its region; a value that reads the same as b counts as b."""
        key = ("linked", t.kind, a, b)   # the same for every question of this template
        if key not in ctx.cache:
            same_as_b = {b} | ctx.truth.similar({b})
            ctx.cache[key] = (any(ctx.truth.related(k, a) for x in same_as_b for k in partners(x))
                              or b in ctx.truth.country_grapes([a]) or b in ctx.truth.not_wrong_here([a], [b]))
        return ctx.cache[key]

    def pool(ans: Row) -> list[Row]:
        """Every row of a left and a right not in the answer that don't belong together."""
        return [(a, b) for a in lefts for b in rights if a != ans[0] and b != ans[1] and not linked(a, b)]

    def pick(qid: str, ans: Row, cands: list[Option], country: str | None) -> list[Option]:
        """Rows from the same country first, each left and right used once in the question."""
        out: list[Option] = []
        used = {ans[0], ans[1]}
        for a, b in sorted(cands, key=lambda c: (not ctx.truth.in_country(c[0], country), digest(qid, *c))):
            if len(out) == N_DISTRACTORS:
                break
            if _fair_row(ctx, t, a, b, used):
                out.append((a, b))
                used |= {a, b}
        return out[:N_DISTRACTORS]

    def why(ab: Row) -> str:
        """Where the right value does belong."""
        where = list(dict.fromkeys(partners(ab[1])))
        name = ctx.words.name
        if where:
            return f"{cap(name(ab[1]))} hoort bij {join([name(k) for k in where[:3]])}, niet bij {name(ab[0])}."
        return f"{cap(name(ab[1]))} hoort niet bij {name(ab[0])}."

    def row(ab: Row) -> str:
        """The row's text: "Kamptal – grüner veltliner"."""
        return f"{cap(ctx.words.name(ab[0]))} – {ctx.words.name(ab[1])}"

    return replace(d, answers=answers, exclude=set(), wrong=pool, label=row, pick=pick, why=why)


def _pair_values(ctx: Generator, t: Template, e: Edge, role: str) -> list[str]:
    """The in-scope values of a role of an edge; for the asked role only factors of t.factor_kind (when set)."""
    values: list[str] = []
    for k in e.roles.get(role, ()):
        node = ctx.g.nodes[k]
        if not node.in_scope:
            continue
        if t.factor_kind is None or role != t.ask or (
                isinstance(node, (Place, Factor, Concept)) and node.kind == t.factor_kind):
            values.append(k)
    return values


def _pair_answers(ctx: Generator, t: Template, edge: Edge, left_role: str) -> list[Row]:
    """The right rows of this edge, without the ones whose left names its right (Muscat de Rivesaltes – muscat gives
    itself away)."""
    answers: list[Row] = []
    for a in _pair_values(ctx, t, edge, left_role):
        left = ctx.words.name(a).lower()
        for b in _pair_values(ctx, t, edge, t.ask):
            if not any(re.search(rf"\b{re.escape(n)}\b", left) for n in ctx.words.all_names(b)):
                answers.append((a, b))
    return answers


def _partner_map(ctx: Generator, t: Template, left_role: str) -> dict[str, list[str]]:
    """Right value -> the lefts it is paired with in any fact (in or out of scope), in fact order."""
    partner_map: dict[str, list[str]] = {}
    for e in ctx.g.edges.values():
        for b in e.roles.get(t.ask, ()):
            partner_map.setdefault(b, []).extend(e.roles.get(left_role, ()))
    return partner_map


def _fair_row(ctx: Generator, t: Template, a: str, b: str, used: set[str]) -> bool:
    """A wrong row may join the question: its left and right are new, and its left doesn't contain or lie in a place
    already used (Niederösterreich next to the Kremstal shares its facts)."""
    if a in used or b in used:
        return False
    if t.factor_kind == "soil" and (ctx.truth.big(a) or not ctx.truth.outliers([a], [b], None)):
        return False   # a big region's soils are never all listed; a soil from next door may grow here too
    places = [x for x in used if isinstance(ctx.g.nodes[x], Place)]
    return not any(ctx.truth.related(a, x) or ctx.truth.related(x, a) for x in places)


def as_misconceptions(ctx: Generator, d: Draft, edge: Edge) -> Draft | None:
    """Answer: all right values as one option ("Een ligging recht op het zuiden en grote temperatuurverschillen").
    Wrong options: only the fact's misconceptions (wrong causes from other facts can be physically true as well);
    skipped with fewer than N_DISTRACTORS."""
    texts = {("misconception", s.rstrip(".")) for s in edge.misconceptions}
    if len(texts) < N_DISTRACTORS:
        return None

    def label(c: tuple[str, ...]) -> str:
        """A misconception's text, or the right values joined."""
        if c[0] == "misconception":
            return c[1]
        return cap(join([ctx.words.the(k) for k in c]))

    return replace(d, answers=[tuple(sorted(d.answers))], exclude=set(), wrong=list(texts), label=label,
                   pick=lambda qid, ans, cands, country: sorted(cands, key=lambda c: digest(qid, *c))[:N_DISTRACTORS],
                   why=lambda c: "Dit is een veelgemaakte denkfout.")


def as_order(ctx: Generator, d: Draft, ordered: list[str]) -> Draft:
    """The order as one option ("Spätlese, Auslese, ..."); each wrong option swaps two neighbours."""
    name = ctx.words.name
    swaps = [tuple(ordered[:i] + [ordered[i + 1], ordered[i]] + ordered[i + 2:]) for i in range(len(ordered) - 1)]

    def label(o: tuple[str, ...]) -> str:
        """The steps in this order, the first capitalised."""
        return ", ".join([cap(name(o[0])), *(name(k) for k in o[1:])])

    def why(o: tuple[str, ...]) -> str:
        """The first pair this order swaps, the right way round."""
        i = next(i for i, (x, y) in enumerate(zip(o, ordered, strict=True)) if x != y)
        return f"{cap(name(ordered[i]))} komt vóór {name(ordered[i + 1])}."

    return replace(d, answers=[tuple(ordered)], exclude=set(), wrong=swaps, label=label, why=why,
                   pick=lambda qid, ans, cands, c: sorted(cands, key=lambda o: digest(qid, *o))[:N_DISTRACTORS])
