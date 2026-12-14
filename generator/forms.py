"""Option forms beyond "one node": each takes a Draft whose `answers` are the right values and `wrong` the wrong
values, and returns the Draft with tuple options (sets, table rows, misconception texts, orders), or None when the form
can't be made fairly."""
import re
from collections.abc import Sequence
from itertools import combinations
from typing import TYPE_CHECKING

from generator.build import Draft
from generator.dutch import cap, join
from generator.output import N_DISTRACTORS, digest
from graph.edges import Edge
from graph.nodes import FactorKind, Place

if TYPE_CHECKING:   # both import this module
    from generator import Generator
    from generator.kinds.templates import Template

SET_SIZE = 3                 # members shown in a set option (fewer when the fact has fewer)

type Members = tuple[str, ...]   # a set option, members sorted
type Row = tuple[str, str]       # a table row: (left, right)
type Misconception = tuple[str, ...]   # ("misconception", node key), or the right values sorted
type Order = tuple[str, ...]     # the steps in this order


def as_set(ctx: Generator, d: Draft[str], all_wrong: bool = False, areas: Sequence[str] = ()
           ) -> Draft[Members] | None:
    """Answer: SET_SIZE members of the fact. Both wrong sets keep the same true members but one and each adds its own
    wrong member ({A, B}: {A, x} and {A, y}). Counting members gives nothing away (one-swap sets with different true
    members do: the answer is exactly the members seen twice), and no single wrong member rules out both wrong sets
    (a wrong member shared by both does). all_wrong: the wrong sets hold only wrong members, no overlap."""
    members, member_why = d.answers, d.why
    if len(members) < 2:
        return None
    size = min(len(members), SET_SIZE)
    wrong = _set_wrong(ctx, d, all_wrong, areas)
    answers = [tuple(sorted(c)) for c in combinations(sorted(members), size)]
    keep = 0 if all_wrong else size - 1   # true members per wrong set

    def pool(ans: Members) -> list[Members]:
        """Every wrong set for this answer: `keep` of its members plus wrong members."""
        return [tuple(sorted(t + w)) for t in combinations(ans, keep) for w in combinations(wrong, size - keep)]

    def pick(qid: str, ans: Members, cands: list[Members], file: str) -> list[Members]:
        """The two wrong sets built from the best ranked wrong members; none when either isn't a candidate."""
        rank = ctx.rank.ranked(qid, ans[0], wrong, file)
        if all_wrong:
            out = [rank[:size], rank[size:2 * size]]
        else:
            core = sorted(ans, key=lambda k: digest(qid, k))[:keep]
            out = [[*core, w] for w in rank[:N_DISTRACTORS]]
        sets = [tuple(sorted(c)) for c in out if len(c) == size]
        return sets if len(sets) == N_DISTRACTORS and all(c in cands for c in sets) else []

    def why(c: Members) -> str:
        """Why a set is wrong: the draft's own reason for its first wrong member, else what it belongs to."""
        return (member_why or ctx.words.why)(next(x for x in c if x not in members))

    return d.with_options(answers, pool, ctx.words.names, why, pick=pick, together=True)


def _set_wrong(ctx: Generator, d: Draft[str], all_wrong: bool, areas: Sequence[str]) -> list[str]:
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


def as_pair(ctx: Generator, d: Draft[str], edge: Edge, t: Template) -> Draft[Row] | None:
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
    def pool(ans: Row) -> list[Row]:
        """Every row of a left and a right not in the answer that don't belong together."""
        return [(a, b) for a in lefts for b in rights
                if a != ans[0] and b != ans[1] and not ctx.truth.linked(left_role, t.ask, a, b)]

    def pick(qid: str, ans: Row, cands: list[Row], file: str) -> list[Row]:
        """Rows from the same country first (area and value: a foreign row next to a local answer gives it away),
        each left and right used once in the question."""
        out: list[Row] = []
        used = {ans[0], ans[1]}
        local = ctx.truth.in_country
        for a, b in sorted(cands, key=lambda c: (not local(c[0], file), not local(c[1], file), digest(qid, *c))):
            if len(out) == N_DISTRACTORS:
                break
            if _fair_row(ctx, t, a, b, used, file):
                out.append((a, b))
                used |= {a, b}
        return out[:N_DISTRACTORS]

    def why(ab: Row) -> str:
        """Where the right value does belong."""
        where = list(dict.fromkeys(ctx.truth.partners(left_role, t.ask, ab[1])))
        name = ctx.words.name
        if where:
            return f"{cap(name(ab[1]))} hoort bij {join([name(k) for k in where[:3]])}, niet bij {name(ab[0])}."
        return f"{cap(name(ab[1]))} hoort niet bij {name(ab[0])}."

    def row(ab: Row) -> str:
        """The row's text: "Kamptal – grüner veltliner"."""
        return f"{cap(ctx.words.name(ab[0]))} – {ctx.words.name(ab[1])}"

    return d.with_options(answers, pool, row, why, pick=pick)


