"""Wrong-option candidates of the answer's sort, ranked most plausible first."""
import difflib
import functools
import math

from graph.nodes import Aroma, Concept, Factor, Grape, Level, Place, Style
from graph.graph import Graph

from .dutch import Words
from .output import N_DISTRACTORS, digest
from .truth import Truth

SPELLING_VARIANT = 0.92      # text this similar to the answer is a spelling variant, never a fair distractor
GEO_KM = 300                 # closeness bonus for places on the map has dropped to 1/e at this distance


def lex(a: str, b: str) -> float:
    """Spelling similarity 0..1 (Pouilly-Fuissé / Pouilly-Fumé ≈ 0.77)."""
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def pick_any(qid: str, answer, candidates: list, country: str | None) -> list:
    """Stable arbitrary pick, for options that are all equally fair (the true values in a NOT question)."""
    return sorted(candidates, key=lambda k: digest(qid, k))[:N_DISTRACTORS]


class Ranker:
    def __init__(self, graph: Graph, truth: Truth, words: Words):
        self.g, self.truth, self.words = graph, truth, words
        self.vec = self.feature_vectors()

    def feature_vectors(self) -> dict[str, dict[str, float]]:
        """Per node: the nodes it shares a fact with, its ancestors and the nodes its fields point at, weighted by
        IDF (sharing a rare neighbour says more than sharing the country)."""
        feats: dict[str, set[str]] = {k: set() for k in self.g.nodes}
        for edge in self.g.edges.values():
            keys = edge.node_keys
            for k in keys:
                feats[k].update(x for x in keys if x != k)
        for node in self.g.nodes.values():
            feats[node.key].update(self.g.ancestors(node.key))
            for field in ("style", "classification", "part_of", "located_in"):
                if getattr(node, field, None):
                    feats[node.key].add(getattr(node, field))
        df: dict[str, int] = {}
        for fs in feats.values():
            for f in fs:
                df[f] = df.get(f, 0) + 1
        n = len(feats)
        return {k: {f: math.log(n / df[f]) for f in fs} for k, fs in feats.items()}

    def cosine(self, a: str, b: str) -> float:
        va, vb = self.vec.get(a, {}), self.vec.get(b, {})
        dot = sum(w * vb[f] for f, w in va.items() if f in vb)
        norm = math.sqrt(sum(w * w for w in va.values()) * sum(w * w for w in vb.values()))
        return dot / norm if norm else 0.0

    def pool(self, answer: str) -> list[str]:
        """Candidates of the same sort as the answer (same class, and same kind/classification/style shape)."""
        a = self.g.nodes[answer]
        def same(c):
            if type(c) is not type(a) or c.key == answer:
                return False
            if isinstance(a, (Place, Factor, Concept)):
                return c.kind == a.kind
            if isinstance(a, Style):
                if a.color is None:   # a sweetness level or "sparkling": compare like with like
                    return (c.color, c.sweetness is None, c.sparkling) == (None, a.sweetness is None, a.sparkling)
                return c.color is not None and c.sparkling == a.sparkling   # wines with a colour: rood, droge witte wijn
            if isinstance(a, Level):
                return c.classification == a.classification
            if isinstance(a, Aroma):   # aromas, not the groups or categories of the wheel
                return c.depth == a.depth
            return True
        return [c.key for c in self.g.nodes.values() if same(c)]

    def ranked(self, qid: str, answer: str, candidates: list[str], country: str | None) -> list[str]:
        """Most plausible first: same colour/parent/kind, then shared neighbours in the graph, closeness on the map,
        similar spelling and the same country. Spelling variants and synonyms of the answer are dropped."""
        a = self.g.nodes[answer]
        taken = self.words.all_names(answer)
        def ok(c):
            names = self.words.all_names(c)
            return not names & taken and max(lex(x, y) for x in names for y in taken) < SPELLING_VARIANT
        def score(c):
            n = self.g.nodes[c]
            similar = (isinstance(n, Grape) and n.style == a.style
                       or isinstance(n, Place) and n.located_in == a.located_in
                       or isinstance(n, Style) and n.color == a.color
                       or isinstance(n, Level) and n.classification == getattr(a, "classification", None)
                       or isinstance(n, Concept) and n.kind == getattr(a, "kind", None))
            km = self.truth.km(answer, c)
            near = math.exp(-km / GEO_KM) if km is not None else 0.0
            spelling = max(0.0, lex(n.name, a.name) - 0.5)
            s = 2 * similar + self.cosine(answer, c) + 0.5 * near + 0.5 * spelling + 0.3 * self.truth.in_country(c, country)
            return (-round(s, 6), digest(qid, c))
        if isinstance(a, Place):   # Burgenland as a wrong area in California is fair but silly
            local = [c for c in candidates if self.truth.in_country(c, country)]
            candidates = local if len(local) >= N_DISTRACTORS else candidates
        out = sorted((c for c in candidates if ok(c)), key=score)
        if isinstance(a, Style):   # no style next to its part or whole (wit and droge witte wijn)
            out = functools.reduce(lambda kept, c: kept if any(self.truth.nested(c, k) for k in [answer, *kept])
                                   else [*kept, c], out, [])
        return out

    def distractors(self, qid: str, answer: str, candidates: list[str], country: str | None) -> list[str]:
        return self.ranked(qid, answer, candidates, country)[:N_DISTRACTORS]
