"""Edge types of the knowledge graph: hyperedges whose roles are fields of node keys."""
from functools import cached_property
from typing import Annotated, Any, ClassVar, Literal, Self, get_args

from pydantic import Field, StringConstraints, model_validator

from graph.fields import Keys, Model, Number, RefTo, Slug, ref_to


class Edge(Model):
    """Hyperedge: each role is a field of node keys.

    Subclasses declare their roles (in the order the facts usually write them: it is the order of a question's
    `nodes`) and a `type` Literal with their class name; a role without a default is required. The YAML groups the
    roles under `roles:`; `roles` gives them back as one mapping of the filled roles.
    """

    id: Slug
    explanation: str                 # Dutch, own words
    exam_term: str | None = None
    date_sensitive: bool = False
    distractors: tuple[str, ...] = ()
    misconceptions: tuple[str, ...] = ()   # node keys of hand-picked wrong values (causes); not a role
    in_scope: bool = True

    ROLE_TYPES: ClassVar[dict[str, tuple[type, ...]]] = {}   # role -> allowed node classes
    ROLES: ClassVar[frozenset[str]] = frozenset()
    REQUIRED: ClassVar[frozenset[str]] = frozenset()         # roles every edge of this type must fill

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        """Collect the roles: the fields annotated with RefTo."""
        super().__pydantic_init_subclass__(**kwargs)
        cls.ROLE_TYPES = {}
        for name, field in cls.model_fields.items():
            ref = ref_to(field)
            if ref:
                cls.ROLE_TYPES[name] = ref.types
        cls.ROLES = frozenset(cls.ROLE_TYPES)
        cls.REQUIRED = frozenset(role for role in cls.ROLES if cls.model_fields[role].is_required())

    @model_validator(mode="before")
    @classmethod
    def _lift_roles(cls, data: Any) -> Any:
        """Move the YAML `roles:` mapping up into the fields."""
        if not isinstance(data, dict) or "roles" not in data:
            return data
        roles = data["roles"] or {}
        unknown = set(roles) - cls.ROLES
        if unknown:
            raise ValueError(f"unknown role(s) {sorted(unknown)}")
        clash = set(roles) & set(data)
        if clash:
            raise ValueError(f"role(s) {sorted(clash)} also given as a field")
        fields = {name: value for name, value in data.items() if name != "roles"}
        return fields | roles

    @model_validator(mode="after")
    def _required_filled(self) -> Self:
        """A required role may not be an empty list."""
        missing = {role for role in self.REQUIRED if not getattr(self, role)}
        if missing:
            raise ValueError(f"missing required role(s) {sorted(missing)}")
        return self

    @cached_property   # frozen model: computed once (the generator reads these millions of times)
    def roles(self) -> dict[str, tuple[str, ...]]:
        """The filled roles in declaration order: role -> node keys."""
        return {role: getattr(self, role) for role in self.ROLE_TYPES if getattr(self, role)}

    @cached_property
    def node_keys(self) -> list[str]:
        """Every node key in the roles, role by role."""
        return [key for keys in self.roles.values() for key in keys]


# One class per edge type: its roles, the node types allowed in each role and which roles are required.
# Places are anything from country to appellation; "wine" may be a Wine or an appellation Place.

class ZoneMember(Edge):
    """Left bank <- Pauillac."""

    type: Literal["ZoneMember"] = "ZoneMember"
    zone: Annotated[Keys, RefTo("Place")]
    area: Annotated[Keys, RefTo("Place")]


class ZoneSet(Edge):
    """The zones that divide one area (Rhône: left and right bank). closed: every member area lies in exactly one zone
    of the set and the ZoneMember edges list them all, so NOT and "all of" questions are fair too."""
    type: Literal["ZoneSet"] = "ZoneSet"
    area: Annotated[Keys, RefTo("Place")]
    zone: Annotated[Keys, RefTo("Place")]
    closed: bool = False


class WineContains(Edge):
    """The grapes a wine is made of, optionally per area."""

    type: Literal["WineContains"] = "WineContains"
    wine: Annotated[Keys, RefTo("Wine", "Place")]
    grape: Annotated[Keys, RefTo("Grape")]
    area: Annotated[Keys, RefTo("Place")] = ()


