"""Knowledge graph model: nodes and (hyper)edges as pydantic models.

Rules
- A key is permanent (see AGENTS.md). Use `name` to fix spelling or change the display text.
- Keys and edge IDs are ASCII slugs (`gruener-veltliner`, umlauts as ae/oe/ue). Keys whose meaning is
  country-specific (levels, classifications) carry the country prefix (`at-kabinett`).
- Optional fields are None when unknown. None means "not known", never 0.
- The strict hierarchy is `Place.located_in`. Informal groupings (left/right bank, Middle Rhône) are
  Place nodes of kind ZONE plus a `ZoneMember` edge: an area can belong to a zone next to its parent.
- Free text (explanations, definitions) is Dutch and written in our own words.
- A field holding node keys is typed `Ref(...)` (one key) or `Refs(...)` (a list); the node classes allowed there are
  checked by the loader, which sees every file. On an edge, those fields are its roles.
"""
import re
import sys
from enum import Enum
from functools import cached_property
from typing import Annotated, ClassVar, Literal, Union, get_args

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, model_validator

SLUG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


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


# ---- field types ----------------------------------------------------------

class RefTo:
    """Metadata of a field holding node keys: the node classes (by name) a key there must have."""

    def __init__(self, *types: str):
        self.names = types

    @property
    def types(self) -> tuple[type, ...]:
        return tuple(getattr(sys.modules[__name__], t) for t in self.names)


def _slug(v: str) -> str:
    if not SLUG.fullmatch(v):
        raise ValueError("keys and edge ids are lowercase ASCII slugs (a-z, 0-9, -)")
    return v


def _tuple(v):
    return (v,) if isinstance(v, str) else v


def _profile(v: dict[str, float] | None):
    for scale, value in (v or {}).items():
        if scale not in PROFILE_SCALES or not 0 <= value <= 10:
            raise ValueError(f"profile[{scale!r}]: scales are {PROFILE_SCALES}, values 0-10")
    return v


def _shares(v: dict[str, float] | None):
    for key, share in (v or {}).items():
        if not 0 <= share <= 1:
            raise ValueError(f"style_shares[{key!r}]: {share} is not between 0 and 1")
    if v and sum(v.values()) > 1.01:
        raise ValueError("style_shares add up to more than 1")
    return v


Number = int | float                 # keeps a YAML int an int (13000 ha, not 13000.0)
Slug = Annotated[str, AfterValidator(_slug)]
Profile = Annotated[dict[str, Number] | None, AfterValidator(_profile)]


def Ref(*types: str):
    return Annotated[str, RefTo(*types)]


def Refs(*types: str):
    """A list of keys; one key may be written without a list."""
    return Annotated[tuple[str, ...], BeforeValidator(_tuple), RefTo(*types)]


def ref_to(f) -> RefTo | None:
    """The RefTo of a model field, also when it sits inside an optional (`Ref("Place") | None`)."""
    metadata = [*f.metadata, *(x for a in get_args(f.annotation) for x in getattr(a, "__metadata__", ()))]
    return next((x for x in metadata if isinstance(x, RefTo)), None)


def refs(model: BaseModel, prefix: str = ""):
    """(field, keys, allowed classes) for every field holding node keys, nested models (synonyms) included."""
    for name, f in type(model).model_fields.items():
        value = getattr(model, name)
        ref = ref_to(f)
        if ref and value:
            yield prefix + name, (value,) if isinstance(value, str) else value, ref.types
        elif isinstance(value, tuple):
            for item in value:
                if isinstance(item, BaseModel):
                    yield from refs(item, f"{prefix}{name}[{getattr(item, 'name', '')!r}].")


class Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# ---- nodes ----------------------------------------------------------------

class Synonym(Model):
    name: str
    where: Refs("Place") = ()        # Places where this name is used
    language: str | None = None


class Node(Model):
    key: Slug
    name: str
    article: str | None = None       # Dutch article used before the name in questions: "de", "het", "een"
    synonyms: tuple[Synonym, ...] = ()
    in_scope: bool = True            # False = context or distractor only, no questions of its own


