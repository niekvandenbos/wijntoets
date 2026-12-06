"""Knowledge graph model: nodes and (hyper)edges as dataclasses.

Rules
- A key is permanent (see AGENTS.md). Use `name` to fix spelling or change the display text.
- Optional fields are None when unknown. None means "not known", never 0.
- The strict hierarchy is `Place.located_in`. Informal groupings (left/right bank, Middle Rhône) are
  Place nodes of kind ZONE plus a `ZoneMember` edge: an area can belong to a zone next to its parent.
- Free text (explanations, definitions) is Dutch and written in our own words.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class PlaceKind(str, Enum):
    COUNTRY = "country"
    STATE = "state"                  # US, Australia
    PROVINCE = "province"
    REGION = "region"
    SUBREGION = "subregion"
    VALLEY = "valley"
    ISLAND = "island"
    APPELLATION = "appellation"      # AOP, DOC, DOCG, Prädikat, ...
    MUNICIPALITY = "municipality"
    ZONE = "zone"                    # informal grouping, not part of the tree (bank, north/middle/south)


class Color(str, Enum):
    WHITE = "white"
    RED = "red"
    ROSE = "rose"


class Sweetness(str, Enum):
    DRY = "dry"
    OFF_DRY = "off_dry"
    SWEET = "sweet"


@dataclass(frozen=True, slots=True)
class Synonym:
    name: str
    where: tuple[str, ...] = ()      # keys of Places where this name is used (checked by the loader)
    language: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Node:
    key: str
    name: str
    article: str | None = None       # Dutch article: "de", "het"
    synonyms: tuple[Synonym, ...] = ()
    in_scope: bool = True            # False = context or distractor only, no questions of its own


@dataclass(frozen=True, slots=True, kw_only=True)
class Place(Node):
    kind: PlaceKind
    located_in: str | None = None    # parent key; None only for countries and zones
    lat: float | None = None
    lon: float | None = None
    hectares: float | None = None    # one recent figure; None = not stated
    hectoliters: float | None = None
    bbox: tuple[float, float, float, float] | None = None   # later: (south, west, north, east)


@dataclass(frozen=True, slots=True, kw_only=True)
class Style(Node):
    """White, red, rosé, sparkling, sweet, red sparkling, ... Built from fixed properties, so Grape,
    Wine and Place all point at the same style nodes (replaces the colour hub of the POC)."""
    color: Color | None = None
    sparkling: bool = False
    sweetness: Sweetness | None = None
    fortified: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class Grape(Node):
    style: str | None = None         # key of a Style (white/red)
    origin: str | None = None        # key of a Place
    profile: dict[str, float] | None = None
    definition: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Wine(Node):
    styles: tuple[str, ...] = ()     # keys of Styles (a wine can be red and sparkling)
    profile: dict[str, float] | None = None
    definition: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Level(Node):
    classification: str              # key of the classification Concept this level belongs to
    rank: int
    definition: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Concept(Node):
    kind: str                        # classification, method, label_term, rule, designation, ...
    definition: str | None = None
    group: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Factor(Node):
    kind: str                        # climate, soil, river, mountains, location, characteristic, moment, ...
    reason: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Aroma(Node):
    depth: int                       # 1 category, 2 group, 3 aroma
    parent: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Dish(Node):
    group: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Producer(Node):
    located_in: str | None = None


# ---- edges --------------------------------------------------------------

@dataclass(frozen=True, slots=True, kw_only=True)
class Edge:
    """Hyperedge: role -> node keys. Subclasses fix the allowed roles."""
    id: str
    roles: dict[str, tuple[str, ...]]
    explanation: str                 # Dutch, own words
    exam_term: str | None = None
    date_sensitive: bool = False
    distractors: tuple[str, ...] = ()
    misconceptions: tuple[str, ...] = ()
    in_scope: bool = True

    ROLES = frozenset()              # overridden per subclass; empty = free roles
    ROLE_TYPES = {}                  # role -> allowed node classes

    def __post_init__(self):
        if self.ROLES and set(self.roles) - self.ROLES:
            raise ValueError(f"{self.id}: unknown role(s) {set(self.roles) - self.ROLES}")


def _edge(name, roles):
    """roles: role name -> node classes allowed in that role (checked by the loader)."""
    @dataclass(frozen=True, slots=True, kw_only=True)
    class _E(Edge):
        ROLES = frozenset(roles)
        ROLE_TYPES = roles
    _E.__name__ = _E.__qualname__ = name
    return _E


# One thin class per edge type, with fixed roles and the node types allowed in each role.
# Places are anything from country to appellation; "wine" may be a Wine or an appellation Place.
ZoneMember = _edge("ZoneMember", {"zone": (Place,), "area": (Place,)})                 # Left bank <- Pauillac
WineContains = _edge("WineContains", {"wine": (Wine, Place), "grape": (Grape,), "area": (Place,)})
Characteristic = _edge("Characteristic", {"area": (Place,), "grape": (Grape,)})        # typical grape of an area
GrapeSet = _edge("GrapeSet", {"area": (Place,), "grape": (Grape,)})                    # grapes grown in an area
HasStyle = _edge("HasStyle", {"wine": (Wine, Place), "grape": (Grape,), "area": (Place,),
                              "style": (Style,), "characteristic": (Factor,)})
Causation = _edge("Causation", {"cause": (Factor,), "effect": (Factor,), "context": (Place,)})
LevelOf = _edge("LevelOf", {"wine": (Wine, Place), "region": (Place,), "level": (Level,)})
Production = _edge("Production", {"wine": (Wine, Place), "method": (Concept,), "style": (Style,)})
Terroir = _edge("Terroir", {"area": (Place,), "factor": (Factor,)})                    # soil, location, climate
Pairing = _edge("Pairing", {"wine": (Wine, Place), "grape": (Grape,), "dish": (Dish,)})
Claim = _edge("Claim", {"subject": (Grape, Place, Wine), "characteristic": (Factor,)})
SelfCheck = _edge("SelfCheck", {"grape": (Grape,), "wine": (Wine, Place)})
AppliesTo = _edge("AppliesTo", {"rule": (Concept,), "classification": (Concept,), "area": (Place,)})
Crossing = _edge("Crossing", {"parent": (Grape,), "child": (Grape,)})
Maturation = _edge("Maturation", {"wine": (Wine, Place), "moment": (Factor,)})
Other = _edge("Other", {})                                                             # catch-all, free roles
