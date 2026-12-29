"""Static study pages for search engines and readers: one per country and one per general topic, with facts from
the graph and a few example questions, plus uitleg.html linking them all. build_site.py fills header and footer."""
from __future__ import annotations

import hashlib
import json
import math
import pathlib
import re
import unicodedata
from html import escape
from typing import Any
from urllib.parse import quote

from graph import edges as e
from graph.graph import GENERAL_TOPICS, Graph
from graph.nodes import Grape, Place, PlaceKind

MAX_FACTS = 8          # per group of facts
MAX_TOPIC_FACTS = 25
EXAMPLES = 3           # per region section
MAX_TOPIC_EXAMPLES = 8
MIN_QUESTIONS = 5      # a country with fewer is too thin for a page of its own
# the facts of an area, in reading order; other edge types come last under "Verder"
GROUPS: tuple[tuple[str, tuple[type[e.Edge], ...]], ...] = (
    ("Klimaat en bodem", (e.Terroir, e.Causation)),
    ("Druiven", (e.GrapeSet, e.MostPlanted, e.Flagship)),
)

# country key -> outline rings of [lon, lat], from Natural Earth (maps/README.md)
OUTLINES = pathlib.Path(__file__).parent / "maps" / "countries.json"
MAP_WIDTH = 600
# map icon and legend name per tier: a circle for a region, a diamond for a subregion, a square for an appellation
ICONS = {1: ("M-5 0a5 5 0 1 0 10 0a5 5 0 1 0-10 0Z", "Streek"),
         2: ("M0-5L5 0L0 5L-5 0Z", "Deelgebied"),
         3: ("M-3-3H3V3H-3Z", "Appellatie of dorp")}

Question = dict[str, Any]
Rings = list[list[list[float]]]