class Place(Node):
    kind: PlaceKind
    located_in: Ref("Place") | None = None   # parent key; None only for countries and zones
    preposition: str | None = None   # how questions say "in" this place: "bij" for a lake (bij de Neusiedlersee)
    lat: Number | None = None
    lon: Number | None = None
    hectares: Number | None = None    # one recent figure; None = not stated
    hectoliters: Number | None = None  # per year
    # Style key -> share of production (0-1), e.g. {white: 0.67}; the keys are checked by the loader
    style_shares: Annotated[dict[str, Number] | None, AfterValidator(_shares)] = None
    bbox: tuple[Number, Number, Number, Number] | None = None   # later: (south, west, north, east)


class Style(Node):
    """White, red, rosé, sparkling, sweet, red sparkling, ... Built from fixed properties, so Grape,
    Wine and Place all point at the same style nodes (replaces the colour hub of the POC)."""
    color: Color | None = None
    sparkling: bool = False
    sweetness: Sweetness | None = None
    fortified: bool = False
    components: Refs("Style") = ()   # simpler styles this one is made of: white-dry = white + dry


class Grape(Node):
    style: Ref("Style") | None = None    # white/red
    origin: Ref("Place") | None = None
    profile: Profile = None              # PROFILE_SCALES -> 0-10
    definition: str | None = None


class Wine(Node):
    styles: Refs("Style") = ()       # a wine can be red and sparkling
    profile: Profile = None
    definition: str | None = None


class Level(Node):
    classification: Ref("Concept")   # the classification Concept this level belongs to
    rank: int | None = None          # order within the classification; None = not part of the order (Eiswein)
    part_of: Ref("Level") | None = None   # a higher Level this one falls under (Kabinett -> Qualitätswein)
    definition: str | None = None


class Concept(Node):
    kind: str                        # classification, method, label_term, rule, designation, group, ...
    definition: str | None = None
    group: Ref("Concept") | None = None      # a Concept of kind group this one belongs to (fungal diseases)
    closed: bool = False             # a group: its members are all listed, so NOT and "all of" questions are fair
    sequence: Ref("Concept") | None = None   # the process Concept this is a step of (traditional method)
    rank: int | None = None          # position of the step in its sequence

    @model_validator(mode="after")
    def _step_has_rank(self):
        if self.sequence and self.rank is None:
            raise ValueError("a step of a sequence needs a rank")
        return self


class Factor(Node):
    kind: str                        # climate, soil, river, mountains, location, trait, moment, ...
    reason: str | None = None
    similar: Refs("Factor") = ()     # Factors that read as (nearly) the same thing (heuvellandschap ~ glooiende
                                     # hellingen): never a wrong option next to this one. Symmetric; list it once.


class Aroma(Node):
    depth: int                       # 1 category, 2 group, 3 aroma
    parent: Ref("Aroma") | None = None


class Dish(Node):
    group: str | None = None


class Producer(Node):
    located_in: Ref("Place") | None = None


# ---- edges --------------------------------------------------------------

