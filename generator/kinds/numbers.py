"""Kinds from numbers: measure(-highest/-lowest) from Measure edges, aroma from HasAroma, profile-most from
Grape.profile."""
from graph import model as m

from ..build import Draft
from ..dutch import MONTHS, WINE, cap, dutch, join
from ..output import GRAPES, MAKING, N_DISTRACTORS, TASTING
from ..rank import pick_any

QUANTITY = {"temperature": "temperatuur", "pressure": "druk in de fles"}   # Measure quantity -> Dutch noun
PROFILE = {"tannin": "tannine", "acidity": "zuren", "body": "body"}   # profile scales asked, Dutch noun
PROFILE_GAP = 3              # "most tannin": every wrong grape scores at least this much lower (no contested pairs)


def measures(ctx):
    """The value of one subject ("Welke temperatuur hoort bij ...?"; wrong values of other subjects of the quantity,
    never overlapping the right one; too few: no question) and per quantity the subject with the highest and the lowest
    value (computed, like the largest area; only options that don't overlap the answer). Months are asked per
    hemisphere ("Wanneer valt de oogst op het zuidelijk halfrond?"), not per country: that would be the same question
    with the same options."""
    g, words = ctx.g, ctx.words
    by_quantity: dict[str, list[m.Measure]] = {}
    for e in g.edges.values():
        if isinstance(e, m.Measure) and e.in_scope and all(g.nodes[k].in_scope for k in e.node_keys):
            by_quantity.setdefault(e.quantity, []).append(e)
    for quantity, edges in by_quantity.items():
        month, unit = quantity == "month", edges[0].unit
        span = {e.id: (e.low, e.low if e.high is None else e.high) for e in edges}
        apart = lambda a, b: a[1] < b[0] or b[1] < a[0]
        say = (lambda r: "–".join(dict.fromkeys(MONTHS[int(x) - 1] for x in r))) if month else (
            lambda r, unit=unit: f"{dutch(r[0])}{'' if r[0] == r[1] else '–' + dutch(r[1])} {unit}")
        label = lambda e, areas: " ".join([words.the(e.subject[0]),
                                           *(f"van {WINE.get(g.style(s).color) or words.name(s)}" for s in e.style),
                                           *(words.in_(a) for a in areas)])
        for e in edges:
            mine, areas = span[e.id], e.area
            others = {span[o.id]: o for o in edges if apart(span[o.id], mine)}
            why = lambda r, others=others: f"{say(r)} hoort bij {label(others[r], others[r].area)}."
            text = f"Wanneer valt {label(e, areas)}?" if month else f"Welke {QUANTITY[quantity]} hoort bij {label(e, areas)}?"
            yield Draft(id=f"measure:{e.id}", kind="measure", file=g.country(e.id), text=text, answers=[mine],
                        wrong=list(others), explanation=e.explanation, nodes=[e.id, *e.node_keys], label=say, why=why,
                        pick=lambda qid, a, cands, c: sorted(cands, key=lambda r: (abs(r[0] - a[0]), r))[:N_DISTRACTORS],
                        exam_term=e.exam_term or MAKING, date_sensitive=e.date_sensitive)
        files = [g.country(e.id) for e in edges]
        for word, sign in () if month else (("highest", 1), ("lowest", -1)):
            noun = QUANTITY[quantity]
            top = max(edges, key=lambda e: sign * span[e.id][sign > 0])
            below = [e.id for e in edges if (span[e.id][1] < span[top.id][0] if sign > 0
                                             else span[e.id][0] > span[top.id][1])]
            values = {e.id: f"{cap(label(e, e.area))}: {say(span[e.id])}." for e in edges}
            yield Draft(id=f"measure-{word}:{quantity}", kind=f"measure-{word}", file=max(files, key=files.count),
                        text=f"Waarbij is de {noun} het {'hoogst' if sign > 0 else 'laagst'}?", answers=[top.id],
                        wrong=below, explanation=" ".join(values[k] for k in [top.id, *below]),
                        nodes=[k for e in edges for k in (e.id, *e.node_keys)],
                        label=lambda k: label(g.edges[k], g.edges[k].area), why=values.get,
                        exam_term=top.exam_term or MAKING, pick=pick_any)