def slug(text: str) -> str:
    """A lowercase ASCII file name part of a Dutch name."""
    plain = unicodedata.normalize("NFKD", text.replace("'", "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")


def _order(question: Question) -> str:
    """A stable shuffle: the same questions on every build."""
    return hashlib.sha1(question["id"].encode()).hexdigest()


def pick(questions: list[Question], count: int) -> list[Question]:
    """Up to count example questions, of different kinds while there are enough."""
    ordered = sorted(questions, key=_order)
    first = {q["kind"]: q for q in reversed(ordered)}
    varied = sorted(first.values(), key=_order)
    return (varied + [q for q in ordered if q not in varied])[:count]


def _group(edge: e.Edge) -> int:
    """The index in GROUPS of an edge, len(GROUPS) for the rest."""
    return next((i for i, (_, types) in enumerate(GROUPS) if isinstance(edge, types)), len(GROUPS))


def _figures(place: Place) -> str:
    """Area and yearly production, as far as the facts state them."""
    stated = [(place.hectares, "hectare wijngaard"), (place.hectoliters, "hectoliter wijn per jaar")]
    parts = [f"{number:,.0f} {unit}".replace(",", ".") for number, unit in stated if number]
    return f"<p><strong>Cijfers:</strong> {' · '.join(parts)}</p>\n" if parts else ""


def _area(graph: Graph, place: Place, edges: list[e.Edge], apart: frozenset[str] = frozenset()) -> str:
    """The facts of an area by subject, then per area inside it the facts that are only about that one.
    The areas in apart have a section of their own."""
    inside = {child.key: {child.key, *(p.key for p in graph.descendants(child.key))}
              for child in graph.children(place.key) if child.in_scope and child.key not in apart}
    own: list[e.Edge] = []
    per_child: dict[str, list[e.Edge]] = {key: [] for key in inside}
    for x in edges:
        touched = [key for key, keys in inside.items() if keys.intersection(x.node_keys)]
        (per_child[touched[0]] if len(touched) == 1 and place.key not in x.node_keys else own).append(x)
    out = _figures(place)
    for i, title in enumerate([*(title for title, _ in GROUPS), "Verder"]):
        if facts := _facts([x for x in own if _group(x) == i], MAX_FACTS):
            out += f"<h3>{title}</h3>\n{facts}"
    for child in graph.children(place.key):
        if child.key in inside and (text := _figures(child) + _facts(per_child[child.key], MAX_FACTS)):
            out += f"<h3>{escape(child.name)}{_graph_link(child.key)}</h3>\n{text}"
    return out


def _graph_link(key: str) -> str:
    """A "⋯" toggle (no JS needed) that opens a link to a node in the graph viewer (graaf.html#graaf/<key>);
    site/js/study.js adds the report button to the same panel."""
    return (' <details class="more"><summary aria-label="Meer opties" title="Meer opties">⋯</summary>'
            f'<span class="popup"><a class="graph-link" href="graaf.html#graaf/{escape(key)}">In de graaf bekijken</a>'
            "</span></details>")


def _facts(edges: list[e.Edge], limit: int) -> str:
    """The explanations of the in-scope edges as a list; each fact links to its first node in the graph and
    carries its edge ID so site/js/study.js can add a report button."""
    ranked = sorted(edges, key=_group)
    first = {x.explanation: x for x in reversed(ranked) if x.in_scope}
    facts = [first[text] for text in dict.fromkeys(x.explanation for x in ranked if x.in_scope)][:limit]
    if not facts:
        return ""
    return "<ul>\n" + "".join(
        f'<li data-report="edge" data-id="{escape(x.id)}">{escape(x.explanation)}{_graph_link(x.node_keys[0])}</li>\n'
        for x in facts) + "</ul>\n"


def _examples(questions: list[Question], count: int) -> str:
    """Example questions with their options; the answer is folded away."""
    out: list[str] = []
    for q in pick(questions, count):
        options = [q["answer"], *(d["text"] for d in q["distractors"])]
        options.sort(key=lambda option: hashlib.sha1((q["id"] + option).encode()).hexdigest())
        items = "".join(f"<li>{escape(option)}</li>" for option in options)
        mark = f'data-report="question" data-id="{escape(q["id"])}" data-version="{q["version"]}"'
        out.append(f'<div class="example" {mark}>\n<p><strong>{escape(q["question"])}</strong></p>\n<ul>{items}</ul>\n'
                   f'<details><summary>Antwoord</summary><p>{escape(q["answer"])}. {escape(q["explanation"])}</p>'
                   "</details>\n</div>\n")
    return "".join(out)


def _page(title: str, description: str, heading: str, body: str, hub: bool = False,
          practise: str = '<p><a href="oefenen.html">Oefen met alle vragen</a></p>') -> str:
    """A whole page around a body, with the header and footer placeholders; every page but the hub links back to it."""
    crumb = "" if hub else '<p class="crumb"><a href="uitleg.html">← Leren</a></p>\n'
    return f"""<!DOCTYPE html>
<html lang="nl">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)} – wijntoets.nl</title>
  <meta name="description" content="{escape(description)}">
  <link rel="icon" href="favicon.svg" type="image/svg+xml">
  <link rel="stylesheet" href="css/site.css">
</head>
<body>
  <!-- header -->
  <main>
{crumb}<h1>{escape(heading)}</h1>
{body}{practise}
  </main>
  <!-- footer -->
  <script type="module" src="js/study.js"></script>
</body>
</html>
"""


def _tier(graph: Graph, place: Place) -> int:
    """1 = a region right under its country, 3 = an appellation or village, 2 = what lies between."""
    if len(graph.ancestors(place.key)) == 1:
        return 1
    return 3 if place.kind in (PlaceKind.APPELLATION, PlaceKind.MUNICIPALITY) else 2


def _box(points: list[tuple[float, float]]) -> str:
    """A 3:2 viewBox around the points with a 10% margin on each side."""
    xs, ys = [x for x, _ in points], [y for _, y in points]
    width = max((max(xs) - min(xs)) * 1.2, (max(ys) - min(ys)) * 1.2 * 1.5, MAP_WIDTH / 40)
    left, top = (min(xs) + max(xs) - width) / 2, (min(ys) + max(ys) - width / 1.5) / 2
    return f"{left:.1f} {top:.1f} {width:.1f} {width / 1.5:.1f}"


def _map_box(box: str, full: str, label: str, land: str, dots: str, region: bool = False) -> str:
    """One map with its overview map and buttons; box is what it shows at first and at most."""
    extra = " data-all" if region else ""
    return f"""<div class="map-box"{extra}>
<svg class="map" viewBox="{box}" role="img" aria-label="{label}">{land}{dots}</svg>
<svg class="minimap" viewBox="{full}" aria-hidden="true"><use href="#outline"/><rect/></svg>
<div class="map-buttons" hidden><button type="button" data-zoom="1.6" aria-label="Inzoomen">+</button>
<button type="button" data-zoom="0.625" aria-label="Uitzoomen">−</button>
<button type="button" data-zoom="0.001" aria-label="Hele kaart">⤢</button></div>
</div>
"""


def _maps(graph: Graph, country: Place, rings: Rings) -> tuple[str, dict[str, str]]:
    """The SVG map of a country with a dot per wine area, and per region key a map of just that region."""
    areas = [(p, p.lon, p.lat) for p in graph.descendants(country.key)
             if p.in_scope and p.kind is not PlaceKind.ZONE and p.lon is not None and p.lat is not None]
    if not areas:
        return "", {}
    west, east = min(a[1] for a in areas), max(a[1] for a in areas)
    south, north = min(a[2] for a in areas), max(a[2] for a in areas)
    # only the outline parts near the wine areas: no French Guiana or Alaska
    near = [r for r in rings
            if min(x for x, _ in r) <= east + 5 and max(x for x, _ in r) >= west - 5
            and min(y for _, y in r) <= north + 5 and max(y for _, y in r) >= south - 5]
    lons = [x for r in near for x, _ in r] + [a[1] for a in areas]
    lats = [y for r in near for _, y in r] + [a[2] for a in areas]
    squeeze = math.cos(math.radians((min(lats) + max(lats)) / 2))
    scale = MAP_WIDTH / max((max(lons) - min(lons)) * squeeze, max(lats) - min(lats))

    def at(lon: float, lat: float) -> tuple[float, float]:
        return round((lon - min(lons)) * squeeze * scale, 1), round((max(lats) - lat) * scale, 1)

    outline = "".join("M" + "L".join(f"{x} {y}" for x, y in (at(lon, lat) for lon, lat in r)) + "Z" for r in near)
    tiers = {place.key: _tier(graph, place) for place, _, _ in areas}
    # areas with a finer kind of area drawn inside them make way for those when zoomed in
    replaced = {key for child, tier in tiers.items() for key in graph.ancestors(child)
                if key in tiers and tiers[key] < tier}

    def dots(shown: list[tuple[Place, float, float]]) -> str:
        out = ""
        # regions last, so they are drawn on top; map.js decides by data-tier what to show
        for place, lon, lat in sorted(shown, key=lambda a: -tiers[a[0].key]):
            x, y = at(lon, lat)
            tier = tiers[place.key]
            hidden = "" if tier == 1 else ' style="display:none"'
            data = f'data-x="{x}" data-y="{y}" data-tier="{tier}"' + (" data-group" if place.key in replaced else "")
            out += (f'<path class="dot" d="{ICONS[tier][0]}" transform="translate({x} {y})" {data}>'
                    f"<title>{escape(place.name)}</title></path>"
                    f'<text x="{x + 8}" y="{y + 4}" {data}{hidden}>{escape(place.name)}</text>')
        return out

    width, height = at(max(lons), min(lats))
    full = f"-10 -10 {width + 110:.0f} {height + 20:.0f}"
    legend = "".join(f'<li><svg viewBox="-6 -6 12 12" aria-hidden="true"><path d="{ICONS[tier][0]}"/></svg>'
                     f"{ICONS[tier][1]}</li>" for tier in sorted(set(tiers.values())))
    land = f'<path class="land" id="outline" d="{outline}"/>'
    overview = _map_box(full, full, f"Kaart van de wijngebieden van {escape(country.name)}", land, dots(areas))
    overview += f'<ul class="map-legend">{legend}</ul>\n<script type="module" src="js/map.js"></script>\n'
    regions: dict[str, str] = {}
    for region in graph.children(country.key):
        keys = {p.key for p in graph.descendants(region.key)}
        inside = [a for a in areas if a[0].key in keys]
        if inside:
            regions[region.key] = _map_box(
                _box([at(lon, lat) for _, lon, lat in inside]), full, f"Kaart van {escape(region.name)}",
                '<use href="#outline" class="land-copy"/>', dots(inside), region=True)
    return overview, regions


def _country_body(graph: Graph, country: Place, questions: list[Question], overview: str,
                  maps: dict[str, str]) -> str:
    """A practice button, links to the regions, the country map and one section for the country as a whole and one
    per region that has questions."""
    regions = {p.name: p.key for p in graph.children(country.key)}
    by_region: dict[str, list[Question]] = {}
    for q in questions:
        by_region.setdefault(q["topic"].partition(" – ")[2], []).append(q)
    keys = {country.key, *(p.key for p in graph.descendants(country.key))}
    mine = [x for x in graph.edges.values() if keys.intersection(x.node_keys)]
    used: set[str] = set()
    sections: list[str] = []
    for name in sorted(n for n in by_region if n in regions):
        key = regions[name]
        inside = {key, *(p.key for p in graph.descendants(key))}
        local = [x for x in mine if inside.intersection(x.node_keys)]
        used.update(x.id for x in local)
        sections.append(f"<h2 id=\"{slug(name)}\">{escape(name)}{_graph_link(key)}</h2>\n{maps.get(key, '')}"
                        f"{_area(graph, graph.place(key), local)}"
                        f"<h3>Voorbeeldvragen</h3>\n{_examples(by_region[name], EXAMPLES)}")
    rest = [q for name, group in by_region.items() if name not in regions for q in group]
    apart = frozenset(regions[n] for n in by_region if n in regions)
    general = _area(graph, country, [x for x in mine if x.id not in used], apart)
    if rest:
        general += f"<h3>Voorbeeldvragen</h3>\n{_examples(rest, EXAMPLES)}"
    practise = (f'<p><a class="button" href="oefenen.html?land={quote(country.name)}">'
                f"Oefen vragen over {escape(country.name)}</a></p>\n")
    jumps = "".join(f'<li><a href="#{slug(n)}">{escape(n)}</a></li>\n' for n in sorted(by_region) if n in regions)
    jump_list = f'<nav aria-label="Streken"><ul class="links">\n{jumps}</ul></nav>\n' if jumps else ""
    return (f"{practise}{jump_list}{overview}<h2>{escape(country.name)} in het kort</h2>\n{general}"
            f"{''.join(sections)}{practise}")


def _term(key: str, name: str, text: str, report: bool = False) -> str:
    """One entry of a definition list, the term capitalised and linked to its node; report adds a report button."""
    mark = f' data-report="node" data-id="{escape(key)}"' if report else ""
    return f"<dt>{escape(name[:1].upper() + name[1:])}{_graph_link(key)}</dt><dd{mark}>{escape(text)}</dd>\n"


def _grapes(graph: Graph) -> str:
    """Per grape in scope the countries where the facts say it matters."""
    rows: list[str] = []
    for grape in sorted((g for g in graph.nodes_of(Grape) if g.in_scope), key=lambda g: g.name):
        keys = [k for edge_type in (e.GrapeSet, e.MostPlanted, e.Flagship)
                for x in graph.edges_of(grape.key, edge_type) if x.in_scope for k in x.node_keys]
        codes = {graph.country_of(k) for k in keys if isinstance(graph.nodes[k], Place)}
        if names := sorted(graph.nodes[code].name for code in codes if code):
            rows.append(_term(grape.key, grape.name, ", ".join(names)))
    return f"<h2>Waar welke druif belangrijk is</h2>\n<dl>\n{''.join(rows)}</dl>\n"


def _topic_body(graph: Graph, file: str, questions: list[Question]) -> str:
    """Facts, terms and example questions of one shared facts file."""
    facts = _facts([x for x in graph.edges.values() if graph.files.get(x.id) == file], MAX_TOPIC_FACTS)
    terms = [(key, node.name, definition) for key, node in graph.nodes.items()
             if graph.files.get(key) == file and node.in_scope
             and (definition := getattr(node, "definition", None))]
    glossary = "".join(_term(key, name, text, report=True) for key, name, text in sorted(terms, key=lambda t: t[1]))
    body = f"<h2>Belangrijke feiten</h2>\n{facts}" if facts else ""
    body += _grapes(graph) if file == "_shared.yaml" else ""
    body += f"<h2>Begrippen</h2>\n<dl>\n{glossary}</dl>\n" if glossary else ""
    return body + f"<h2>Voorbeeldvragen</h2>\n{_examples(questions, MAX_TOPIC_EXAMPLES)}"


def _links(links: list[tuple[str, str]]) -> str:
    """A list of links, sorted by name."""
    items = "".join(f'<li><a href="{file}">{escape(name)}</a></li>\n' for name, file in sorted(links))
    return f'<ul class="links">\n{items}</ul>\n'


def pages(graph: Graph, folder: pathlib.Path) -> dict[str, str]:
    """File name -> HTML of every study page, from the facts and the questions in folder."""
    by_file = {path.relative_to(folder).with_suffix("").as_posix():
               [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
               for path in sorted(folder.rglob("*.jsonl"))}
    outlines: dict[str, Rings] = json.loads(OUTLINES.read_text(encoding="utf-8"))
    out: dict[str, str] = {}
    countries: list[tuple[str, str]] = []
    everything = [q for group in by_file.values() for q in group]
    for country in (p for p in graph.nodes_of(Place) if p.kind is PlaceKind.COUNTRY):
        questions = [q for q in everything if q["topic"].partition(" – ")[0] == country.name]
        if len(questions) < MIN_QUESTIONS:
            continue
        file = f"oefenvragen-{slug(country.name)}.html"
        overview, region_maps = _maps(graph, country, outlines[country.key])
        out[file] = _page(
            f"Wijnbrevet oefenvragen {country.name}",
            f"Belangrijke feiten en gratis oefenvragen over de wijnen van {country.name} voor het Wijnbrevet (SDEN 3).",
            f"Wijn uit {country.name}: feiten en oefenvragen",
            _country_body(graph, country, questions, overview, region_maps), practise="")
        countries.append((country.name, file))
    topics: list[tuple[str, str]] = []
    for source, (key, name, _) in GENERAL_TOPICS.items():
        questions = by_file.get(f"general/{key}", [])
        if not questions:
            continue
        file = f"oefenvragen-{slug(name)}.html"
        out[file] = _page(
            f"Wijnbrevet oefenvragen {name.lower()}",
            f"Belangrijke feiten, begrippen en gratis oefenvragen over {name.lower()} voor het Wijnbrevet (SDEN 3).",
            f"{name}: feiten en oefenvragen", _topic_body(graph, source, questions))
        topics.append((name, file))
    out["uitleg.html"] = _page(
        "Wijnbrevet uitleg per land en onderwerp",
        "Feiten en oefenvragen voor het Wijnbrevet (SDEN 3), per wijnland en per onderwerp.",
        "Leren voor het Wijnbrevet",
        '''<a class="card-link" href="wijnbrevet.html"><h2>Over het examen</h2>
<p>Hoe het SDEN 3 examen werkt en welke toetstermen er zijn.</p></a>
'''
        f"<h2>Per land</h2>\n{_links(countries)}<h2>Per onderwerp</h2>\n{_links(topics)}"
        '''<h2>Meer</h2>
<ul>
<li><a href="oefenen.html">Oefenen met alle vragen</a>: kies een land, streek of onderwerp en krijg meteen uitleg</li>
<li><a href="examen.html">Oefenexamen</a>: 54 theorievragen, verdeeld zoals op het echte examen</li>
<li><a href="vragen.html">Alle vragen</a>: elke oefenvraag met antwoord, per land of onderwerp</li>
<li><a href="graaf.html">Graaf</a>: alle feiten als netwerk van streken, druiven en bodems</li>
</ul>
''', hub=True, practise="")
    return out
