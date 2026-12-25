"""Question generator: turns the knowledge graph (graph/) into single-answer questions with 3 options (questions/).

A kind (generator/kinds/) yields Drafts; Generator.build picks the answer and the distractors and makes a Question.
Distractors and chosen members are sticky: they are read back from the committed questions/*.jsonl, and only the ones
that became invalid are re-picked.
"""
import re
from collections.abc import Iterable
from typing import cast

from generator.build import Draft, Label, Option, Pick, Why
from generator.dutch import Words, cap
from generator.kinds import KINDS
from generator.output import N_DISTRACTORS, Distractor, Question, digest
from generator.rank import Ranker
from generator.truth import Truth
from graph.graph import Graph


class Generator:
    """One generator run over a graph: the shared helpers (truth, words, rank) and the sticky picks of the last run.
    Kinds receive it as `ctx`."""

    def __init__(self, graph: Graph, previous: dict[str, Question] | None = None,
                 refresh: set[str] | None = None) -> None:
        """previous: committed questions by ID (for sticky picks); refresh: files whose picks are re-made."""
        self.g, self.previous, self.refresh = graph, previous or {}, refresh or set()
        self.truth = Truth(graph)
        self.words = Words(graph)
        self.rank = Ranker(graph, self.truth, self.words)

    def build[O: Option](self, d: Draft[O]) -> tuple[str, Question] | None:
        """Returns (questions file, question), or None when the question can't be made fairly."""
        if not d.id.startswith(f"{d.kind}:"):   # IDs are permanent: a kind typo must not reach them
            raise ValueError(f"question {d.id!r} does not start with its kind {d.kind!r}")
        label = self._label(d)
        old = self._previous(d)
        answer = self._answer(d, label, old)
        if self._gives_away(d, label, answer):
            return None
        candidates = self._candidates(d, label, answer)
        picked = self._distractors(d, answer, candidates, old)
        if len(picked) < N_DISTRACTORS:
            return None
        return d.file, self._question(d, label, answer, picked)

    # A Draft leaves label, wrong, pick and why out only when its options are node keys (O is str), so the defaults
    # below are the node versions.

    def _label[O: Option](self, d: Draft[O]) -> Label[O]:
        """The Draft's label, else the node's name."""
        return d.label or cast(Label[O], self.words.name)

    def _why[O: Option](self, d: Draft[O]) -> Why[O]:
        """The Draft's why, else what the node does belong to."""
        return d.why or cast(Why[O], self.words.why)

    def _pick[O: Option](self, d: Draft[O]) -> Pick[O]:
        """The Draft's pick, else the best ranked."""
        return d.pick or cast(Pick[O], self.rank.distractors)

    def _previous[O: Option](self, d: Draft[O]) -> Question | None:
        """The committed question with this ID, unless its file is refreshed (then every pick is made anew)."""
        if d.file in self.refresh or d.id not in self.previous:
            return None
        return self.previous[d.id]

    def _answer[O: Option](self, d: Draft[O], label: Label[O], old: Question | None) -> O:
        """The chosen right option: the one shown last run if it is still right, else a stable pick by hash."""
        by_text = {cap(label(k)): k for k in d.answers}
        if old and old.answer in by_text:
            return by_text[old.answer]
        return min(d.answers, key=lambda k: digest(d.id, k))

    def _gives_away[O: Option](self, d: Draft[O], label: Label[O], answer: O) -> bool:
        """The question text names the answer (or a synonym of it), or the answer repeats the term it should
        explain."""
        said = {label(answer).lower()}
        if isinstance(answer, str) and d.label is None:
            # other names of the answer only leak when options show plain names
            said |= self.words.all_names(answer)
        text = d.text.lower()
        if any(re.search(rf"\b{re.escape(n)}\b", text) for n in said):
            return True
        return any(a.lower() in label(answer).lower() for a in d.avoid)

    def _pool[O: Option](self, d: Draft[O], answer: O) -> Iterable[O]:
        """The Draft's wrong-option candidates; without any, the nodes of the answer's sort."""
        if callable(d.wrong):
            return d.wrong(answer)
        if d.wrong is not None:
            return d.wrong
        return cast(list[O], self.rank.pool(cast(str, answer)))

    def _candidates[O: Option](self, d: Draft[O], label: Label[O], answer: O) -> dict[str, O]:
        """Fair wrong options by their text: not excluded, not containing an avoided term, no style nested in the
        answer, and none reading the same as the answer. Same text twice: the first candidate."""
        candidates: list[O] = []
        for c in self._pool(d, answer):
            if c in d.exclude:
                continue
            if any(a.lower() in label(c).lower() for a in d.avoid):
                continue
            if not self.truth.nested(c, answer):
                candidates.append(c)
        texts = {cap(label(c)): c for c in reversed(candidates)}
        texts.pop(cap(label(answer)), None)
        return texts

    def _kept[O: Option](self, d: Draft[O], candidates: dict[str, O], old: Question | None) -> list[O]:
        """Last run's distractors that are still fair candidates (sticky); only the invalid ones are re-picked."""
        if old is None:
            return []
        kept = [candidates[x.text] for x in old.distractors if x.text in candidates][:N_DISTRACTORS]
        if len(kept) > 1 and self._clash(kept[1], kept[0]):
            kept = kept[:1]
        if d.together and len(kept) < N_DISTRACTORS:
            return []   # wrong options that only work as a pair: one invalid one re-picks both
        return kept

    def _clash[O: Option](self, a: O, b: O) -> bool:
        """Two wrong options that can't stand next to each other: one is part of the other, or they read the same."""
        return self.truth.nested(a, b) or (isinstance(a, str) and b in self.truth.similar([a]))

    def _distractors[O: Option](self, d: Draft[O], answer: O, candidates: dict[str, O],
                                old: Question | None) -> list[O]:
        """The wrong options: the kept ones, topped up by the Draft's pick (else the best ranked) from the rest.
        Fewer than N_DISTRACTORS when there aren't enough fair ones."""
        kept = self._kept(d, candidates, old)
        if len(kept) >= N_DISTRACTORS:
            return kept
        rest = [c for c in candidates.values()
                if c not in kept and not any(self._clash(c, k) for k in kept)]
        new = self._pick(d)(d.id, answer, rest, d.file)
        return kept + new[:N_DISTRACTORS - len(kept)]

    def _question[O: Option](self, d: Draft[O], label: Label[O], answer: O, picked: list[O]) -> Question:
        """The Question for the chosen answer and distractors."""
        why = self._why(d)
        explanation = d.explanation(answer) if callable(d.explanation) else d.explanation
        answer_text = cap(label(answer))
        topic = self.words.topic([n for n in d.nodes if n in self.g.nodes], d.file)
        # validated rather than constructed: a Draft's exam_term and taxonomy are plain str, checked here
        return Question.model_validate({
            "id": d.id, "version": Question.version_of(d.text, answer_text), "kind": d.kind,
            "exam_term": d.exam_term, "taxonomy": d.taxonomy, "topic": topic, "question": d.text,
            "answer": answer_text,
            "distractors": tuple(Distractor(text=cap(label(c)), explanation=why(c)) for c in picked),
            "explanation": explanation, "date_sensitive": d.date_sensitive, "nodes": list(dict.fromkeys(d.nodes)),
        })

    def all(self) -> dict[str, list[Question]]:
        """Every question, by questions file, sorted by ID. Raises on a duplicate ID (a kind bug)."""
        files: dict[str, list[Question]] = {}
        for kind in KINDS:
            for draft in kind(self):   # built one by one: a draft's functions may close over loop variables
                if not draft:
                    continue
                made = self.build(draft)
                if made:
                    files.setdefault(made[0], []).append(made[1])
        for qs in files.values():
            qs.sort(key=lambda q: q.id)
            ids = [q.id for q in qs]
            dupes = {i for i in ids if ids.count(i) > 1}
            if dupes:
                raise ValueError(f"duplicate question id(s): {sorted(dupes)}")
        return files
