"""Wrong-option candidates of the answer's sort, ranked most plausible first."""
import difflib
import math

from generator.build import Option
from generator.dutch import Words
from generator.output import N_DISTRACTORS, digest
from generator.truth import Truth
from graph.graph import Graph
from graph.nodes import Aroma, Concept, Factor, Grape, Level, Node, Place, Producer, Style

SPELLING_VARIANT = 0.92      # text this similar to the answer is a spelling variant, never a fair distractor
GEO_KM = 300                 # closeness bonus for places on the map has dropped to 1/e at this distance


def lex(a: str, b: str) -> float:
    """Spelling similarity 0..1 (Pouilly-Fuissé / Pouilly-Fumé ≈ 0.77)."""
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def pick_any[O: Option](qid: str, answer: O, candidates: list[O], file: str) -> list[O]:
    """Stable arbitrary pick, for options that are all equally fair (the true values in a NOT question). Takes the
    Draft.pick arguments; only qid and candidates matter."""
    return sorted(candidates, key=lambda k: digest(qid, k))[:N_DISTRACTORS]


def _sort_keys(node: Node) -> list[str | None]:
    """The keys a node's own fields point at: a grape's style, a level's classification and the level above it, the
    place something lies in."""
    if isinstance(node, Grape):
        return [node.style]
    if isinstance(node, Level):
        return [node.classification, node.part_of]
    if isinstance(node, (Place, Producer)):
        return [node.located_in]
    return []


def _same_sort(a: Node, c: Node) -> bool:
    """c is another node of a's sort: the same class, and the same kind / classification / style shape."""
    if type(c) is not type(a) or c.key == a.key:
        return False
    if isinstance(a, (Place, Factor, Concept)) and isinstance(c, (Place, Factor, Concept)):
        return c.kind == a.kind
    if isinstance(a, Style) and isinstance(c, Style):
        if a.color is None and (a.sparkling or a.fortified):   # a wine type: other wines, never a bare sweetness
            return c.sparkling or c.fortified or (c.color is not None and c.sweetness is None)
        if a.color is None:   # a sweetness level: compare like with like
            return (c.color, c.sparkling or c.fortified, c.sweetness is None) == (None, False, a.sweetness is None)
        if c.color is None:   # a wine type without colour (mousserende wijn) reads as a wine too, next to rode wijn
            return a.sweetness is None and not a.sparkling and c.sweetness is None and (c.sparkling or c.fortified)
        return c.sparkling == a.sparkling   # wines with a colour: rode wijn, droge witte wijn
    if isinstance(a, Level) and isinstance(c, Level):
        return c.classification == a.classification
    if isinstance(a, Aroma) and isinstance(c, Aroma):   # aromas, not the groups or categories of the wheel
        return c.depth == a.depth
    return True


def _similar(a: Node, n: Node) -> bool:
    """n is close kin of the answer a: a grape of the same colour, a place in the same parent, a style of the same
    colour, a level of the same classification, a concept of the same kind."""
    if isinstance(n, Grape):
        return isinstance(a, Grape) and n.style == a.style
    if isinstance(n, Place):
        return isinstance(a, (Place, Producer)) and n.located_in == a.located_in
    if isinstance(n, Style):
        return isinstance(a, Style) and n.color == a.color
    if isinstance(n, Level):
        return isinstance(a, Level) and n.classification == a.classification
    if isinstance(n, Concept):
        return isinstance(a, (Place, Factor, Concept)) and n.kind == a.kind
    return False


