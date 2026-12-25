"""Kinds about words: definition ("Wat betekent X?") and local grape names, synonym / synonym-of."""
from collections.abc import Iterator
from typing import TYPE_CHECKING

from generator.build import Draft, term_of
from generator.dutch import cap
from generator.output import GRAPES
from graph.edges import LabelTerm
from graph.graph import Graph
from graph.nodes import Concept, Grape, Level, Sweetness, Synonym

if TYPE_CHECKING:
    from generator import Generator


def definitions(ctx: Generator) -> Iterator[Draft[str]]:
    """"Wat betekent X?" for every defined concept and level; the wrong options are other definitions."""
    g, words = ctx.g, ctx.words
    defined: list[Concept | Level] = [
        n for n in g.nodes.values() if isinstance(n, (Concept, Level)) and n.definition and n.in_scope]
    definition = {n.key: n.definition for n in defined if n.definition}   # narrows to str
    sweetness = _sweetness(g)
    for n in defined:
        # label terms for one sweetness (demi-sec, halbtrocken, feinherb) mean the same: never wrong for each other
        same = {d.key for d in defined if sweetness.get(d.key, set()) & sweetness.get(n.key, set())}
        asked = f"Wat betekent '{n.name}'?"
        wrong = [d.key for d in defined]
        if isinstance(n, Concept):
            if n.distractors:   # may be out of scope: written only to be a wrong option
                wrong = list(n.distractors)
                definition |= {k: g.get(k, Concept).definition or "" for k in wrong}
            same |= set(n.similar)
            asked = n.question or asked
        yield Draft(id=f"definition:{n.key}", kind="definition", file=g.questions_file(n.key),
                    text=asked, answers=[n.key], exclude=same, wrong=wrong,
                    explanation=f"{n.name}: {n.definition}", nodes=[n.key], label=definition.__getitem__,
                    why=lambda k: f"Dat is {words.name(k)}.", avoid=(n.name,), exam_term=term_of(g, n.key))


def _sweetness(g: Graph) -> dict[str, set[Sweetness]]:
    """Label term -> the sweetness of the styles it stands for."""
    out: dict[str, set[Sweetness]] = {}
    for e in g.of_type(LabelTerm):
        sweet = {g.style(s).sweetness for s in e.style}
        for t in e.term:
            out.setdefault(t, set()).update(x for x in sweet if x)
    return out


def synonyms(ctx: Generator) -> Iterator[Draft[str]]:
    """Local grape names: "Hoe heet X in Y?" and the other way round (exam: "Wat is het synoniem in Frankrijk voor
    spätburgunder?")."""
    for grape in ctx.g.nodes.values():
        if not isinstance(grape, Grape):
            continue
        seen = set()   # two local names in one place (cariñena, samsó): the first one is asked
        for syn in grape.synonyms:
            for where in [w for w in syn.where if w not in seen]:
                seen.add(where)
                yield from _synonym(ctx, grape, syn, where)


def _synonym(ctx: Generator, grape: Grape, syn: Synonym, where: str) -> Iterator[Draft[str]]:
    """The synonym and synonym-of questions about one local name of a grape."""
    g, words = ctx.g, ctx.words
    # distractors: other local names first (Morillon, Muskateller), else plain grape names
    same = [x for x in g.nodes.values() if isinstance(x, Grape) and x.key != grape.key and x.style == grape.style]
    others = [x.key for x in same if x.synonyms] or [x.key for x in same]
    local = {grape.key: syn.name}
    for x in others:
        local[x] = next((s.name for s in g.nodes[x].synonyms), words.name(x))
    explanation = f"In {words.the(where)} heet {grape.name} ook {syn.name}."

    def why(k: str) -> str:
        """The grape a wrong local name stands for."""
        if local[k] != words.name(k):
            return f"{cap(local[k])} is een andere naam voor {words.name(k)}."
        return words.why(k)

    yield Draft(id=f"synonym:{grape.key}:{where}", kind="synonym", file=g.questions_file(where),
                text=f"Hoe heet {grape.name} {words.in_(where)}?", answers=[grape.key], wrong=others,
                explanation=explanation, nodes=[grape.key, where], label=local.__getitem__, why=why,
                exam_term=GRAPES)
    def what(k: str) -> str:
        """What the wrong grape is: its definition tells welschriesling from riesling better than where it grows."""
        other = g.get(k, Grape)
        return f"{cap(other.name)}: {other.definition}" if other.definition else words.why(k)

    yield Draft(id=f"synonym-of:{grape.key}:{where}", kind="synonym-of", file=g.questions_file(where),
                text=f"Welke druif heet {words.in_(where)} {syn.name}?", answers=[grape.key],
                wrong=[x.key for x in same], explanation=explanation, nodes=[grape.key, where], why=what,
                exam_term=GRAPES,
                label=words.name)   # the local name in the question is the point, no leak