class GrapeSet(Edge):
    """The important grapes of an area ("kenmerkend", "veel verbouwd", "aangeplant"): one type, the book uses these
    words interchangeably. Superlatives (most planted, showpiece) are their own types."""
    type: Literal["GrapeSet"] = "GrapeSet"
    area: Annotated[Keys, RefTo("Place")]
    grape: Annotated[Keys, RefTo("Grape")]


class MostPlanted(Edge):
    """The most planted grape of an area, optionally of one style."""

    type: Literal["MostPlanted"] = "MostPlanted"
    area: Annotated[Keys, RefTo("Place")]
    grape: Annotated[Keys, RefTo("Grape")]
    style: Annotated[Keys, RefTo("Style")] = ()        # "most planted red grape"


class Flagship(Edge):
    """Showpiece grape ("paradepaardje")."""

    type: Literal["Flagship"] = "Flagship"
    area: Annotated[Keys, RefTo("Place")]
    grape: Annotated[Keys, RefTo("Grape")]


class Crossing(Edge):
    """A grape crossed from parent grapes."""

    type: Literal["Crossing"] = "Crossing"
    child: Annotated[Keys, RefTo("Grape")]
    parent: Annotated[Keys, RefTo("Grape")]


class GrapeStyle(Edge):
    """Welschriesling -> noble sweet."""

    type: Literal["GrapeStyle"] = "GrapeStyle"
    grape: Annotated[Keys, RefTo("Grape")]
    style: Annotated[Keys, RefTo("Style")]


class AreaStyle(Edge):
    """Neusiedlersee -> sweet."""

    type: Literal["AreaStyle"] = "AreaStyle"
    area: Annotated[Keys, RefTo("Place")]
    style: Annotated[Keys, RefTo("Style")]


class Production(Edge):
    """How a wine, area or style is made (method)."""

    type: Literal["Production"] = "Production"
    wine: Annotated[Keys, RefTo("Wine", "Place")] = ()
    area: Annotated[Keys, RefTo("Place")] = ()
    style: Annotated[Keys, RefTo("Style")] = ()
    method: Annotated[Keys, RefTo("Concept")]


class LevelOf(Edge):
    """closed: the LevelOf edges of this level list all its members (the five 1855 premiers): NOT and "all of"
    questions."""
    type: Literal["LevelOf"] = "LevelOf"
    wine: Annotated[Keys, RefTo("Wine", "Place", "Producer")] = ()
    level: Annotated[Keys, RefTo("Level")]
    region: Annotated[Keys, RefTo("Place")] = ()
    closed: bool = False


class EuCategory(Edge):
    """Landwein -> IGP."""

    type: Literal["EuCategory"] = "EuCategory"
    level: Annotated[Keys, RefTo("Level")]
    eu: Annotated[Keys, RefTo("Concept")]


class LabelTerm(Edge):
    """Trocken -> dry."""

    type: Literal["LabelTerm"] = "LabelTerm"
    term: Annotated[Keys, RefTo("Concept")]
    area: Annotated[Keys, RefTo("Place")]
    style: Annotated[Keys, RefTo("Style")] = ()


class DesignationFor(Edge):
    """DAC Mittelburgenland <- blaufränkisch."""

    type: Literal["DesignationFor"] = "DesignationFor"
    designation: Annotated[Keys, RefTo("Concept")]
    area: Annotated[Keys, RefTo("Place")]
    grape: Annotated[Keys, RefTo("Grape")] = ()
    style: Annotated[Keys, RefTo("Style")] = ()


class AppliesTo(Edge):
    """A classification or rule that applies in an area."""

    type: Literal["AppliesTo"] = "AppliesTo"
    classification: Annotated[Keys, RefTo("Concept")] = ()
    rule: Annotated[Keys, RefTo("Concept")] = ()
    area: Annotated[Keys, RefTo("Place")]


class Terroir(Edge):
    """Soil, location, climate."""

    type: Literal["Terroir"] = "Terroir"
    area: Annotated[Keys, RefTo("Place")]
    factor: Annotated[Keys, RefTo("Factor")]


class Causation(Edge):
    """Cause and effect: a terroir factor, or a concept (method, disease, practice); an aroma can be an effect
    (new oak -> vanilla)."""
    type: Literal["Causation"] = "Causation"
    cause: Annotated[Keys, RefTo("Factor", "Concept")]
    effect: Annotated[Keys, RefTo("Factor", "Concept", "Aroma")]
    context: Annotated[Keys, RefTo("Place")] = ()


