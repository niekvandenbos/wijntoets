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
    assert 'href="graaf.html#graaf/burgenland"' in austria and 'class="example"' in austria
    assert '<h2 id="burgenland">Burgenland <details' in austria
    assert 'aria-label="Kaart van Niederösterreich"' in austria
    assert '<svg class="map"' in austria and "<title>Wachau</title>" in austria
    assert "46.000 hectare wijngaard" in austria and "<h3>Klimaat en bodem</h3>" in austria
    assert austria.count("14.000 hectare") == 1 and "<h3>Wachau <details" in austria
    assert 'href="oefenen.html?land=Oostenrijk"' in austria
    assert '<a href="#burgenland">' in austria and '<h2 id="burgenland">' in austria
    assert "<dt>Chardonnay <details" in built["oefenvragen-druiven.html"]
    assert 'data-report="edge" data-id="at-' in austria and 'data-report="question" data-id="' in austria
    assert 'src="js/study.js"' in austria
    assert "oefenvragen-aromas.html" in built
    assert all(f'href="{name}"' in built["uitleg.html"] for name in built if name != "uitleg.html")
    assert all(f'href="{name}"' in built["uitleg.html"] for name in ("wijnbrevet.html", "vragen.html", "graaf.html"))
    assert 'href="uitleg.html" aria-current="true"' in build_site.render("oefenvragen-oostenrijk.html", austria)
    assert "https://wijntoets.nl/oefenvragen-oostenrijk<" in build_site.sitemap(built)
