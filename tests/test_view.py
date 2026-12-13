import view
from generate import OUT as QUESTIONS
from graph.graph import Graph
from graph.nodes import Wine


def test_build_public_flag(tmp_path, monkeypatch):
    monkeypatch.setattr(view, "OUT", tmp_path / "graph.html")
    monkeypatch.setattr(view, "PUBLIC_OUT", tmp_path / "viewer.html")
    editor = view.build(view.FACTS, QUESTIONS).read_text()
    public = view.build(view.FACTS, QUESTIONS, public=True).read_text()
    assert "PUBLIC = false" in editor and "PUBLIC = true" in public
    assert "/*DATA*/" not in public and "/*PUBLIC*/" not in public


def test_field_links_follow_every_ref_field():
    graph = Graph.load(view.FACTS)
    wine = next(n for n in graph.nodes.values() if isinstance(n, Wine) and n.styles)
    labels = {(link["label"], link["t"]) for link in view._field_links(wine)}
    assert {("styles", s) for s in wine.styles} <= labels
    assert not any("[" in label for label, _ in labels)   # synonyms are no nodes of their own
