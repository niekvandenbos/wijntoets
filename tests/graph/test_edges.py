import pytest
from pydantic import ValidationError

from graph.edges import Causation, GrapeSet, Measure, Terroir
from graph.nodes import Grape
from tests.conftest import load_with_shared


def test_roles_are_declared_per_edge_type():
    assert {"area", "grape"} == GrapeSet.ROLES and {"area", "grape"} == GrapeSet.REQUIRED
    assert {"cause", "effect"} == Causation.REQUIRED and "context" in Causation.ROLES
    assert Grape in GrapeSet.ROLE_TYPES["grape"]


def test_roles_are_lifted_and_given_back_in_declaration_order():
    edge = Terroir.model_validate({"id": "e", "type": "Terroir", "explanation": "x",
                                   "roles": {"factor": ["loess", "granite"], "area": "wachau"}})
    assert edge.roles == {"area": ("wachau",), "factor": ("loess", "granite")}
    assert list(edge.roles) == ["area", "factor"] and edge.node_keys == ["wachau", "loess", "granite"]
    with pytest.raises(ValidationError, match="also given as a field"):
        Terroir.model_validate({"id": "e", "explanation": "x", "area": "a", "roles": {"area": "a", "factor": "f"}})


def test_edge_roles_and_types_are_checked(tmp_path):
    land = {"places": {"l": {"kind": "country"}}}
    ok = {"id": "e", "type": "GrapeSet", "roles": {"area": "l", "grape": ["riesling"]}, "explanation": "x"}
    assert load_with_shared(tmp_path, a={**land, "edges": [ok]}).edges_of("riesling")
    with pytest.raises(ValueError, match="unknown role"):
        roles = {"place": "l", "area": "l", "grape": ["riesling"]}
        load_with_shared(tmp_path, a={**land, "edges": [{**ok, "roles": roles}]})
    with pytest.raises(ValueError, match="expected Place"):
        load_with_shared(tmp_path, a={**land, "edges": [{**ok, "roles": {"area": "riesling", "grape": "riesling"}}]})


def test_required_roles_and_edge_types(tmp_path):
    land = {"places": {"l": {"kind": "country"}}}
    with pytest.raises(ValueError, match="missing required role"):
        load_with_shared(tmp_path, a={**land, "edges": [{"id": "e", "type": "GrapeSet", "roles": {"grape": "riesling"},
                                                         "explanation": "x"}]})
    with pytest.raises(ValueError, match="unknown edge type"):
        load_with_shared(tmp_path, a={**land, "edges": [{"id": "e", "type": "Nope", "roles": {}, "explanation": "x"}]})


def test_measure_numbers_and_one_unit_per_quantity(tmp_path):
    ok = {"id": "m1", "type": "Measure", "roles": {"subject": "riesling"}, "quantity": "temperature", "low": 12,
          "high": 18, "unit": "°C", "explanation": "x"}
    measure = load_with_shared(tmp_path, a={"edges": [ok]}).edges["m1"]
    assert isinstance(measure, Measure) and measure.high == 18
    with pytest.raises(ValueError, match="larger number high"):
        load_with_shared(tmp_path, a={"edges": [{**ok, "high": 10}]})
    with pytest.raises(ValueError, match="unit: String should have at least 1 character"):
        load_with_shared(tmp_path, a={"edges": [{**ok, "unit": ""}]})
    with pytest.raises(ValueError, match="missing required field 'low'"):
        load_with_shared(tmp_path, a={"edges": [{k: v for k, v in ok.items() if k != "low"}]})
    with pytest.raises(ValueError, match="quantity: Input should be"):
        load_with_shared(tmp_path, a={"edges": [{**ok, "quantity": "alcohol"}]})
    with pytest.raises(ValueError, match="measured in"):
        load_with_shared(tmp_path, a={"edges": [ok, {**ok, "id": "m2", "unit": "°F"}]})


def test_causation_takes_concepts_and_aromas(tmp_path):
    facts = {"concepts": {"oak": {"kind": "winemaking"}}, "aromas": {"vanilla": {"depth": 3}}}
    edge = {"id": "c", "type": "Causation", "roles": {"cause": "oak", "effect": "vanilla"}, "explanation": "x"}
    assert load_with_shared(tmp_path, a={**facts, "edges": [edge]}).edges["c"].roles["effect"] == ("vanilla",)
    with pytest.raises(ValueError, match="expected Factor/Concept"):
        roles = {"cause": "riesling", "effect": "vanilla"}
        load_with_shared(tmp_path, a={**facts, "edges": [{**edge, "roles": roles}]})


def test_profile_scales_and_aroma_edge(tmp_path):
    grape = {"g": {"style": "white", "profile": {"acidity": 9}}}
    assert load_with_shared(tmp_path, a={"grapes": grape}).grape("g").profile == {"acidity": 9}
    with pytest.raises(ValueError, match="values 0-10"):
        load_with_shared(tmp_path, a={"grapes": {"g": {"style": "white", "profile": {"zuur": 9}}}})
    with pytest.raises(ValueError, match="values 0-10"):
        load_with_shared(tmp_path, a={"grapes": {"g": {"style": "white", "profile": {"acidity": 11}}}})
    edge = {"id": "h", "type": "HasAroma", "roles": {"subject": "riesling", "aroma": "lime"}, "explanation": "x"}
    with pytest.raises(ValueError, match="expected Aroma"):
        load_with_shared(tmp_path, a={"edges": [{**edge, "roles": {"subject": "riesling", "aroma": "white"}}]})
