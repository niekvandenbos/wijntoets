"""Question kinds. Each is a function (generator) -> Drafts.

Add a kind: one Template line in templates.py when it is "edge type, asked role, form"; else a function in the module
of its topic, listed in KINDS. Output order doesn't depend on KINDS: every questions file is sorted by ID.
"""
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

from generator.build import Draft
from generator.kinds.causes import from_causes
from generator.kinds.groups import groups, zones
from generator.kinds.levels import ladders, level_of, sequences
from generator.kinds.numbers import aromas, measures, profiles
from generator.kinds.places import compass, contains, contains_all, largest, located_in
from generator.kinds.statements import from_statements
from generator.kinds.templates import from_templates
from generator.kinds.terms import definitions, synonyms

if TYPE_CHECKING:
    from generator import Generator

# Any: every kind has its own option shape (node keys, sets, rows, ...); Generator.build takes each as it comes
type Kind = Callable[[Generator], Iterable[Draft[Any] | None]]

KINDS: tuple[Kind, ...] = (
    from_templates, from_statements, from_causes,
    located_in, contains, contains_all, largest, compass,
    ladders, sequences, groups, zones, level_of, definitions, synonyms,
    measures, aromas, profiles,
)
