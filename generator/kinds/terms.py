"""Kinds about words: definition ("Wat betekent X?") and local grape names, synonym / synonym-of."""
from graph.edges import LabelTerm
from graph.nodes import Concept, Grape, Level

from ..build import Draft, term_of
from ..dutch import cap
from ..output import GRAPES


def definitions(ctx):
    g, words = ctx.g, ctx.words
    defined = [n for n in g.nodes.values() if isinstance(n, (Concept, Level)) and n.definition and n.in_scope]
    # label terms for one sweetness (demi-sec, halbtrocken, feinherb) mean the same: never wrong for each other
    sweetness: dict[str, set] = {}
    for e in g.edges.values():
        if isinstance(e, LabelTerm):
            for t in e.term:
                sweetness.setdefault(t, set()).update(g.style(s).sweetness for s in e.style if g.style(s).sweetness)
    for n in defined:
        same = {d.key for d in defined if sweetness.get(d.key, set()) & sweetness.get(n.key, set())}
        yield Draft(id=f"definition:{n.key}", kind="definition", file=g.country(n.key), text=f"Wat betekent '{n.name}'?",
                    answers=[n.key], exclude=same, wrong=[d.key for d in defined],
                    explanation=f"{n.name}: {n.definition}", nodes=[n.key], label=lambda k: g.nodes[k].definition,
                    why=lambda k: f"Dat is {words.name(k)}.", avoid=(n.name,), exam_term=term_of(g, n.key))


def synonyms(ctx):
    """Local grape names: "Hoe heet X in Y?" and the other way round (exam: "Wat is het synoniem in Frankrijk voor
    spätburgunder?")."""
    g, words = ctx.g, ctx.words
    for grape in g.nodes.values():
        if not isinstance(grape, Grape):
            continue
        seen = set()   # two local names in one place (cariñena, samsó): the first one is asked
        for syn in grape.synonyms:
            for where in [w for w in syn.where if w not in seen]:
                seen.add(where)
                # distractors: other local names first (Morillon, Muskateller), else plain grape names
                same = [x for x in g.nodes.values() if isinstance(x, Grape) and x.key != grape.key
                        and x.style == grape.style]
                others = [x.key for x in same if x.synonyms] or [x.key for x in same]
                local = {grape.key: syn.name} | {
                    x: next((s.name for s in g.nodes[x].synonyms), words.name(x)) for x in others}
                explanation = f"In {words.the(where)} heet {grape.name} ook {syn.name}."
                local_why = lambda k, local=local: (f"{cap(local[k])} is een andere naam voor {words.name(k)}."
                                                    if local[k] != words.name(k) else words.why(k))
                yield Draft(id=f"synonym:{grape.key}:{where}", kind="synonym", file=g.country(where),
                            text=f"Hoe heet {grape.name} {words.in_(where)}?", answers=[grape.key], wrong=others,
                            explanation=explanation, nodes=[grape.key, where], label=lambda k, local=local: local[k],
                            why=local_why, exam_term=GRAPES)
                yield Draft(id=f"synonym-of:{grape.key}:{where}", kind="synonym-of", file=g.country(where),
                            text=f"Welke druif heet {words.in_(where)} {syn.name}?", answers=[grape.key],
                            wrong=[x.key for x in same], explanation=explanation, nodes=[grape.key, where],
                            exam_term=GRAPES,
                            label=words.name)   # the local name in the question is the point, no leak
