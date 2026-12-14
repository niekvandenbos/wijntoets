"""statement: "Welke bewering over X is juist?" One true sentence from a fact about area X; the wrong ones take
another fact about X and put in a value that is wrong there. Misconceptions of X's facts go first."""
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from generator.build import Draft
from generator.dutch import cap
from generator.kinds.templates import TEMPLATES, Template
from generator.output import N_DISTRACTORS, digest
from graph.edges import Edge
from graph.nodes import FactorKind

if TYPE_CHECKING:
    from generator import Generator

type Statement = tuple[str, str, str]   # (template kind or "misconception", edge id, value or misconception number)
Fact = tuple[Template, Edge, dict[str, tuple[str, ...]], list[str]]   # template, edge, given roles, asked values


@dataclass
class _Sentences:
    """The options of one statement question: their text, the fact each comes from, and which are true."""

    sentence: dict[Statement, str] = field(default_factory=dict)
    source: dict[Statement, Edge] = field(default_factory=dict)
    true: list[Statement] = field(default_factory=list)
    false: list[Statement] = field(default_factory=list)

    def add(self, key: Statement, text: str, edge: Edge) -> None:
        """Remember the text and the fact of an option."""
        self.sentence[key], self.source[key] = text, edge


def from_statements(ctx: Generator) -> Iterator[Draft[Statement]]:
    """One statement question per area with facts that have a statement template."""
    for area, facts in _facts_by_area(ctx).items():
        options = _sentences(ctx, area, facts)
        if len({k[1] for k in options.true}) < 1 or len(options.false) < N_DISTRACTORS:
            continue
        yield _draft(ctx, area, facts, options)


def _facts_by_area(ctx: Generator) -> dict[str, list[Fact]]:
    """Area -> the facts about it (one area only) that a template can turn into a sentence."""
    g = ctx.g
    by_area: dict[str, list[Fact]] = {}
    for t in TEMPLATES:
        if not t.statement:
            continue
        for edge in g.edges.values():
            if not t.fits(edge) or len(edge.roles.get("area", ())) != 1:
                continue
            area = edge.roles["area"][0]
            given = {r: ks for r, ks in edge.roles.items() if r != t.ask}
            values = [k for k in edge.roles[t.ask] if t.of_kind(g.nodes[k])]
            if values and g.nodes[area].in_scope:
                by_area.setdefault(area, []).append((t, edge, given, values))
    return by_area


def _sentences(ctx: Generator, area: str, facts: list[Fact]) -> _Sentences:
    """True sentences from every value of the facts, false ones from up to 4 wrong values per fact, and the facts'
    misconceptions (first)."""
    g, words, truth = ctx.g, ctx.words, ctx.truth
    out = _Sentences()
    for t, edge, given, values in facts:
        fill = words.fill(given)
        statement = t.statement or ""

        def say(value: str, statement: str = statement, fill: dict[str, str] = fill) -> str:
            """The template's sentence with this value filled in."""
            return cap(statement.format(**fill, ask=words.the(value)))

        also_right = truth.same_claim if t.superlative else truth.also_correct
        exclude = also_right(edge, t.ask, given)
        exclude |= truth.similar(exclude)
        for v in values:
            key = (t.kind, edge.id, v)
            out.add(key, say(v), edge)
            out.true.append(key)
        wrong = [c for c in ctx.rank.pool(values[0]) if c not in exclude]
        if t.factor_kind is FactorKind.SOIL:   # as in soil rows: only a small area, only soils placed far away
            wrong = truth.outliers([area], wrong, None) if truth.absence_fair([area]) else []
        for w in ctx.rank.ranked(f"statement:{area}", values[0], wrong, g.questions_file(edge.id))[:4]:
            key = (t.kind, edge.id, w)
            out.add(key, say(w), edge)
            out.false.append(key)
        for i, k in enumerate(edge.misconceptions):   # the fact's own sentence with a hand-picked wrong value
            key = ("misconception", edge.id, str(i))
            out.add(key, say(k), edge)
            out.false.insert(0, key)
    return out


def _draft(ctx: Generator, area: str, facts: list[Fact], options: _Sentences) -> Draft[Statement]:
    """The statement question about an area."""
    truth, words = ctx.truth, ctx.words
    source = options.source

    def pick(qid: str, answer: Statement, cands: list[Statement], file: str) -> list[Statement]:
        """Misconceptions first, then wrong values from different facts."""
        out, used = [], {answer[1]}
        for c in sorted(cands, key=lambda c: (c[0] != "misconception", digest(qid, *c))):
            if any(truth.nested(c[2], o[2]) for o in [answer, *out]):
                continue   # zoete and edelzoete witte wijn in two statements
            if c[1] not in used or c[0] == "misconception":
                out.append(c)
                used.add(c[1])
        return out[:N_DISTRACTORS]

    def explanation(answer: Statement) -> str:
        """The explanation of the fact the true sentence comes from."""
        return source[answer].explanation

    def why(option: Statement) -> str:
        """The explanation of the fact a false sentence comes from."""
        return f"Onjuist. {source[option].explanation}"

    def label(option: Statement) -> str:
        """The sentence of an option."""
        return options.sentence[option]

    edge_ids = dict.fromkeys(edge.id for _, edge, _, _ in facts)
    return Draft(id=f"statement:{area}", kind="statement", file=ctx.g.questions_file(area),
                 text=f"Welke bewering over {words.the(area)} is juist?", answers=options.true,
                 wrong=options.false, explanation=explanation, nodes=[area, *edge_ids],
                 label=label, pick=pick, why=why, taxonomy="inzicht")
