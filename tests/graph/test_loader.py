import pytest

from graph.loader import GENERAL_TOPICS, NODE_SECTIONS, read_facts, read_file
from graph.nodes import Grape
from tests.conftest import load_with_shared


def test_unknown_section_and_bad_field_name_the_file(tmp_path):
    with pytest.raises(ValueError, match=r"a\.yaml: unknown section"):
        load_with_shared(tmp_path, a={"grape": {"x": {"style": "white"}}})
    (tmp_path / "b").mkdir()
    with pytest.raises(ValueError, match=r"b\.yaml: grapes\.x: .*stlye"):
        load_with_shared(tmp_path / "b", b={"grapes": {"x": {"stlye": "white"}}})


def test_duplicate_key_in_one_file_is_rejected(tmp_path):
    (tmp_path / "a.yaml").write_text("grapes:\n  gamay: {style: red}\n  gamay: {style: white}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate key"):
        load_with_shared(tmp_path)


def test_read_file_gives_keys_and_default_names(tmp_path):
    path = tmp_path / "a.yaml"
    path.write_text("grapes:\n  gamay: {style: red}\n  pinot-noir: {name: pinot noir, style: red}\nplaces:\n",
                    encoding="utf-8")
    nodes = read_file(path, "a.yaml").nodes()
    assert {k: n.name for k, n in nodes.items()} == {"gamay": "gamay", "pinot-noir": "pinot noir"}
    assert isinstance(nodes["gamay"], Grape) and nodes["gamay"].key == "gamay"


def test_read_facts_records_files_and_adds_synonyms_across_files(tmp_path):
    (tmp_path / "_shared.yaml").write_text("grapes:\n  gamay: {style: red}\nstyles:\n  red: {color: red}\n",
                                           encoding="utf-8")
    (tmp_path / "land").mkdir()
    (tmp_path / "land" / "places.yaml").write_text(
        "places:\n  land: {kind: country}\nsynonyms:\n  gamay: [{name: gamay noir, where: [land]}]\n", encoding="utf-8")
    nodes, edges, files = read_facts(tmp_path)
    assert files == {"gamay": "_shared.yaml", "red": "_shared.yaml", "land": "land/places.yaml"} and not edges
    assert [s.name for s in nodes["gamay"].synonyms] == ["gamay noir"]
    (tmp_path / "land" / "more.yaml").write_text("synonyms:\n  nope: [{name: x}]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown key 'nope'"):
        read_facts(tmp_path)


def test_duplicate_key_across_files_names_both(tmp_path):
    (tmp_path / "a.yaml").write_text("grapes:\n  gamay: {}\n", encoding="utf-8")
    (tmp_path / "b.yaml").write_text("grapes:\n  gamay: {}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"b\.yaml: duplicate key 'gamay' \(also in a\.yaml\)"):
        read_facts(tmp_path)


def test_sections_and_topics():
    assert NODE_SECTIONS["grapes"] is Grape
    assert GENERAL_TOPICS["_shared.yaml"][0] == "grapes" and GENERAL_TOPICS["_terroir.yaml"][2] == ("2c.3",)