class Edge(Model):
    """Hyperedge: each role is a field of node keys. Subclasses declare their roles (in the order the facts usually
    write them: it is the order of a question's `nodes`); a role without a default is required.
    The YAML groups the roles under `roles:`; `roles` gives them back as one mapping of the filled roles."""
    type: str
    id: Slug
    explanation: str                 # Dutch, own words
    exam_term: str | None = None
    date_sensitive: bool = False
    distractors: tuple[str, ...] = ()
    misconceptions: tuple[str, ...] = ()
    in_scope: bool = True

    ROLE_TYPES: ClassVar[dict[str, tuple[type, ...]]] = {}   # role -> allowed node classes
    ROLES: ClassVar[frozenset[str]] = frozenset()
    REQUIRED: ClassVar[frozenset[str]] = frozenset()         # roles every edge of this type must fill

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs):
        super().__pydantic_init_subclass__(**kwargs)
        cls.ROLE_TYPES = {name: ref.types for name, f in cls.model_fields.items() if (ref := ref_to(f))}
        cls.ROLES = frozenset(cls.ROLE_TYPES)
        cls.REQUIRED = frozenset(r for r in cls.ROLES if cls.model_fields[r].is_required())

    @model_validator(mode="before")
    @classmethod
    def _lift_roles(cls, v):
        if not isinstance(v, dict) or "roles" not in v:
            return v
        roles = v["roles"] or {}
        if unknown := set(roles) - cls.ROLES:
            raise ValueError(f"unknown role(s) {sorted(unknown)}")
        if clash := set(roles) & set(v):
            raise ValueError(f"role(s) {sorted(clash)} also given as a field")
        return {**{k: x for k, x in v.items() if k != "roles"}, **roles}

    @model_validator(mode="after")
    def _required_filled(self):
        if missing := {r for r in self.REQUIRED if not getattr(self, r)}:
            raise ValueError(f"missing required role(s) {sorted(missing)}")
        return self

    @cached_property   # frozen model: computed once (the generator reads these millions of times)
    def roles(self) -> dict[str, tuple[str, ...]]:
        return {r: getattr(self, r) for r in self.ROLE_TYPES if getattr(self, r)}

    @cached_property
    def node_keys(self) -> list[str]:
        """Every node key in the roles, role by role."""
        return [k for ks in self.roles.values() for k in ks]


# One class per edge type: its roles, the node types allowed in each role and which roles are required.
# Places are anything from country to appellation; "wine" may be a Wine or an appellation Place.

class ZoneMember(Edge):              # Left bank <- Pauillac
    type: Literal["ZoneMember"] = "ZoneMember"
    zone: Refs("Place")
    area: Refs("Place")


class ZoneSet(Edge):
    """The zones that divide one area (Rhône: left and right bank). closed: every member area lies in exactly one zone
    of the set and the ZoneMember edges list them all, so NOT and "all of" questions are fair too."""
    type: Literal["ZoneSet"] = "ZoneSet"
    area: Refs("Place")
    zone: Refs("Place")
    closed: bool = False


class WineContains(Edge):
    type: Literal["WineContains"] = "WineContains"
    wine: Refs("Wine", "Place")
    grape: Refs("Grape")
    area: Refs("Place") = ()


class GrapeSet(Edge):
    """The important grapes of an area ("kenmerkend", "veel verbouwd", "aangeplant"): one type, the book uses these
    words interchangeably. Superlatives (most planted, showpiece) are their own types."""
    type: Literal["GrapeSet"] = "GrapeSet"
    area: Refs("Place")
    grape: Refs("Grape")


class MostPlanted(Edge):
    type: Literal["MostPlanted"] = "MostPlanted"
    area: Refs("Place")
    grape: Refs("Grape")
    style: Refs("Style") = ()        # "most planted red grape"


class Flagship(Edge):                # showpiece grape ("paradepaardje")
    type: Literal["Flagship"] = "Flagship"
    area: Refs("Place")
    grape: Refs("Grape")


class Crossing(Edge):
    type: Literal["Crossing"] = "Crossing"
    child: Refs("Grape")
    parent: Refs("Grape")


class GrapeStyle(Edge):              # welschriesling -> noble sweet
    type: Literal["GrapeStyle"] = "GrapeStyle"
    grape: Refs("Grape")
    style: Refs("Style")


class AreaStyle(Edge):               # Neusiedlersee -> sweet
    type: Literal["AreaStyle"] = "AreaStyle"
    area: Refs("Place")
    style: Refs("Style")


class Production(Edge):
    type: Literal["Production"] = "Production"
    wine: Refs("Wine", "Place") = ()
    area: Refs("Place") = ()
    style: Refs("Style") = ()
    method: Refs("Concept")


class LevelOf(Edge):
    """closed: the LevelOf edges of this level list all its members (the five 1855 premiers): NOT and "all of"
    questions."""
    type: Literal["LevelOf"] = "LevelOf"
    wine: Refs("Wine", "Place", "Producer") = ()
    level: Refs("Level")
    region: Refs("Place") = ()
    closed: bool = False


