"""Field types shared by nodes and edges: slugs, numbers, profiles and fields that hold node keys."""
import re
from collections.abc import Iterator
from typing import Annotated, Any, get_args

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict
from pydantic.fields import FieldInfo

SLUG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
PROFILE_SCALES = ("acidity", "tannin", "body", "sweetness", "alcohol")   # Grape/Wine.profile: 0-10 per scale


class Model(BaseModel):
    """Base of every node and edge: immutable, and an unknown field is an error (a typo in the YAML)."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class RefTo:
    """Metadata of a field holding node keys: the node classes (by name) a key there must have.

    Names, not classes, so a node can point at a class defined later in graph.nodes.
    """

    def __init__(self, *names: str) -> None:
        self.names = names

    @property
    def types(self) -> tuple[type, ...]:
        """The node classes the names stand for."""
        import graph.nodes  # graph.nodes imports this module, so it is looked up on first use

        return tuple(getattr(graph.nodes, name) for name in self.names)


def _slug(value: str) -> str:
    """Accept a lowercase ASCII slug only."""
    if not SLUG.fullmatch(value):
        raise ValueError("keys and edge ids are lowercase ASCII slugs (a-z, 0-9, -)")
    return value


def _as_tuple(value: Any) -> Any:
    """Let a list field be written as one bare key."""
    if isinstance(value, str):
        return (value,)
    return value


def _profile(value: dict[str, float] | None) -> dict[str, float] | None:
    """Check that a profile only scores known scales, each 0-10."""
    for scale, score in (value or {}).items():
        if scale not in PROFILE_SCALES or not 0 <= score <= 10:
            raise ValueError(f"profile[{scale!r}]: scales are {PROFILE_SCALES}, values 0-10")
    return value


def _shares(value: dict[str, float] | None) -> dict[str, float] | None:
    """Check that style shares are fractions adding up to at most 1."""
    if not value:
        return value
    for key, share in value.items():
        if not 0 <= share <= 1:
            raise ValueError(f"style_shares[{key!r}]: {share} is not between 0 and 1")
    if sum(value.values()) > 1.01:
        raise ValueError("style_shares add up to more than 1")
    return value


Number = int | float                 # keeps a YAML int an int (13000 ha, not 13000.0)
Slug = Annotated[str, AfterValidator(_slug)]
Key = str                            # one node key; annotate with RefTo to say which node classes it may name
Keys = Annotated[tuple[str, ...], BeforeValidator(_as_tuple)]   # several node keys; one may be written bare
Profile = Annotated[dict[str, Number] | None, AfterValidator(_profile)]
Shares = Annotated[dict[str, Number] | None, AfterValidator(_shares)]


def ref_to(field: FieldInfo) -> RefTo | None:
    """The RefTo of a model field, also when it sits inside an optional (`Annotated[Key, RefTo(...)] | None`)."""
    metadata = list(field.metadata)
    for arg in get_args(field.annotation):
        metadata.extend(getattr(arg, "__metadata__", ()))
    for item in metadata:
        if isinstance(item, RefTo):
            return item
    return None


def refs(model: BaseModel, prefix: str = "") -> Iterator[tuple[str, tuple[str, ...], tuple[type, ...]]]:
    """(field, keys, allowed classes) for every field holding node keys, nested models (synonyms) included."""
    for name, field in type(model).model_fields.items():
        value = getattr(model, name)
        ref = ref_to(field)
        if ref and value:
            keys = (value,) if isinstance(value, str) else value
            yield prefix + name, keys, ref.types
        elif isinstance(value, tuple):
            for item in value:
                if isinstance(item, BaseModel):
                    label = getattr(item, "name", "")
                    yield from refs(item, f"{prefix}{name}[{label!r}].")
