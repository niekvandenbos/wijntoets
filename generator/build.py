"""Draft: everything a kind decides about one question. Generator.build turns it into a Question."""
from dataclasses import dataclass, field
from typing import Callable

from graph.graph import Graph
from graph.loader import GENERAL_TOPICS
from .output import LABELS, REGIONS

GENERAL = "general"          # questions file for nodes without a facts file (shared files go to general/<topic>)


@dataclass
class Draft:
    """One question before the answer and distractors are picked. An option is a node key, or a tuple (a set, a
    table row, a cause chain, an order) that `label` turns into text."""
    id: str                          # question kind + the node keys or edge IDs it is about (anchors only)
    kind: str
    file: str | None                 # questions file: the facts folder of the anchor (None: general)
    text: str
    answers: list                    # every right option; one is chosen and stays chosen (sticky)
    wrong: list | Callable | None    # wrong-option candidates, a function answer -> candidates, or None: nodes of the
                                     # answer's sort
    explanation: str | Callable      # text, or a function of the chosen answer
    nodes: list[str]                 # node keys and edge IDs the question is about
    exclude: set = field(default_factory=set)   # never a wrong option (also right, or reads the same)
    label: Callable | None = None    # option -> text; None: the node's name, and then none of its other names may
                                     # appear in the question
    pick: Callable | None = None     # (qid, answer, candidates, file) -> wrong options; None: best ranked
    why: Callable | None = None      # wrong option -> why it is wrong; None: what the node does belong to
    avoid: tuple[str, ...] = ()      # texts no option may contain (the term a definition is about)
    together: bool = False           # the wrong options only work as a pair (sets): one invalid old one re-picks both
    exam_term: str = REGIONS
    taxonomy: str = "kennis"
    date_sensitive: bool = False


def term_of(graph: Graph, key: str) -> str:
    """Exam term of a defined term: that of a fact about it in its own file (valse meeldauw: 2b.3), else that of its
    general topic file (wintersnoei: 2a.3), else labels."""
    file = graph.files.get(key)
    return next((e.exam_term for e in graph.edges_of(key) if e.exam_term and graph.files[e.id] == file),
                GENERAL_TOPICS.get(file, (None, None, (LABELS,)))[2][0])
