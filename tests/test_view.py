import view
from generator import Generator
from generator.output import write
from tests.conftest import world


def test_build_public_flag(tmp_path, monkeypatch):
    monkeypatch.setattr(view, "OUT", tmp_path / "graph.html")
    monkeypatch.setattr(view, "PUBLIC_OUT", tmp_path / "viewer.html")
    graph = world(tmp_path / "facts")
    write(Generator(graph).all(), tmp_path / "questions")
    editor = view.build(tmp_path / "facts", tmp_path / "questions").read_text()
    public = view.build(tmp_path / "facts", tmp_path / "questions", public=True).read_text()
    assert "PUBLIC = false" in editor and "PUBLIC = true" in public
    assert "/*DATA*/" not in public and "/*PUBLIC*/" not in public


def test_field_links_follow_every_ref_field(tmp_path):
    wines = {"hooglander": {"styles": ["white", "sweet"], "synonyms": [{"name": "hoogwijn", "where": ["hoogland"]}]}}
    wine = world(tmp_path, wines=wines).nodes["hooglander"]
    labels = {(link["label"], link["t"]) for link in view._field_links(wine)}
    assert labels == {("styles", "white"), ("styles", "sweet")}   # synonyms are no nodes of their own
