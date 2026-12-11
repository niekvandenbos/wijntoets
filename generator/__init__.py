"""Question generator: turns the knowledge graph (graph/) into single-answer questions with 3 options (questions/).

A kind (generator/kinds/) yields Drafts; Generator.build picks the answer and the distractors and makes a Question.
Distractors and chosen members are sticky: they are read back from the committed questions/*.jsonl, and only the ones
that became invalid are re-picked.
"""
import re

from graph.loader import Graph

from .build import GENERAL, Draft
from .dutch import Words, cap
from .output import N_DISTRACTORS, Distractor, Question, digest
from .rank import Ranker
from .truth import Truth
from .kinds import KINDS   # after build: the kinds import Draft from it


class Generator:
    def __init__(self, graph: Graph, previous: dict[str, Question] | None = None, refresh: set[str] | None = None):
        """previous: committed questions by ID (for sticky picks); refresh: files whose picks are re-made."""
        self.g, self.previous, self.refresh = graph, previous or {}, refresh or set()
        self.truth = Truth(graph)
        self.words = Words(graph)
        self.rank = Ranker(graph, self.truth, self.words)
        self.cache: dict = {}        # per-run memo for kinds (pair rows: is this pair linked?)

    def build(self, d: Draft) -> tuple[str, Question] | None:
        """Returns (questions file, question), or None when the question can't be made fairly."""
        other_names = d.label is None   # other names of the answer only leak when options show plain names
        names, pick, why = d.label or self.words.name, d.pick or self.rank.distractors, d.why or self.words.why
        old = self.previous.get(d.id) if (d.file or GENERAL) not in self.refresh else None
        by_text = {cap(names(k)): k for k in d.answers}
        answer = by_text.get(old.answer) if old else None
        answer = answer or min(d.answers, key=lambda k: digest(d.id, k))
        said = {names(answer).lower()} | (self.words.all_names(answer) if isinstance(answer, str) and other_names else set())
        if any(re.search(rf"\b{re.escape(n)}\b", d.text.lower()) for n in said):
            return None                                      # the question gives the answer (or a synonym) away
        if any(a.lower() in names(answer).lower() for a in d.avoid):
            return None                                      # the answer repeats the term it should explain
        pool = d.wrong(answer) if callable(d.wrong) else d.wrong if d.wrong is not None else self.rank.pool(answer)
        candidates = [c for c in pool if c not in d.exclude and not any(a.lower() in names(c).lower() for a in d.avoid)
                      and not self.truth.nested(c, answer)]
        texts = {cap(names(c)): c for c in reversed(candidates)}   # same text twice: keep the first candidate
        texts.pop(cap(names(answer)), None)
        # keep every old distractor that is still valid; only the invalid ones are re-picked
        kept = [texts[x.text] for x in old.distractors if x.text in texts][:N_DISTRACTORS] if old else []
        kept = kept[:1] if len(kept) > 1 and self.truth.nested(*kept) else kept
        if d.together and len(kept) < N_DISTRACTORS:
            kept = []
        new = pick(d.id, answer, [c for c in texts.values() if c not in kept and not any(self.truth.nested(c, k) for k in kept)],
                   d.file) if len(kept) < N_DISTRACTORS else []
        picked = kept + new[:N_DISTRACTORS - len(kept)]
        if len(picked) < N_DISTRACTORS:
            return None
        explanation = d.explanation(answer) if callable(d.explanation) else d.explanation
        return d.file or GENERAL, Question(
            id=d.id, version=Question.version_of(d.text, cap(names(answer))), kind=d.kind, exam_term=d.exam_term,
            taxonomy=d.taxonomy, topic=self.words.topic([n for n in d.nodes if n in self.g.nodes], d.file),
            question=d.text, answer=cap(names(answer)),
            distractors=[Distractor(text=cap(names(c)), explanation=why(c)) for c in picked],
            explanation=explanation, date_sensitive=d.date_sensitive, nodes=list(dict.fromkeys(d.nodes)))

    def all(self) -> dict[str, list[Question]]:
        files: dict[str, list[Question]] = {}
        for kind in KINDS:
            for draft in kind(self):   # built one by one: a draft's functions may close over loop variables
                if draft and (made := self.build(draft)):
                    files.setdefault(made[0], []).append(made[1])
        for qs in files.values():
            qs.sort(key=lambda q: q.id)
            ids = [q.id for q in qs]
            if dupes := {i for i in ids if ids.count(i) > 1}:
                raise ValueError(f"duplicate question id(s): {sorted(dupes)}")
        return files
