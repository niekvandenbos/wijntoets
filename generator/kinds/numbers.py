"""Kinds from numbers: measure(-highest/-lowest) from Measure edges, aroma from HasAroma, profile-most from
Grape.profile."""
from collections.abc import Iterator
from typing import TYPE_CHECKING

from generator.build import Draft
from generator.dutch import MONTHS, WINE, cap, dutch, join
from generator.output import GRAPES, MAKING, N_DISTRACTORS, TASTING
from generator.rank import pick_any
from graph.edges import HasAroma, Measure, Quantity
from graph.fields import Number
from graph.nodes import Aroma, Color, Grape, Wine

if TYPE_CHECKING:
    from generator import Generator

# Measure quantity -> Dutch noun (months are asked as "wanneer", see measures)
QUANTITY: dict[Quantity, str] = {"temperature": "temperatuur", "pressure": "druk in de fles"}
PROFILE = {"tannin": "tannine", "acidity": "zuren", "body": "body"}   # profile scales asked, Dutch noun
PROFILE_GAP = 3              # "most tannin": every wrong grape scores at least this much lower (no contested pairs)

type Span = tuple[Number, Number]   # (low, high) of a measure; low == high for one value


def measures(ctx: Generator) -> Iterator[Draft[Span] | Draft[str]]:
    """The value of one subject ("Welke temperatuur hoort bij ...?"; wrong values of other subjects of the quantity,
    never overlapping the right one; too few: no question) and per quantity the subject with the highest and the lowest
    value (computed, like the largest area; only options that don't overlap the answer). Months are asked per
    hemisphere ("Wanneer valt de oogst op het zuidelijk halfrond?"), not per country: that would be the same question
    with the same options."""
    g = ctx.g
    by_quantity: dict[Quantity, list[Measure]] = {}
    for e in g.of_type(Measure):
        if e.in_scope and all(g.nodes[k].in_scope for k in e.node_keys):
            by_quantity.setdefault(e.quantity, []).append(e)
    for quantity, edges in by_quantity.items():
        span = {e.id: _span(e) for e in edges}
        for e in edges:
            yield _measure(ctx, e, edges, span)
        if quantity != "month":
            yield _extreme(ctx, quantity, edges, span, "highest", 1)
            yield _extreme(ctx, quantity, edges, span, "lowest", -1)


def _span(e: Measure) -> Span:
    """(low, high) of a measure."""
    return e.low, e.low if e.high is None else e.high


def _apart(a: Span, b: Span) -> bool:
    """Whether two spans don't overlap."""
    return a[1] < b[0] or b[1] < a[0]


def _nearest(qid: str, answer: Span, cands: list[Span], file: str) -> list[Span]:
    """The values closest to the answer (ties by value)."""
    return sorted(cands, key=lambda r: (abs(r[0] - answer[0]), r))[:N_DISTRACTORS]


def _say(e: Measure, r: Span) -> str:
    """A value as an option: "september–oktober" for months, else "12–18 °C" (Dutch numbers)."""
    if e.quantity == "month":
        return "–".join(dict.fromkeys(MONTHS[int(x) - 1] for x in r))
    high = "" if r[0] == r[1] else "–" + dutch(r[1])
    return f"{dutch(r[0])}{high} {e.unit}"


def _subject(ctx: Generator, e: Measure) -> str:
    """What the measure is about: "de gisting van witte wijn op het zuidelijk halfrond"."""
    words = ctx.words
    styles = []
    for s in e.style:
        color = ctx.g.style(s).color
        wine = WINE.get(color) if color else None   # "van witte wijn", else the style's own name
        styles.append(f"van {wine or words.name(s)}")
    return " ".join([words.the(e.subject[0]), *styles, *(words.in_(a) for a in e.area)])


def _measure(ctx: Generator, e: Measure, edges: list[Measure], span: dict[str, Span]) -> Draft[Span]:
    """The value of one measure; wrong options are values of other measures of the quantity that don't overlap it."""
    mine = span[e.id]
    others = {span[o.id]: o for o in edges if _apart(span[o.id], mine)}   # value -> a measure that has it

    def label(r: Span) -> str:
        """The value as text."""
        return _say(e, r)

    def why(r: Span) -> str:
        """What a wrong value belongs to."""
        return f"{_say(e, r)} hoort bij {_subject(ctx, others[r])}."

    subject = _subject(ctx, e)
    month = e.quantity == "month"
    text = f"Wanneer valt {subject}?" if month else f"Welke {QUANTITY[e.quantity]} hoort bij {subject}?"
    return Draft(id=f"measure:{e.id}", kind="measure", file=ctx.g.questions_file(e.id), text=text, answers=[mine],
                 wrong=list(others), explanation=e.explanation, nodes=[e.id, *e.node_keys], label=label, why=why,
                 pick=_nearest, exam_term=e.exam_term or MAKING, date_sensitive=e.date_sensitive)