class EuCategory(Edge):              # Landwein -> IGP
    type: Literal["EuCategory"] = "EuCategory"
    level: Refs("Level")
    eu: Refs("Concept")


class LabelTerm(Edge):               # Trocken -> dry
    type: Literal["LabelTerm"] = "LabelTerm"
    term: Refs("Concept")
    area: Refs("Place")
    style: Refs("Style") = ()


class DesignationFor(Edge):          # DAC Mittelburgenland <- blaufränkisch
    type: Literal["DesignationFor"] = "DesignationFor"
    designation: Refs("Concept")
    area: Refs("Place")
    grape: Refs("Grape") = ()
    style: Refs("Style") = ()


class AppliesTo(Edge):
    type: Literal["AppliesTo"] = "AppliesTo"
    classification: Refs("Concept") = ()
    rule: Refs("Concept") = ()
    area: Refs("Place")


class Terroir(Edge):                 # soil, location, climate
    type: Literal["Terroir"] = "Terroir"
    area: Refs("Place")
    factor: Refs("Factor")


class Causation(Edge):
    """Cause and effect: a terroir factor, or a concept (method, disease, practice); an aroma can be an effect
    (new oak -> vanilla)."""
    type: Literal["Causation"] = "Causation"
    cause: Refs("Factor", "Concept")
    effect: Refs("Factor", "Concept", "Aroma")
    context: Refs("Place") = ()


class HasAroma(Edge):
    """Typical aromas of a grape, wine or place, optionally only in an area (sauvignon blanc in Marlborough) or style."""
    type: Literal["HasAroma"] = "HasAroma"
    subject: Refs("Grape", "Wine", "Place")
    area: Refs("Place") = ()
    aroma: Refs("Aroma")
    style: Refs("Style") = ()


class Remedy(Edge):                  # what helps against a problem (downy mildew -> copper)
    type: Literal["Remedy"] = "Remedy"
    problem: Refs("Concept", "Factor")
    remedy: Refs("Concept")


class Measure(Edge):
    """A number with a unit: low alone is one value, low-high a range (white wine ferments at 12-18 °C). quantity is a
    slug (temperature, pressure); one unit per quantity (checked by the loader), so the generator compares values of
    one quantity. quantity month: low-high are month numbers 1-12 (harvest September-October), per hemisphere as area."""
    type: Literal["Measure"] = "Measure"
    subject: Refs("Node")
    area: Refs("Place") = ()
    style: Refs("Style") = ()
    quantity: str = ""
    low: Number | None = None
    high: Number | None = None
    unit: str = ""

    @model_validator(mode="after")
    def _numbers(self):   # the generator compares and formats these numbers
        if not (SLUG.fullmatch(self.quantity) and self.unit and self.low is not None
                and (self.high is None or self.high > self.low)):
            raise ValueError("a Measure needs a quantity slug, a unit, a number low and optionally a larger number high")
        if self.quantity == "month" and not all(1 <= x <= 12 for x in (self.low, self.high or self.low)):
            raise ValueError("months are numbered 1-12")
        return self


class Claim(Edge):
    """A trait of a subject, optionally only within a place (most prestigious area *of Austria*) or for one style.
    Rankings that follow from numbers (largest area) are not claims: the generator computes them from `hectares`."""
    type: Literal["Claim"] = "Claim"
    subject: Refs("Grape", "Place", "Wine")
    trait: Refs("Factor")
    within: Refs("Place") = ()
    style: Refs("Style") = ()


class Pairing(Edge):
    type: Literal["Pairing"] = "Pairing"
    wine: Refs("Wine", "Place") = ()
    grape: Refs("Grape") = ()
    dish: Refs("Dish")


class SelfCheck(Edge):
    type: Literal["SelfCheck"] = "SelfCheck"
    grape: Refs("Grape")
    wine: Refs("Wine", "Place")


class Maturation(Edge):
    type: Literal["Maturation"] = "Maturation"
    wine: Refs("Wine", "Place")
    moment: Refs("Factor")


AnyEdge = Annotated[Union[tuple(Edge.__subclasses__())], Field(discriminator="type")]
