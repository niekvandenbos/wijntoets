import pytest
from pydantic import BaseModel, ValidationError

from graph.fields import SLUG, Keys, Model, Profile, Shares, Slug, ref_to, refs
from graph.nodes import Grape, Synonym
from tests.conftest import load_with_shared


class Item(Model):
    key: Slug
    keys: Keys = ()
    profile: Profile = None
    shares: Shares = None


def test_keys_are_ascii_slugs(tmp_path):
    with pytest.raises(ValueError, match="slugs"):
        load_with_shared(tmp_path, a={"places": {"Wachau": {"kind": "country"}}})


def test_slug_pattern():
    assert SLUG.fullmatch("gruener-veltliner") and SLUG.fullmatch("at-1855")
    for bad in ("Wachau", "grüner", "a--b", "-a", "a_b"):
        assert not SLUG.fullmatch(bad), bad
    with pytest.raises(ValidationError, match="slugs"):
        Item(key="Wachau")


def test_models_are_frozen_and_strict():
    item = Item(key="a")
    with pytest.raises(ValidationError):
        item.key = "b"   # pyright: ignore[reportAttributeAccessIssue]  # frozen: assigning must fail
    with pytest.raises(ValidationError, match="extra"):
        Item.model_validate({"key": "a", "stlye": "white"})


def test_keys_take_one_bare_key():
    assert Item(key="a", keys="b").keys == ("b",)   # pyright: ignore[reportArgumentType]  # the YAML shorthand
    assert Item(key="a", keys=("b", "c")).keys == ("b", "c")


def test_profile_and_shares_ranges():
    assert Item(key="a", profile={"tannin": 9}).profile == {"tannin": 9}
    with pytest.raises(ValidationError, match="values 0-10"):
        Item(key="a", profile={"tannin": 11})
    with pytest.raises(ValidationError, match="not between 0 and 1"):
        Item(key="a", shares={"white": 1.5})
    with pytest.raises(ValidationError, match="more than 1"):
        Item(key="a", shares={"white": 0.6, "red": 0.6})


def test_ref_to_and_refs_find_key_fields():
    assert ref_to(Grape.model_fields["style"]) is not None          # inside an optional
    assert ref_to(Grape.model_fields["name"]) is None
    grape = Grape(key="g", name="g", style="white", synonyms=(Synonym(name="x", where=("wachau",)),))
    found = {field: (keys, types) for field, keys, types in refs(grape)}
    assert found["style"][0] == ("white",)
    assert found["synonyms['x'].where"][0] == ("wachau",)

    class Plain(BaseModel):
        name: str = "x"
    assert list(refs(Plain())) == []