def _extreme(ctx: Generator, quantity: Quantity, edges: list[Measure], span: dict[str, Span], word: str, sign: int
             ) -> Draft[str]:
    """The measure with the highest (sign 1) or lowest (sign -1) value; wrong options lie wholly below (above) it."""
    g = ctx.g
    top = max(edges, key=lambda e: sign * span[e.id][1 if sign > 0 else 0])
    low, high = span[top.id]
    # wholly below the highest value, or above the lowest
    below = ([e.id for e in edges if span[e.id][1] < low] if sign > 0
             else [e.id for e in edges if span[e.id][0] > high])
    by_id = {e.id: e for e in edges}
    values = {e.id: f"{cap(_subject(ctx, e))}: {_say(e, span[e.id])}." for e in edges}
    files = [g.questions_file(e.id) for e in edges]

    def label(k: str) -> str:
        """The subject of a measure."""
        return _subject(ctx, by_id[k])

    return Draft(id=f"measure-{word}:{quantity}", kind=f"measure-{word}", file=max(files, key=files.count),
                 text=f"Waarbij is de {QUANTITY[quantity]} het {'hoogst' if sign > 0 else 'laagst'}?",
                 answers=[top.id], wrong=below, explanation=" ".join(values[k] for k in [top.id, *below]),
                 nodes=[k for e in edges for k in (e.id, *e.node_keys)], label=label, why=values.__getitem__,
                 exam_term=top.exam_term or MAKING, pick=pick_any)


def aromas(ctx: Generator) -> Iterator[Draft[str]]:
    """HasAroma: "Welk aroma hoort typisch bij sauvignon blanc?" One aroma of the fact. Wrong options are aromas of
    other subjects of the same colour (rozen for sauvignon blanc; another colour only when there are too few, else
    "which one is a white-wine aroma" gives it away), never from a wheel group of any aroma the subject has: unstated
    is not false, a grape that smells of blackberry may well smell of blackcurrant."""
    g = ctx.g
    facts = g.of_type(HasAroma)
    has: dict[str, set[str]] = {}   # subject -> all its aromas
    for e in facts:
        for s in e.subject:
            has.setdefault(s, set()).update(e.aroma)
    for e in facts:
        if not e.in_scope or not all(g.nodes[k].in_scope for k in e.node_keys):
            continue
        if not _colours(ctx, e):
            continue   # no colour: no way to tell a fair wrong aroma
        yield _aroma(ctx, e, facts, set().union(*(has[s] for s in e.subject)))


def _colours(ctx: Generator, e: HasAroma) -> set[Color]:
    """The colours of the fact's style, else of its subjects' styles."""
    g = ctx.g
    styles = list(e.style)
    if not styles:
        for s in e.subject:
            node = g.nodes[s]
            if isinstance(node, Grape) and node.style:
                styles.append(node.style)
            elif isinstance(node, Wine):
                styles.extend(node.styles)
    colours = set()
    for x in styles:
        color = g.style(x).color
        if color is not None:
            colours.add(color)
    return colours


def _aroma(ctx: Generator, e: HasAroma, facts: list[HasAroma], mine: set[str]) -> Draft[str]:
    """The aroma question about one fact; `mine` holds every aroma of its subjects."""
    g, words = ctx.g, ctx.words
    colours = _colours(ctx, e)
    groups = {g.get(a, Aroma).parent for a in mine}
    same_colour, other_colour = [], []
    for f in facts:
        if not f.in_scope or set(f.subject) & set(e.subject):
            continue
        fits = bool(_colours(ctx, f) & colours)
        for a in f.aroma:
            if a not in mine and g.get(a, Aroma).parent not in groups:
                (same_colour if fits else other_colour).append(a)
    wrong = same_colour if len(set(same_colour)) >= N_DISTRACTORS else same_colour + other_colour
    where = "".join(f" {words.in_(a)}" for a in e.area)
    style = "".join(f" ({words.name(s)})" for s in e.style)

    def typical(k: str) -> str:
        """The subjects a wrong aroma is typical for."""
        subjects = [words.name(f.subject[0]) for f in facts if k in f.aroma]
        return f"{cap(words.name(k))} is typisch voor {join(subjects)}."

    return Draft(id=f"aroma:{e.id}", kind="aroma", file=g.questions_file(e.id),
                 text=f"Welk aroma hoort typisch bij {join([words.the(s) for s in e.subject])}{style}{where}?",
                 answers=[a for a in e.aroma if g.nodes[a].in_scope], wrong=list(dict.fromkeys(wrong)),
                 explanation=e.explanation, nodes=[e.id, *e.node_keys], why=typical,
                 exam_term=e.exam_term or TASTING, date_sensitive=e.date_sensitive)


def profiles(ctx: Generator) -> Iterator[Draft[str]]:
    """Grape.profile: "Welke druif geeft doorgaans de meeste tannine?" (computed, like the largest area). Only grapes
    scoring at least PROFILE_GAP lower are wrong options; grapes in between are left out, so no contested pairs."""
    g, words = ctx.g, ctx.words
    grapes = [n for n in g.nodes_of(Grape) if n.in_scope and n.profile]
    for scale, noun in PROFILE.items():
        rated = {x.key: x.profile[scale] for x in grapes if x.profile and scale in x.profile}
        if not rated:
            continue
        top = max(rated.values())
        best = [k for k, v in rated.items() if v == top]
        files = [g.questions_file(k) for k in best]

        def explanation(a: str, noun: str = noun) -> str:
            """The answer gives much of it."""
            return f"{cap(words.name(a))} geeft doorgaans wijn met veel {noun}."

        def why(k: str, noun: str = noun) -> str:
            """A wrong grape gives clearly less."""
            return f"{cap(words.name(k))} geeft doorgaans duidelijk minder {noun}."

        yield Draft(id=f"profile-most:{scale}", kind="profile-most", file=max(files, key=files.count),
                    text=f"Welke druif geeft doorgaans de meeste {noun}?", answers=best,
                    wrong=[k for k, v in rated.items() if v <= top - PROFILE_GAP],
                    explanation=explanation, nodes=[*best, *rated], exam_term=GRAPES, why=why)