def aromas(ctx):
    """HasAroma: "Welk aroma hoort typisch bij sauvignon blanc?" One aroma of the fact. Wrong options are aromas of
    other subjects of the same colour (rozen for sauvignon blanc; another colour only when there are too few, else
    "which one is a white-wine aroma" gives it away), never from a wheel group of any aroma the subject has: unstated
    is not false, a grape that smells of blackberry may well smell of blackcurrant."""
    g, words = ctx.g, ctx.words
    facts = [e for e in g.edges.values() if isinstance(e, m.HasAroma)]
    has: dict[str, set[str]] = {}   # subject -> all its aromas
    for e in facts:
        for s in e.subject:
            has.setdefault(s, set()).update(e.aroma)

    def colours(e):
        styles = e.style or [x for s in e.subject for x in
                             [getattr(g.nodes[s], "style", None), *getattr(g.nodes[s], "styles", ())] if x]
        return {g.style(x).color for x in styles} - {None}
    for e in facts:
        if not e.in_scope or not all(g.nodes[k].in_scope for k in e.node_keys):
            continue
        subjects, mine = e.subject, set().union(*(has[s] for s in e.subject))
        if not colours(e):
            continue   # no colour: no way to tell a fair wrong aroma
        groups = {g.nodes[a].parent for a in mine}
        other = [(bool(colours(f) & colours(e)), a) for f in facts if f.in_scope and not set(f.subject) & set(subjects)
                 for a in f.aroma if a not in mine and g.nodes[a].parent not in groups]
        wrong = [a for same, a in other if same]
        if len(set(wrong)) < N_DISTRACTORS:
            wrong += [a for same, a in other if not same]
        where = "".join(f" {words.in_(a)}" for a in e.area)
        style = "".join(f" ({words.name(s)})" for s in e.style)
        typical = lambda k: f"{cap(words.name(k))} is typisch voor {join([words.name(f.subject[0]) for f in facts if k in f.aroma])}."
        yield Draft(id=f"aroma:{e.id}", kind="aroma", file=g.country(e.id),
                    text=f"Welk aroma hoort typisch bij {join([words.the(s) for s in subjects])}{style}{where}?",
                    answers=[a for a in e.aroma if g.nodes[a].in_scope], wrong=list(dict.fromkeys(wrong)),
                    explanation=e.explanation, nodes=[e.id, *e.node_keys], why=typical,
                    exam_term=e.exam_term or TASTING, date_sensitive=e.date_sensitive)


def profiles(ctx):
    """Grape.profile: "Welke druif geeft doorgaans de meeste tannine?" (computed, like the largest area). Only grapes
    scoring at least PROFILE_GAP lower are wrong options; grapes in between are left out, so no contested pairs."""
    g, words = ctx.g, ctx.words
    grapes = [n for n in g.nodes.values() if isinstance(n, m.Grape) and n.in_scope and n.profile]
    for scale, noun in PROFILE.items():
        rated = {x.key: x.profile[scale] for x in grapes if scale in x.profile}
        if not rated:
            continue
        top = max(rated.values())
        best = [k for k, v in rated.items() if v == top]
        files = [g.country(k) for k in best]
        yield Draft(id=f"profile-most:{scale}", kind="profile-most", file=max(files, key=files.count),
                    text=f"Welke druif geeft doorgaans de meeste {noun}?", answers=best,
                    wrong=[k for k, v in rated.items() if v <= top - PROFILE_GAP],
                    explanation=lambda a, noun=noun: f"{cap(words.name(a))} geeft doorgaans wijn met veel {noun}.",
                    nodes=[*best, *rated], exam_term=GRAPES,
                    why=lambda k, noun=noun: f"{cap(words.name(k))} geeft doorgaans duidelijk minder {noun}.")