class Ranker:
    """Ranks wrong-option candidates by how plausible they look next to the answer."""

    def __init__(self, graph: Graph, truth: Truth, words: Words) -> None:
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
            feats[node.key].update(k for k in _sort_keys(node) if k)
        df: dict[str, int] = {}
        for fs in feats.values():
            for f in fs:
                df[f] = df.get(f, 0) + 1
        n = len(feats)
        return {k: {f: math.log(n / df[f]) for f in fs} for k, fs in feats.items()}

    def cosine(self, a: str, b: str) -> float:
        """Cosine similarity of two nodes' feature vectors (0 when either has none)."""
        va, vb = self.vec[a], self.vec[b]
        dot = sum(w * vb[f] for f, w in va.items() if f in vb)
        norm = math.sqrt(sum(w * w for w in va.values()) * sum(w * w for w in vb.values()))
        return dot / norm if norm else 0.0

    def pool(self, answer: str) -> list[str]:
        """Candidates of the same sort as the answer (same class, and same kind/classification/style shape)."""
        a = self.g.nodes[answer]
        return [c.key for c in self.g.nodes.values() if _same_sort(a, c)]

    def ranked(self, qid: str, answer: str, candidates: list[str], file: str) -> list[str]:
        """Most plausible first: same colour/parent/kind, then shared neighbours in the graph, closeness on the map,
        similar spelling and the same country. Spelling variants and synonyms of the answer are dropped."""
        a = self.g.nodes[answer]
        if isinstance(a, Place):   # Burgenland as a wrong area in California is fair but silly
            local = [c for c in candidates if self.truth.in_country(c, file)]
            candidates = local if len(local) >= N_DISTRACTORS else candidates
        taken = self.words.all_names(answer)
        fair = [c for c in candidates if not self._variant(taken, c)]
        out = sorted(fair, key=lambda c: self._score(qid, answer, c, file))
        if isinstance(a, Style):
            out = self._without_nested(answer, out)
        if isinstance(a, Factor):
            out = self.without_similar(out)
        if isinstance(a, Grape):
            out = self._spread(out)
        return out

    def _spread(self, ranked: list[str]) -> list[str]:
        """Wrong grapes from different places: two from one area (xarel·lo and parellada) point at the odd one out,
        so a grape sharing a place with a better ranked one moves back."""
        first: list[str] = []
        later: list[str] = []
        seen: set[str] = set()
        for c in ranked:
            places = self.truth.places_of.get(c, set())
            if places & seen:
                later.append(c)
            else:
                first.append(c)
                seen |= places
        return first + later

    def _variant(self, taken: set[str], c: str) -> bool:
        """c shares a name with the answer (taken: its names) or is spelled nearly the same."""
        names = self.words.all_names(c)
        return bool(names & taken) or max(lex(x, y) for x in names for y in taken) >= SPELLING_VARIANT

    def _score(self, qid: str, answer: str, c: str, file: str) -> tuple[float, str]:
        """Sort key, best first: minus the plausibility (rounded, so float noise never reorders), then a stable hash."""
        a, n = self.g.nodes[answer], self.g.nodes[c]
        km = self.g.km(answer, c)
        near = math.exp(-km / GEO_KM) if km is not None else 0.0
        spelling = max(0.0, lex(n.name, a.name) - 0.5)
        s = (2 * _similar(a, n) + self.cosine(answer, c) + 0.5 * near + 0.5 * spelling
             + 0.3 * self.truth.in_country(c, file))
        return (-round(s, 6), digest(qid, c))

    def _without_nested(self, answer: str, ranked: list[str]) -> list[str]:
        """No style next to its part or whole (wit and droge witte wijn): drop each style nested in the answer or in
        a better ranked one that stays."""
        kept: list[str] = []
        for c in ranked:
            if not any(self.truth.nested(c, k) for k in [answer, *kept]):
                kept.append(c)
        return kept

    def without_similar(self, ranked: list[str]) -> list[str]:
        """No two wrong factors that read the same (Factor.similar): ruling out one rules out both."""
        kept: list[str] = []
        for c in ranked:
            if not self.truth.similar([c]) & set(kept):
                kept.append(c)
        return kept

    def distractors(self, qid: str, answer: str, candidates: list[str], file: str) -> list[str]:
        """The best ranked N_DISTRACTORS: the default Draft.pick."""
        return self.ranked(qid, answer, candidates, file)[:N_DISTRACTORS]
