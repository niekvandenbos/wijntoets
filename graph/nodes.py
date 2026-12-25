"""Node types of the knowledge graph.

Rules
- A key is permanent (see AGENTS.md). Use `name` to fix spelling or change the display text.
- Keys and edge IDs are ASCII slugs (`gruener-veltliner`, umlauts as ae/oe/ue). Keys whose meaning is
  country-specific (levels, classifications) carry the country prefix (`at-kabinett`).
- Optional fields are None when unknown. None means "not known", never 0.
- The strict hierarchy is `Place.located_in`. Informal groupings (left/right bank, Middle Rhône) are
  Place nodes of kind ZONE plus a `ZoneMember` edge: an area can belong to a zone next to its parent.
- Free text (explanations, definitions) is Dutch and written in our own words.
- A field holding node keys is annotated with `RefTo(...)`; the loader checks the node classes there across files.
"""
from enum import Enum, StrEnum
from typing import Annotated, Self

from pydantic import model_validator

from graph.fields import Key, Keys, Model, Number, Profile, RefTo, Shares, Slug


class PlaceKind(str, Enum):
    """Kind of place, from country down to municipality; zone is an informal grouping outside the tree."""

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
    """Colour of a style."""

    WHITE = "white"
    RED = "red"
    ROSE = "rose"


class Sweetness(str, Enum):
    """Sweetness of a style."""

    DRY = "dry"
    OFF_DRY = "off_dry"
    SWEET = "sweet"
    NOBLE_SWEET = "noble_sweet"      # edelzoet: botrytis, Eiswein, straw wine, ...


class FactorKind(StrEnum):
    """Kind of a terroir factor or trait; the generator asks soils, climates, locations and rivers by kind."""

    CLIMATE = "climate"
    EFFECT = "effect"
    # what a cause leads to, split so a wrong effect is one of the same sort as the answer
    FRUIT = "fruit"                  # how the grapes come out (ripe, much sugar)
    GRAPE_CHOICE = "grape_choice"    # which grape is planted
    HEALTH = "health"                # disease, pests, damage
    SITE = "site"                    # conditions in the vineyard (sun, drainage, water)
    WINE = "wine"                    # character of the wine
    WORK = "work"                    # what the grower does (harvest, nets, irrigation)
    LOCATION = "location"
    METHOD = "method"
    MOMENT = "moment"
    MOUNTAINS = "mountains"
    POSITION = "position"
    REPUTATION = "reputation"
    RIVER = "river"
    SEA = "sea"
    SOIL = "soil"
    SOIL_TRAIT = "soil_trait"
    TRAIT = "trait"
    VINEYARD_TERM = "vineyard_term"
    VITICULTURE = "viticulture"
    WEATHER = "weather"


class ConceptKind(StrEnum):
    """Kind of a concept; a classification holds levels, a group holds concepts."""

    BOTTLE = "bottle"
    CLASSIFICATION = "classification"
    DESIGNATION = "designation"
    DISEASE = "disease"
    EU_CATEGORY = "eu_category"
    GROUP = "group"
    GROWTH_STAGE = "growth_stage"
    LABEL_ITEM = "label_item"
    LABEL_TERM = "label_term"
    MEASURE = "measure"
    METHOD = "method"
    ORGANISATION = "organisation"
    PORT_STYLE = "port_style"
    SHERRY_TYPE = "sherry_type"
    SPARKLING_STEP = "sparkling_step"
    TASTING_TERM = "tasting_term"
    VINEYARD_TERM = "vineyard_term"
    VITICULTURE = "viticulture"
    WINE_FAULT = "wine_fault"
    WINE_TYPE = "wine_type"
    WINEMAKING = "winemaking"


class Synonym(Model):
    """Another name of a node, optionally only used in some places or one language."""

    name: str
    where: Annotated[Keys, RefTo("Place")] = ()        # Places where this name is used
    language: str | None = None


class Node(Model):
    """Base of every node: key, display name and how questions write it."""

    key: Slug
    name: str
    article: str | None = None       # Dutch article used before the name in questions: "de", "het", "een"
    synonyms: tuple[Synonym, ...] = ()
    in_scope: bool = True            # False = context or distractor only, no questions of its own