def _pair_values(ctx: Generator, t: Template, e: Edge, role: str) -> list[str]:
    """The in-scope values of a role of an edge; for the asked role only factors of t.factor_kind (when set)."""
    values: list[str] = []
    for k in e.roles.get(role, ()):
        node = ctx.g.nodes[k]
        if not node.in_scope:
            continue
        if role != t.ask or t.of_kind(node):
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


def _fair_row(ctx: Generator, t: Template, a: str, b: str, used: set[str], file: str) -> bool:
    """A wrong row may join the question: its left and right are new, and its left doesn't contain or lie in a place
    already used (Niederösterreich next to the Kremstal shares its facts)."""
    if a in used or b in used:
        return False
    if t.factor_kind is FactorKind.SOIL and (not ctx.truth.absence_fair([a]) or not ctx.truth.outliers([a], [b], None)):
        return False   # a big region's soils are never all listed; a soil from next door may grow here too
    if ctx.truth.in_country(b, file) and not ctx.truth.outliers([a], [b], None):
        return False   # a value of this country is only wrong for an area when the facts place it far from there
    places = [x for x in used if isinstance(ctx.g.nodes[x], Place)]
    return not any(ctx.truth.related(a, x) or ctx.truth.related(x, a) for x in places)


def as_misconceptions(ctx: Generator, d: Draft[str], edge: Edge) -> Draft[Misconception] | None:
    """Answer: all right values as one option ("Een ligging recht op het zuiden en grote temperatuurverschillen").
    Wrong options: only the fact's misconceptions (wrong causes from other facts can be physically true as well), nodes
    shown by name like the answer; skipped with fewer than N_DISTRACTORS."""
    texts: set[Misconception] = {("misconception", k) for k in edge.misconceptions}
    if len(texts) < N_DISTRACTORS:
        return None

    def label(c: Misconception) -> str:
        """A misconception's name, or the right values joined."""
        if c[0] == "misconception":
            return cap(ctx.words.the(c[1]))
        return cap(join([ctx.words.the(k) for k in c]))

    def pick(qid: str, ans: Misconception, cands: list[Misconception], file: str) -> list[Misconception]:
        """A stable arbitrary pick of the misconceptions."""
        return sorted(cands, key=lambda c: digest(qid, *c))[:N_DISTRACTORS]

    def why(c: Misconception) -> str:
        """Every wrong option is a misconception."""
        return "Dit is niet goed."

    return d.with_options([tuple(sorted(d.answers))], list(texts), label, why, pick=pick)


def as_order(ctx: Generator, d: Draft[str], ordered: list[str]) -> Draft[Order]:
    """The order as one option ("Spätlese, Auslese, ..."); each wrong option swaps two neighbours."""
    name = ctx.words.name
    swaps: list[Order] = [tuple(ordered[:i] + [ordered[i + 1], ordered[i]] + ordered[i + 2:])
                          for i in range(len(ordered) - 1)]

    def label(o: Order) -> str:
        """The steps in this order, the first capitalised."""
        return ", ".join([cap(name(o[0])), *(name(k) for k in o[1:])])

    def why(o: Order) -> str:
        """The first pair this order swaps, the right way round."""
        i = next(i for i, (x, y) in enumerate(zip(o, ordered, strict=True)) if x != y)
        return f"{cap(name(ordered[i]))} komt vóór {name(ordered[i + 1])}."

    def pick(qid: str, ans: Order, cands: list[Order], file: str) -> list[Order]:
        """A stable arbitrary pick of the swaps."""
        return sorted(cands, key=lambda o: digest(qid, *o))[:N_DISTRACTORS]

    return d.with_options([tuple(ordered)], swaps, label, why, pick=pick)