class HasAroma(Edge):
    """Typical aromas of a grape, wine or place, optionally only in an area (sauvignon blanc in Marlborough) or a
    style."""
    type: Literal["HasAroma"] = "HasAroma"
    subject: Annotated[Keys, RefTo("Grape", "Wine", "Place")]
    area: Annotated[Keys, RefTo("Place")] = ()
    aroma: Annotated[Keys, RefTo("Aroma")]
    style: Annotated[Keys, RefTo("Style")] = ()


class Remedy(Edge):
    """What helps against a problem (downy mildew -> copper)."""

    type: Literal["Remedy"] = "Remedy"
    problem: Annotated[Keys, RefTo("Concept", "Factor")]
    remedy: Annotated[Keys, RefTo("Concept")]


type Quantity = Literal["temperature", "pressure", "month"]   # what a Measure measures; Dutch nouns in kinds.numbers


class Measure(Edge):
    """A number with a unit: low alone is one value, low-high a range (white wine ferments at 12-18 °C).

    One unit per quantity (checked by the loader), so the generator compares values of one quantity. quantity month:
    low-high are month numbers 1-12 (harvest September-October), per hemisphere as area.
    """
    type: Literal["Measure"] = "Measure"
    subject: Annotated[Keys, RefTo("Node")]
    area: Annotated[Keys, RefTo("Place")] = ()
    style: Annotated[Keys, RefTo("Style")] = ()
    quantity: Quantity
    low: Number
    high: Number | None = None
    unit: Annotated[str, StringConstraints(min_length=1)]

    @model_validator(mode="after")
    def _numbers(self) -> Self:
        """The generator compares and formats these numbers, so a range must be in order and months real."""
        if self.high is not None and self.high <= self.low:
            raise ValueError("a Measure needs a number low and optionally a larger number high")
        months = [self.low] if self.high is None else [self.low, self.high]
        if self.quantity == "month" and not all(1 <= month <= 12 for month in months):
            raise ValueError("months are numbered 1-12")
        return self


class Claim(Edge):
    """A trait of a subject, optionally only within a place (most prestigious area *of Austria*) or for one style.
    Rankings that follow from numbers (largest area) are not claims: the generator computes them from `hectares`."""
    type: Literal["Claim"] = "Claim"
    subject: Annotated[Keys, RefTo("Grape", "Place", "Wine")]
    trait: Annotated[Keys, RefTo("Factor")]
    within: Annotated[Keys, RefTo("Place")] = ()
    style: Annotated[Keys, RefTo("Style")] = ()


class Pairing(Edge):
    """A wine or grape that goes with a dish."""

    type: Literal["Pairing"] = "Pairing"
    wine: Annotated[Keys, RefTo("Wine", "Place")] = ()
    grape: Annotated[Keys, RefTo("Grape")] = ()
    dish: Annotated[Keys, RefTo("Dish")]


class SelfCheck(Edge):
    """Exam self-check: a grape a wine is made of."""

    type: Literal["SelfCheck"] = "SelfCheck"
    grape: Annotated[Keys, RefTo("Grape")]
    wine: Annotated[Keys, RefTo("Wine", "Place")]


class Maturation(Edge):
    """When a wine is ready to drink."""

    type: Literal["Maturation"] = "Maturation"
    wine: Annotated[Keys, RefTo("Wine", "Place")]
    moment: Annotated[Keys, RefTo("Factor")]




AnyEdge = Annotated[
    ZoneMember | ZoneSet | WineContains | GrapeSet | MostPlanted | Flagship | Crossing | GrapeStyle | AreaStyle
    | Production | LevelOf | EuCategory | LabelTerm | DesignationFor | AppliesTo | Terroir | Causation | HasAroma
    | Remedy | Measure | Claim | Pairing | SelfCheck | Maturation,
    Field(discriminator="type"),
]
EDGE_TYPES: dict[str, type[Edge]] = {cls.__name__: cls for cls in Edge.__subclasses__()}
assert set(get_args(get_args(AnyEdge)[0])) == set(Edge.__subclasses__()), "add the new edge type to AnyEdge"
