import pathlib
import shutil

import pytest
import yaml

from graph import model as m
from graph.loader import Graph

SHARED = pathlib.Path(__file__).parent.parent / "facts" / "_shared.yaml"


def load(tmp_path, **files):
    """Load the shared facts plus extra yaml files given as name=dict."""
    shutil.copy(SHARED, tmp_path / "_shared.yaml")
    for name, data in files.items():
        (tmp_path / f"{name}.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return Graph.load(tmp_path)


def test_shared_facts_load(tmp_path):
    graph = load(tmp_path)
    assert graph.grape("riesling").style == "white"
    assert graph.style("white").color is m.Color.WHITE


def test_unknown_reference_and_wrong_type_fail(tmp_path):
    with pytest.raises(ValueError, match="unknown key"):
        load(tmp_path, a={"grapes": {"x": {"style": "nope"}}})
    with pytest.raises(ValueError, match="expected Place"):  # a synonym 'where' must be a Place
        load(tmp_path, b={"synonyms": {"riesling": [{"name": "y", "where": ["chardonnay"]}]}})


def test_places_form_a_tree_without_cycles(tmp_path):
    places = {"A": {"kind": "region", "located_in": "B"}, "B": {"kind": "region", "located_in": "A"}}
    with pytest.raises(ValueError, match="cycle"):
        load(tmp_path, a={"places": places})


def test_edge_roles_and_types_are_checked(tmp_path):
    land = {"places": {"L": {"kind": "country"}}}
    ok = {"id": "e", "type": "GrapeSet", "roles": {"area": "L", "grape": ["riesling"]}, "explanation": "x"}
    assert load(tmp_path, a={**land, "edges": [ok]}).edges_of("riesling")
    with pytest.raises(ValueError, match="unknown role"):
        load(tmp_path, a={**land, "edges": [{**ok, "roles": {"place": "L"}}]})
    with pytest.raises(ValueError, match="expected Place"):
        load(tmp_path, a={**land, "edges": [{**ok, "roles": {"area": "riesling"}}]})


def test_zone_is_not_a_parent(tmp_path):
    places = {"Z": {"kind": "zone"}, "Q": {"kind": "region", "located_in": "Z"}}
    with pytest.raises(ValueError, match="zone"):
        load(tmp_path, a={"places": places})
