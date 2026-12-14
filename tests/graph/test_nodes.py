import pytest
from pydantic import ValidationError

from graph.nodes import Color, Concept, ConceptKind, Grape, Place, PlaceKind, Style, Sweetness
from tests.conftest import load_with_shared


def test_shared_facts_load(tmp_path):
    graph = load_with_shared(tmp_path)
    assert graph.grape("riesling").style == "white"
    assert graph.style("white").color is Color.WHITE


def test_place_and_style_fields():
    place = Place(key="wachau", name="Wachau", kind=PlaceKind.REGION, located_in="niederoesterreich", hectares=1300)
    assert place.kind is PlaceKind.REGION and place.hectares == 1300 and place.lat is None   # None: not stated
    assert isinstance(place.hectares, int)   # a YAML int stays an int
    style = Style.model_validate({"key": "s", "name": "s", "color": "white", "sweetness": "noble_sweet"})
    assert style.color is Color.WHITE and style.sweetness is Sweetness.NOBLE_SWEET and not style.sparkling
    with pytest.raises(ValidationError):
        Place.model_validate({"key": "x", "name": "x", "kind": "village"})


def test_a_step_needs_its_rank():
    assert Concept(key="s", name="s", kind=ConceptKind.SPARKLING_STEP, sequence="p", rank=1).rank == 1
    with pytest.raises(ValidationError, match="needs a rank"):
        Concept(key="s", name="s", kind=ConceptKind.SPARKLING_STEP, sequence="p")


def test_profile_scales_are_checked():
    assert Grape(key="g", name="g", profile={"acidity": 9}).profile == {"acidity": 9}
    with pytest.raises(ValidationError, match="values 0-10"):
        Grape(key="g", name="g", profile={"zuur": 9})