class Place(Node):
    """A wine area, from country to appellation, or an informal zone."""

    kind: PlaceKind
    located_in: Annotated[Key, RefTo("Place")] | None = None   # parent key; None only for countries and zones
    preposition: str | None = None   # how questions say "in" this place: "bij" for a lake (bij de Neusiedlersee)
    lat: Number | None = None
    lon: Number | None = None
    hectares: Number | None = None    # one recent figure; None = not stated
    hectoliters: Number | None = None  # per year
    # Style key -> share of production (0-1), e.g. {white: 0.67}; the keys are checked by the loader
    style_shares: Shares = None
    bbox: tuple[Number, Number, Number, Number] | None = None   # later: (south, west, north, east)


class Style(Node):
    """White, red, rosé, sparkling, sweet, red sparkling, ... Built from fixed properties, so Grape,
    Wine and Place all point at the same style nodes (replaces the colour hub of the POC)."""
    color: Color | None = None
    sparkling: bool = False
    sweetness: Sweetness | None = None
    fortified: bool = False
    components: Annotated[Keys, RefTo("Style")] = ()   # simpler styles this one is made of: white-dry = white + dry


class Grape(Node):
    """A grape variety."""

    style: Annotated[Key, RefTo("Style")] | None = None    # white/red
    origin: Annotated[Key, RefTo("Place")] | None = None
    profile: Profile = None              # PROFILE_SCALES -> 0-10
    definition: str | None = None


class Wine(Node):
    """A named wine or wine type (port, Tokaji)."""

    styles: Annotated[Keys, RefTo("Style")] = ()       # a wine can be red and sparkling
    profile: Profile = None
    definition: str | None = None


class Level(Node):
    """A level of a classification (Kabinett, premier cru)."""

    classification: Annotated[Key, RefTo("Concept")]   # the classification Concept this level belongs to
    rank: int | None = None          # order within the classification; None = not part of the order (Eiswein)
    # a higher Level this one falls under (Kabinett -> Qualitätswein)
    part_of: Annotated[Key, RefTo("Level")] | None = None
    definition: str | None = None


class Concept(Node):
    """A term, method, rule, classification or group of concepts."""

    kind: ConceptKind
    definition: str | None = None
    # a Concept of kind group this one belongs to (fungal diseases)
    group: Annotated[Key, RefTo("Concept")] | None = None
    closed: bool = False             # a group: its members are all listed, so NOT and "all of" questions are fair
    # replaces the generated "Wat betekent X?" or "Wat hoort bij X?" when that reads oddly ("Wat is een plaag?")
    question: str | None = None
    # Concepts whose definition also reads as right for this one: never a wrong option in its definition question
    similar: Annotated[Keys, RefTo("Concept", "Level")] = ()
    # hand-picked wrong options for the definition question, when other definitions would give the answer away
    distractors: Annotated[Keys, RefTo("Concept", "Level")] = ()
    # the process Concept this is a step of (traditional method)
    sequence: Annotated[Key, RefTo("Concept")] | None = None
    rank: int | None = None          # position of the step in its sequence

    @model_validator(mode="after")
    def _step_has_rank(self) -> Self:
        """A step of a sequence needs its position."""
        if self.sequence and self.rank is None:
            raise ValueError("a step of a sequence needs a rank")
        return self


class Factor(Node):
    """A terroir factor or trait: climate, soil, location, ..."""

    kind: FactorKind
    reason: str | None = None   # why it is a wrong effect, for one no fact states (written wrong options)
    # only means something next to its own place ("wat warmer en droger klimaat"): never an option elsewhere
    relative: bool = False
    # Factors that read as (nearly) the same thing (heuvellandschap ~ glooiende hellingen): never a wrong option next
    # to this one. Symmetric; list it once.
    similar: Annotated[Keys, RefTo("Factor")] = ()
    plural: bool = False   # the name is plural ("netten boven de wijngaarden"): "zijn", not "is"


class Aroma(Node):
    """An aroma of the aroma wheel."""

    depth: int                       # 1 category, 2 group, 3 aroma
    parent: Annotated[Key, RefTo("Aroma")] | None = None


class Dish(Node):
    """A dish wines are paired with."""

    group: str | None = None


class Producer(Node):
    """A château or estate."""

    located_in: Annotated[Key, RefTo("Place")] | None = None

