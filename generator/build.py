"""Draft: everything a kind decides about one question. Generator.build turns it into a Question."""
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from generator.output import LABELS, REGIONS
from graph.graph import Graph
from graph.loader import GENERAL_TOPICS

# An option is a node key, or a tuple (a set, a table row, a cause chain, an order, a number range) that the Draft's
# `label` turns into text. Each kind picks its own shape O and types its Draft[O] with it.
type Option = str | tuple[object, ...]
# wrong-option candidates, a function answer -> candidates, or None: nodes of the answer's sort
type Wrong[O] = Iterable[O] | Callable[[O], Iterable[O]] | None
type Label[O] = Callable[[O], str]                                     # option -> text
type Why[O] = Callable[[O], str]                                       # wrong option -> why it is wrong
# (question id, answer, candidates, questions file) -> the wrong options, best first
type Pick[O] = Callable[[str, O, list[O], str], list[O]]


@dataclass
class Draft[O: Option]:
    """One question before the answer and distractors are picked. An option is a node key, or a tuple (a set, a
    table row, a cause chain, an order) that `label` turns into text; label, pick and why may only be left out for
    node keys."""
    id: str                          # question kind + the node keys or edge IDs it is about (anchors only)
    kind: str
    file: str                 # questions file: the facts folder of the anchor (Graph.questions_file)
    text: str
    answers: list[O]                 # every right option; one is chosen and stays chosen (sticky)
    wrong: Wrong[O]
    explanation: str | Label[O]      # text, or a function of the chosen answer
    nodes: list[str]                 # node keys and edge IDs the question is about
    exclude: set[O] = field(default_factory=set)   # never a wrong option (also right, or reads the same)
    label: Label[O] | None = None    # None: the node's name, and then none of its other names may appear in the
                                     # question
    pick: Pick[O] | None = None      # None: best ranked
    why: Why[O] | None = None        # None: what the node does belong to
    avoid: tuple[str, ...] = ()      # texts no option may contain (the term a definition is about)
    together: bool = False           # the wrong options only work as a pair (sets): one invalid old one re-picks both
    exam_term: str = REGIONS         # checked against ExamTerm when the Question is made
    taxonomy: str = "kennis"
    date_sensitive: bool = False

    def with_options[P: Option](self, answers: list[P], wrong: Wrong[P], label: Label[P], why: Why[P],
                                pick: Pick[P] | None = None, together: bool = False) -> Draft[P]:
        """The same question with options of another shape (sets, rows, orders) and nothing excluded. The
        explanation must be text: a function of a node answer can't explain a set."""
        if not isinstance(self.explanation, str):
            raise TypeError(f"{self.id}: a form needs the explanation as text")
        return Draft(id=self.id, kind=self.kind, file=self.file, text=self.text, answers=answers, wrong=wrong,
                     explanation=self.explanation, nodes=self.nodes, label=label, pick=pick, why=why, avoid=self.avoid,
                     together=together, exam_term=self.exam_term, taxonomy=self.taxonomy,
                     date_sensitive=self.date_sensitive)


def term_of(graph: Graph, key: str) -> str:
    """Exam term of a defined term: that of a fact about it in its own file (valse meeldauw: 2b.3), else that of its
    general topic file (wintersnoei: 2a.3), else labels."""
    file = graph.files.get(key)
    for edge in graph.edges_of(key):
        if edge.exam_term and graph.files[edge.id] == file:
            return edge.exam_term
    if file is not None and file in GENERAL_TOPICS:
        return GENERAL_TOPICS[file][2][0]
    return LABELS
