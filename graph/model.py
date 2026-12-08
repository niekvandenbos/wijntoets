"""Knowledge graph model: nodes and (hyper)edges as dataclasses.

Rules
- A key is permanent (see AGENTS.md). Use `name` to fix spelling or change the display text.
- Keys and edge IDs are ASCII slugs (`gruener-veltliner`, umlauts as ae/oe/ue). Keys whose meaning is
  country-specific (levels, classifications) carry the country prefix (`at-kabinett`).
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


# Grape.profile / Wine.profile: typical value 0-10 per scale (ordinal, not a measurement)
PROFILE_SCALES = ("acidity", "tannin", "body", "sweetness", "alcohol")


class Sweetness(str, Enum):
    DRY = "dry"
    OFF_DRY = "off_dry"
    SWEET = "sweet"
    NOBLE_SWEET = "noble_sweet"      # edelzoet: botrytis, Eiswein, straw wine, ...


@dataclass(frozen=True, slots=True)
class Synonym:
    name: str
    where: tuple[str, ...] = ()      # keys of Places where this name is used (checked by the loader)
    language: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Node:
    key: str
    name: str
    article: str | None = None       # Dutch article used before the name in questions: "de", "het", "een"
    synonyms: tuple[Synonym, ...] = ()
    in_scope: bool = True            # False = context or distractor only, no questions of its own


@dataclass(frozen=True, slots=True, kw_only=True)
class Place(Node):
    kind: PlaceKind
    located_in: str | None = None    # parent key; None only for countries and zones
    preposition: str | None = None   # how questions say "in" this place: "bij" for a lake (bij de Neusiedlersee)
    lat: float | None = None
    lon: float | None = None
    hectares: float | None = None    # one recent figure; None = not stated
    hectoliters: float | None = None  # per year
    style_shares: dict[str, float] | None = None   # Style key -> share of production (0-1), e.g. {white: 0.67}
    bbox: tuple[float, float, float, float] | None = None   # later: (south, west, north, east)


@dataclass(frozen=True, slots=True, kw_only=True)
class Style(Node):
    """White, red, rosé, sparkling, sweet, red sparkling, ... Built from fixed properties, so Grape,
    Wine and Place all point at the same style nodes (replaces the colour hub of the POC)."""
    color: Color | None = None
    sparkling: bool = False
    sweetness: Sweetness | None = None
    fortified: bool = False
    components: tuple[str, ...] = ()   # simpler styles this one is made of: white-dry = white + dry


@dataclass(frozen=True, slots=True, kw_only=True)
class Grape(Node):
    style: str | None = None         # key of a Style (white/red)
    origin: str | None = None        # key of a Place
    profile: dict[str, float] | None = None   # PROFILE_SCALES -> 0-10
    definition: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Wine(Node):
    styles: tuple[str, ...] = ()     # keys of Styles (a wine can be red and sparkling)
    profile: dict[str, float] | None = None
    definition: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Level(Node):
    classification: str              # key of the classification Concept this level belongs to
    rank: int | None = None          # order within the classification; None = not part of the order (Eiswein)
    part_of: str | None = None       # key of a higher Level this one falls under (Kabinett -> Qualitätswein)
    definition: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Concept(Node):
    kind: str                        # classification, method, label_term, rule, designation, group, ...
    definition: str | None = None
    group: str | None = None         # key of a Concept of kind group this one belongs to (fungal diseases)
    closed: bool = False             # a group: its members are all listed, so NOT and "all of" questions are fair
    sequence: str | None = None      # key of the process Concept this is a step of (traditional method)
    rank: int | None = None          # position of the step in its sequence


@dataclass(frozen=True, slots=True, kw_only=True)
class Factor(Node):
    kind: str                        # climate, soil, river, mountains, location, trait, moment, ...
    reason: str | None = None
    similar: tuple[str, ...] = ()    # Factors that read as (nearly) the same thing (heuvellandschap ~ glooiende
                                     # hellingen): never a wrong option next to this one. Symmetric; list it once.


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
    REQUIRED = frozenset()           # roles every edge of this type must fill

    def __post_init__(self):
        if self.ROLES and set(self.roles) - self.ROLES:
            raise ValueError(f"{self.id}: unknown role(s) {sorted(set(self.roles) - self.ROLES)}")
        if missing := self.REQUIRED - {r for r, keys in self.roles.items() if keys}:
            raise ValueError(f"{self.id}: missing required role(s) {sorted(missing)}")


def _edge(name, roles, required, **fields):
    """roles: role name -> node classes allowed in that role (checked by the loader).
    required: roles that must be filled; the generator relies on them.
    fields: extra fields of this edge type with their default (closed=False); a None default is an optional number."""
    ns = {"ROLES": frozenset(roles), "ROLE_TYPES": roles, "REQUIRED": frozenset(required), "__qualname__": name,
          "__annotations__": {f: "float | None" if d is None else type(d).__name__ for f, d in fields.items()}, **fields}
    return dataclass(frozen=True, slots=True, kw_only=True)(type(name, (Edge,), ns))


# One thin class per edge type, with fixed roles, the node types allowed in each role and the required roles.
# Places are anything from country to appellation; "wine" may be a Wine or an appellation Place.
ZoneMember = _edge("ZoneMember", {"zone": (Place,), "area": (Place,)}, {"zone", "area"})   # Left bank <- Pauillac
# the zones that divide one area (Rhône: left and right bank). closed: every member area lies in exactly one zone of
# the set and the ZoneMember edges list them all, so NOT and "all of" questions are fair too.
ZoneSet = _edge("ZoneSet", {"area": (Place,), "zone": (Place,)}, {"area", "zone"}, closed=False)
WineContains = _edge("WineContains", {"wine": (Wine, Place), "grape": (Grape,), "area": (Place,)}, {"wine", "grape"})
# the important grapes of an area ("kenmerkend", "veel verbouwd", "aangeplant"): one type, the book uses these
# words interchangeably. Superlatives (most planted, showpiece) are their own types.
GrapeSet = _edge("GrapeSet", {"area": (Place,), "grape": (Grape,)}, {"area", "grape"})
MostPlanted = _edge("MostPlanted", {"area": (Place,), "grape": (Grape,), "style": (Style,)},
                    {"area", "grape"})                                       # style: "most planted red grape"
Flagship = _edge("Flagship", {"area": (Place,), "grape": (Grape,)}, {"area", "grape"})   # showpiece grape ("paradepaardje")
Crossing = _edge("Crossing", {"parent": (Grape,), "child": (Grape,)}, {"parent", "child"})
GrapeStyle = _edge("GrapeStyle", {"grape": (Grape,), "style": (Style,)}, {"grape", "style"})   # welschriesling -> noble sweet
AreaStyle = _edge("AreaStyle", {"area": (Place,), "style": (Style,)}, {"area", "style"})       # Neusiedlersee -> sweet
Production = _edge("Production", {"wine": (Wine, Place), "area": (Place,), "method": (Concept,), "style": (Style,)},
                   {"method"})
# closed: the LevelOf edges of this level list all its members (the five 1855 premiers): NOT and "all of" questions
LevelOf = _edge("LevelOf", {"wine": (Wine, Place, Producer), "region": (Place,), "level": (Level,)}, {"level"},
                closed=False)
EuCategory = _edge("EuCategory", {"level": (Level,), "eu": (Concept,)}, {"level", "eu"})       # Landwein -> IGP
LabelTerm = _edge("LabelTerm", {"term": (Concept,), "area": (Place,), "style": (Style,)}, {"term", "area"})   # Trocken -> dry
DesignationFor = _edge("DesignationFor", {"designation": (Concept,), "area": (Place,), "grape": (Grape,),
                                           "style": (Style,)}, {"designation", "area"})   # DAC Mittelburgenland <- blaufränkisch
AppliesTo = _edge("AppliesTo", {"rule": (Concept,), "classification": (Concept,), "area": (Place,)}, {"area"})
Terroir = _edge("Terroir", {"area": (Place,), "factor": (Factor,)}, {"area", "factor"})   # soil, location, climate
# cause and effect: a terroir factor, or a concept (method, disease, practice); an aroma can be an effect (new oak -> vanilla)
Causation = _edge("Causation", {"cause": (Factor, Concept), "effect": (Factor, Concept, Aroma), "context": (Place,)},
                  {"cause", "effect"})
# typical aromas of a grape, wine or place, optionally only in an area (sauvignon blanc in Marlborough) or style
HasAroma = _edge("HasAroma", {"subject": (Grape, Wine, Place), "aroma": (Aroma,), "area": (Place,), "style": (Style,)},
                 {"subject", "aroma"})
# what helps against a problem (downy mildew -> copper)
Remedy = _edge("Remedy", {"problem": (Concept, Factor), "remedy": (Concept,)}, {"problem", "remedy"})
# a number with a unit: low alone is one value, low-high a range (white wine ferments at 12-18 °C). quantity is a slug
# (temperature, pressure); one unit per quantity, so the generator compares values of one quantity. quantity month:
# low-high are month numbers 1-12 (harvest September-October), per hemisphere as area
Measure = _edge("Measure", {"subject": (Node,), "area": (Place,), "style": (Style,)}, {"subject"},
                quantity="", low=None, high=None, unit="")
# Claim: a trait of a subject, optionally only within a place (most prestigious area *of Austria*) or for one style.
# Rankings that follow from numbers (largest area) are not claims: the generator computes them from `hectares`.
Claim = _edge("Claim", {"subject": (Grape, Place, Wine), "trait": (Factor,), "within": (Place,), "style": (Style,)},
              {"subject", "trait"})
Pairing = _edge("Pairing", {"wine": (Wine, Place), "grape": (Grape,), "dish": (Dish,)}, {"dish"})
SelfCheck = _edge("SelfCheck", {"grape": (Grape,), "wine": (Wine, Place)}, {"grape", "wine"})
Maturation = _edge("Maturation", {"wine": (Wine, Place), "moment": (Factor,)}, {"wine", "moment"})
Other = _edge("Other", {}, ())                                                             # catch-all, free roles
