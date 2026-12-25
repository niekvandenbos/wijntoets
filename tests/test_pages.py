"""The study pages built from the real facts and questions."""
import build_site
from graph.graph import Graph
from pages import pages, slug


def test_slug() -> None:
    """Dutch names become ASCII file names."""
    assert slug("Italië") == "italie"
    assert slug("Alcohol en gezondheid") == "alcohol-en-gezondheid"


def test_pages() -> None:
    """Countries and topics get a page with facts and questions, linked from uitleg.html and listed in the sitemap."""
    built = pages(Graph.load(build_site.FACTS), build_site.QUESTIONS)
    austria = built["oefenvragen-oostenrijk.html"]
    assert "<h2>Burgenland</h2>" in austria and 'class="example"' in austria
    assert "<dt>Chardonnay</dt>" in built["oefenvragen-druiven.html"]
    assert "oefenvragen-aromas.html" in built
    assert all(f'href="{name}"' in built["uitleg.html"] for name in built if name != "uitleg.html")
    assert "https://wijntoets.nl/oefenvragen-oostenrijk<" in build_site.sitemap(built)
