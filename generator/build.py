"""Draft: everything a kind decides about one question. Generator.build turns it into a Question."""
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from generator.output import LABELS, REGIONS
from graph.graph import Graph
from graph.loader import GENERAL_TOPICS

GENERAL = "general"          # questions file for nodes without a facts file (shared files go to general/<topic>)

# An option is a node key, or a tuple (a set, a table row, a cause chain, an order, a number row) that the Draft's
# `label` turns into text. Any: each kind picks its own tuple shape, and its functions take just that shape.
type Option = Any
# wrong-option candidates, a function answer -> candidates, or None: nodes of the answer's sort
type Wrong = Iterable[Option] | Callable[[Option], Iterable[Option]] | None
type Label = Callable[[Option], str]                                   # option -> text
type Why = Callable[[Option], str]                                     # wrong option -> why it is wrong
# (question id, answer, candidates, questions file) -> the wrong options, best first
type Pick = Callable[[str, Option, list[Option], str | None], list[Option]]


@dataclass
class Draft:
    """One question before the answer and distractors are picked. An option is a node key, or a tuple (a set, a
    table row, a cause chain, an order) that `label` turns into text."""
    id: str                          # question kind + the node keys or edge IDs it is about (anchors only)
    kind: str
    file: str | None                 # questions file: the facts folder of the anchor (None: general)
    text: str
    answers: list[Option]            # every right option; one is chosen and stays chosen (sticky)
    wrong: Wrong
    explanation: str | Label         # text, or a function of the chosen answer
    nodes: list[str]                 # node keys and edge IDs the question is about
    exclude: set[Option] = field(default_factory=set)   # never a wrong option (also right, or reads the same)
    label: Label | None = None       # None: the node's name, and then none of its other names may appear in the
                                     # question
    pick: Pick | None = None         # None: best ranked
    why: Why | None = None           # None: what the node does belong to
    avoid: tuple[str, ...] = ()      # texts no option may contain (the term a definition is about)
    together: bool = False           # the wrong options only work as a pair (sets): one invalid old one re-picks both
    exam_term: str = REGIONS         # checked against ExamTerm when the Question is made
    taxonomy: str = "kennis"
    date_sensitive: bool = False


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
