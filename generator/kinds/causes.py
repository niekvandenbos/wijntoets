"""chain: cause chains, A leads to B and B leads to C in the same place. Wrong options swap A and B, or B and C
(another cause in front can be physically true as well)."""
from collections.abc import Iterator
from typing import TYPE_CHECKING

from generator.build import Draft
from generator.dutch import cap
from generator.output import CLIMATE, N_DISTRACTORS, digest
from graph.edges import Causation

if TYPE_CHECKING:
    from generator import Generator

type Chain = tuple[str, str, str]   # (cause, middle, effect)


def from_causes(ctx: Generator) -> Iterator[Draft[Chain]]:
    """A chain question for every two facts in the same place where an effect of the first causes the second."""
    g = ctx.g
    causation = [e for e in g.of_type(Causation) if e.in_scope]
    for e1 in causation:
        for e2 in causation:
            if e1 is e2 or e1.context != e2.context or not set(e1.effect) & set(e2.cause):
                continue
            a, c = e1.cause[0], e2.effect[0]
            b = next(k for k in e1.effect if k in e2.cause)
            if not all(g.nodes[k].in_scope for k in (a, b, c, *e1.context)):
                continue
            # two effects of one cause (veel zon, goede afwatering) or two causes of one effect side by side
            # read as a chain that is partly true
            if c in e1.effect or a in e2.cause:
                continue
            yield _chain(ctx, e1, e2, (a, b, c))


def _chain(ctx: Generator, e1: Causation, e2: Causation, chain: Chain) -> Draft[Chain]:
    """The question "which chain leads to C" with A → B → C as the answer."""
    words = ctx.words
    a, b, c = chain
    place = e1.context
    where = f" {words.in_(place[0])}" if place else ""

    def label(x: Chain) -> str:
        """"Ondiep meer dichtbij → herfstmist → edelrot"."""
        return " → ".join([cap(words.name(x[0])), words.name(x[1]), words.name(x[2])])

    def pick(qid: str, answer: Chain, cands: list[Chain], file: str) -> list[Chain]:
        """The swapped first pair first."""
        return sorted(cands, key=lambda x: (x[0] != b, digest(qid, *x)))[:N_DISTRACTORS]

    def why(x: Chain) -> str:
        """Which pair is swapped."""
        if x[0] == b:
            return "De volgorde is andersom."
        return f"{cap(words.the(x[2]))} komt vóór {words.the(x[1])}."

    return Draft(id=f"chain:{e1.id}+{e2.id}", kind="chain", file=ctx.g.questions_file(e1.id),
                 text=f"Welke keten van oorzaak en gevolg leidt{where} tot {words.the(c)}?", answers=[chain],
                 wrong=[(b, a, c), (a, c, b)], explanation=f"{e1.explanation} {e2.explanation}",
                 nodes=[e1.id, e2.id, a, b, c, *place], label=label, pick=pick, why=why,
                 exam_term=e1.exam_term or CLIMATE, taxonomy="inzicht")
