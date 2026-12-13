"""Option forms beyond "one node": each takes a Draft whose `answers` are the right values and `wrong` the wrong
values, and returns the Draft with tuple options (sets, table rows, misconception texts, orders), or None when the form
can't be made fairly."""
import re
from dataclasses import replace
from itertools import combinations

from graph.edges import Edge
from graph.nodes import Place

from .build import Draft
from .dutch import cap, join
from .output import N_DISTRACTORS, digest

SET_SIZE = 3                 # members shown in a set option (fewer when the fact has fewer)


def as_set(ctx, d: Draft, all_wrong: bool = False, areas=()) -> Draft | None:
    """Answer: SET_SIZE members of the fact. Each wrong set keeps one different true member, shares one wrong
    member with the other wrong set and fills up with its own wrong members ({A, B}: {A, w} and {B, w}). Then every
    option holds members that appear equally often, so counting members gives nothing away (one-swap sets do:
    the answer is exactly the members seen twice). all_wrong: the wrong sets hold only wrong members, no overlap."""
    members = d.answers
    if len(members) < 2:
        return None
    size = min(len(members), SET_SIZE)
    wrong = [w for w in d.wrong if w not in d.exclude and w not in members
             and not any(ctx.truth.nested(w, k) for k in members)]
    if all_wrong and areas:   # no true member at all claims "none of these grow here": only far-away values
        wrong = [w for w in wrong if w in set(ctx.truth.outliers(areas, wrong, None))]
    answers = [tuple(sorted(c)) for c in combinations(sorted(members), size)]
    keep = 0 if all_wrong else 1   # true members per wrong set
    pool = lambda ans: [tuple(sorted(t + w)) for t in combinations(ans, keep)
                        for w in combinations(wrong, size - keep)]
    first_wrong = lambda c: next(x for x in c if x not in members)

    def pick(qid, ans, cands, country):
        rank = ctx.rank.ranked(qid, ans[0], wrong, country)
        if all_wrong:
            out = [rank[:size], rank[size:2 * size]]
        else:
            t1, t2 = sorted(ans, key=lambda k: digest(qid, k))[:2]
            shared, rest = rank[:1], rank[1:]
            out = [[t1, *shared, *rest[:size - 2]], [t2, *shared, *rest[size - 2:2 * size - 4]]]
        out = [tuple(sorted(c)) for c in out if len(c) == size]
        return out if all(c in cands for c in out) else []

    return replace(d, answers=answers, exclude=set(), wrong=pool, label=ctx.words.names, pick=pick,
                   why=lambda c: ctx.words.why(first_wrong(c)), together=True)


