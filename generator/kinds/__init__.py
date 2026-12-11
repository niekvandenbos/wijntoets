"""Question kinds. Each is a function (generator) -> Drafts.

Add a kind: one Template line in templates.py when it is "edge type, asked role, form"; else a function in the module
of its topic, listed in KINDS. Output order doesn't depend on KINDS: every questions file is sorted by ID.
"""
from .causes import from_causes
from .groups import groups, zones
from .levels import ladders, level_of, sequences
from .numbers import aromas, measures, profiles
from .places import compass, contains, contains_all, largest, located_in
from .statements import from_statements
from .templates import from_templates
from .terms import definitions, synonyms

KINDS = (
    from_templates, from_statements, from_causes,
    located_in, contains, contains_all, largest, compass,
    ladders, sequences, groups, zones, level_of, definitions, synonyms,
    measures, aromas, profiles,
)
