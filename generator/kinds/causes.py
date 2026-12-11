"""chain: cause chains, A leads to B and B leads to C in the same place. Wrong options swap A and B, or B and C
(another cause in front can be physically true as well)."""
from graph import model as m

from ..build import Draft
from ..dutch import cap
from ..output import CLIMATE, N_DISTRACTORS, digest


def from_causes(ctx):
    g, words = ctx.g, ctx.words
    causation = [e for e in g.edges.values() if isinstance(e, m.Causation) and e.in_scope]
    for e1 in causation:
        for e2 in causation:
            ctx_place = e1.context
            if e1 is e2 or ctx_place != e2.context or not set(e1.effect) & set(e2.cause):
                continue
            a, c = e1.cause[0], e2.effect[0]
            b = next(k for k in e1.effect if k in e2.cause)
            if not all(g.nodes[k].in_scope for k in (a, b, c, *ctx_place)):
                continue
            # two effects of one cause (veel zon, goede afwatering) or two causes of one effect side by side
            # read as a chain that is partly true
            if c in e1.effect or a in e2.cause:
                continue
            say = lambda x: " → ".join([cap(words.name(x[0])), words.name(x[1]), words.name(x[2])])
            where = f" {words.in_(ctx_place[0])}" if ctx_place else ""

            def why(x, a=a, b=b):
                return "De volgorde is andersom." if x[0] == b else f"{cap(words.the(x[2]))} komt vóór {words.the(x[1])}."

            yield Draft(id=f"chain:{e1.id}+{e2.id}", kind="chain", file=g.country(e1.id),
                        text=f"Welke keten van oorzaak en gevolg leidt{where} tot {words.the(c)}?", answers=[(a, b, c)],
                        wrong=[(b, a, c), (a, c, b)], explanation=f"{e1.explanation} {e2.explanation}",
                        nodes=[e1.id, e2.id, a, b, c, *ctx_place], label=say,
                        pick=lambda qid, ans, cands, country, b=b: sorted(   # the swapped order first
                            cands, key=lambda x: (x[0] != b, digest(qid, *x)))[:N_DISTRACTORS],
                        why=why, exam_term=e1.exam_term or CLIMATE, taxonomy="inzicht")