def as_pair(ctx, d: Draft, edge: Edge, t) -> Draft | None:
    """A table row "gebied – druif". Answer: (left, right) from this edge (t.pair, t.ask). Distractors: rows made of
    lefts and rights of other edges of the same type that don't belong together, each with a left and a right not used
    elsewhere in the question."""
    def values(e, role):
        return [k for k in e.roles.get(role, ()) if ctx.g.nodes[k].in_scope
                and (t.factor_kind is None or role != t.ask or ctx.g.nodes[k].kind == t.factor_kind)]
    same = [e for e in ctx.g.of_type(type(edge)) if e.in_scope
            and all(r in e.roles for r in t.needs) and values(e, t.ask)]
    lefts = list(dict.fromkeys(k for e in same for k in values(e, t.pair)))
    rights = list(dict.fromkeys(k for e in same for k in values(e, t.ask)))
    # a row whose area names its value (Muscat de Rivesaltes – muscat) gives itself away
    answers = [(a, b) for a in values(edge, t.pair) for b in values(edge, t.ask)
               if not any(re.search(rf"\b{re.escape(n)}\b", ctx.words.name(a).lower()) for n in ctx.words.all_names(b))]
    if not answers or len(lefts) < 1 + N_DISTRACTORS:
        return None
    partner_map: dict[str, list[str]] = {}
    for e in ctx.g.edges.values():
        for b in e.roles.get(t.ask, ()):
            partner_map.setdefault(b, []).extend(e.roles.get(t.pair, ()))
    partners = lambda b: partner_map.get(b, [])

    def linked(a, b):   # true for a, a place in it or its region; a value that reads the same as b counts as b
        key = ("linked", t.kind, a, b)   # the same for every question of this template
        if key not in ctx.cache:
            ctx.cache[key] = (any(ctx.truth.related(k, a) for x in {b} | ctx.truth.similar({b}) for k in partners(x))
                              or b in ctx.truth.country_grapes([a]) or b in ctx.truth.not_wrong_here([a], [b]))
        return ctx.cache[key]
    pool = lambda ans: [(a, b) for a in lefts for b in rights if a != ans[0] and b != ans[1] and not linked(a, b)]

    def pick(qid, ans, cands, country):
        out, used = [], {ans[0], ans[1]}
        for a, b in sorted(cands, key=lambda c: (not ctx.truth.in_country(c[0], country), digest(qid, *c))):
            if len(out) == N_DISTRACTORS:
                break
            if a in used or b in used:
                continue
            # an area that contains or lies in another area of the question shares its facts (Niederösterreich
            # next to the Kremstal), so it never makes a wrong row
            nested = any(ctx.truth.related(a, x) or ctx.truth.related(x, a) for x in used
                         if isinstance(ctx.g.nodes[x], Place))
            if t.factor_kind == "soil" and (ctx.truth.big(a) or not ctx.truth.outliers([a], [b], None)):
                continue   # a big region's soils are never all listed; a soil from next door may grow here too
            if not nested:
                out.append((a, b))
                used |= {a, b}
        return out[:N_DISTRACTORS]

    def why(ab):
        where = list(dict.fromkeys(partners(ab[1])))
        name = ctx.words.name
        return (f"{cap(name(ab[1]))} hoort bij {join([name(k) for k in where[:3]])}, niet bij {name(ab[0])}."
                if where else f"{cap(name(ab[1]))} hoort niet bij {name(ab[0])}.")

    row = lambda ab: f"{cap(ctx.words.name(ab[0]))} – {ctx.words.name(ab[1])}"
    return replace(d, answers=answers, exclude=set(), wrong=pool, label=row, pick=pick, why=why)


def as_misconceptions(ctx, d: Draft, edge: Edge) -> Draft | None:
    """Answer: all right values as one option ("Een ligging recht op het zuiden en grote temperatuurverschillen").
    Wrong options: only the fact's misconceptions (wrong causes from other facts can be physically true as well);
    skipped with fewer than N_DISTRACTORS."""
    texts = {("misconception", s.rstrip(".")) for s in edge.misconceptions}
    if len(texts) < N_DISTRACTORS:
        return None
    label = lambda c: c[1] if c[0] == "misconception" else cap(join([ctx.words.the(k) for k in c]))
    return replace(d, answers=[tuple(sorted(d.answers))], exclude=set(), wrong=list(texts), label=label,
                   pick=lambda qid, ans, cands, country: sorted(cands, key=lambda c: digest(qid, *c))[:N_DISTRACTORS],
                   why=lambda c: "Dit is een veelgemaakte denkfout.")


def as_order(ctx, d: Draft, ordered: list[str]) -> Draft:
    """The order as one option ("Spätlese, Auslese, ..."); each wrong option swaps two neighbours."""
    name = ctx.words.name
    swaps = [tuple(ordered[:i] + [ordered[i + 1], ordered[i]] + ordered[i + 2:]) for i in range(len(ordered) - 1)]
    label = lambda o: ", ".join([cap(name(o[0])), *(name(k) for k in o[1:])])

    def why(o):
        i = next(i for i, (x, y) in enumerate(zip(o, ordered)) if x != y)
        return f"{cap(name(ordered[i]))} komt vóór {name(ordered[i + 1])}."
    return replace(d, answers=[tuple(ordered)], exclude=set(), wrong=swaps, label=label, why=why,
                   pick=lambda qid, ans, cands, c: sorted(cands, key=lambda o: digest(qid, *o))[:N_DISTRACTORS])
