"""Build the static site into build/site/: site/ + questions/ + the graph viewer as viewer.html (shown in graaf.html
and vragen.html) + sitemap.xml listing every page in site/.

    uv run python build_site.py           # build (CI deploys build/site/)
    uv run python build_site.py --serve   # serve on http://localhost:8010 for local development

--serve reads site/ and questions/ straight from disk, so edits show on reload. viewer.html is built once at start.
Pages hold <!-- header --> and <!-- footer -->; both are filled from site/partials/ when built or served.
js/config.js tells the site where Supabase is, from SUPABASE_URL, SUPABASE_KEY (the publishable key) and
SUPABASE_SCHEMA (default public; pr_<number> for PR previews), and TURNSTILE_SITE_KEY for the login CAPTCHA
(optional). Without SUPABASE_URL there are no accounts, logging or reports: local development never writes to prod
by accident. See docs/database.md.
"""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import os
import pathlib
import shutil
import socketserver
from typing import Any

import view
from graph.graph import Graph
from pages import pages as study_pages

ROOT = pathlib.Path(__file__).parent
SITE = ROOT / "site"
FACTS = ROOT / "facts"
QUESTIONS = ROOT / "questions"
OUT = ROOT / "build" / "site"
PARTIALS = SITE / "partials"
SITE_URL = "https://wijntoets.nl"


def render(name: str, html: str) -> str:
    """The page with the shared header (its own or its section's nav link marked current) and footer filled in."""
    header = (PARTIALS / "header.html").read_text(encoding="utf-8")
    if name == "wijnbrevet.html" or name.startswith("oefenvragen-"):
        header = header.replace('<a href="uitleg.html"', '<a href="uitleg.html" aria-current="true"')
    else:
        header = header.replace(f'<a href="{name}"', f'<a href="{name}" aria-current="page"')
    footer = (PARTIALS / "footer.html").read_text(encoding="utf-8")
    if not _noindex(html):
        path = _url_path(name)
        canonical = f'  <link rel="canonical" href="{SITE_URL}/{path}">\n'
        html = html.replace('  <link rel="icon"', canonical + '  <link rel="icon"', 1)
    return html.replace("  <!-- header -->\n", header).replace("  <!-- footer -->\n", footer)


def config() -> str:
    """js/config.js: where Supabase is (url null when SUPABASE_URL is unset) and the CAPTCHA site key."""
    url = os.environ.get("SUPABASE_URL") or None
    settings = {"url": url, "key": os.environ.get("SUPABASE_KEY") if url else None,
                "schema": os.environ.get("SUPABASE_SCHEMA") or "public",
                "captcha": os.environ.get("TURNSTILE_SITE_KEY") or None}
    comment = "// Written by build_site.py; url null = no accounts, logging or reports.\n"
    return f"{comment}export default {json.dumps(settings)};\n"


def headers() -> dict[str, str]:
    """Security headers for every page (written to _headers for the host, sent by --serve as well).
    'unsafe-inline' scripts: the viewer and graaf.html use inline script and onclick handlers."""
    supabase = os.environ.get("SUPABASE_URL") or ""
    turnstile = "https://challenges.cloudflare.com"
    csp = ("default-src 'self'; "
           f"script-src 'self' 'unsafe-inline' {turnstile}; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
           f"connect-src 'self' {supabase}; frame-src 'self' {turnstile}; frame-ancestors 'self'; "
           "object-src 'none'; base-uri 'none'; form-action 'self'")
    return {"Content-Security-Policy": csp, "Referrer-Policy": "strict-origin-when-cross-origin",
            "X-Content-Type-Options": "nosniff"}


def _page_order(page: pathlib.Path) -> tuple[bool, str]:
    """Sort key for pages: index first, then by name."""
    return page.stem != "index", page.stem


def _url_path(name: str) -> str:
    """The clean URL path of a page file."""
    return "" if name == "index.html" else name.removesuffix(".html")


def _noindex(html: str) -> bool:
    """True when the page asks search engines to stay away (it is then left out of the sitemap too)."""
    return "noindex" in html


def sitemap(pages: dict[str, str]) -> str:
    """sitemap.xml listing the pages by their clean URL (the host redirects /x.html to /x)."""
    urls = []
    for name, html in pages.items():
        if not _noindex(html):
            urls.append(f"  <url><loc>{SITE_URL}/{_url_path(name)}</loc></url>\n")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"{''.join(urls)}</urlset>\n")


def build() -> pathlib.Path:
    """Write the whole site into build/site/ and return that folder."""
    graph = view.build(FACTS, QUESTIONS, public=True)
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(SITE, OUT, ignore=shutil.ignore_patterns("partials"))
    pages = {page.name: page.read_text(encoding="utf-8") for page in sorted(SITE.glob("*.html"), key=_page_order)}
    pages |= study_pages(Graph.load(FACTS), QUESTIONS)
    for name, html in pages.items():
        (OUT / name).write_text(render(name, html), encoding="utf-8")
    (OUT / "sitemap.xml").write_text(sitemap(pages), encoding="utf-8")
    (OUT / "js" / "config.js").write_text(config(), encoding="utf-8")
    header_lines = [f"  {name}: {value}\n" for name, value in headers().items()]
    (OUT / "_headers").write_text("/*\n" + "".join(header_lines), encoding="utf-8")
    shutil.copytree(QUESTIONS, OUT / "questions")
    shutil.copy(graph, OUT / "viewer.html")
    return OUT


class DevHandler(http.server.SimpleHTTPRequestHandler):
    """Serves site/, with /questions/ from questions/, and the public viewer build and study pages it was given
    (bind them with functools.partial)."""

    def __init__(self, *a: Any, viewer: pathlib.Path, study: dict[str, str], **kw: Any) -> None:
        self.viewer = viewer   # set first: the base __init__ already handles the request
        self.study = study
        super().__init__(*a, **kw)

    def translate_path(self, path: str) -> str:
        """The file for a URL path: questions/ and the viewer from their build places, the rest from site/."""
        served = pathlib.Path(super().translate_path(path)).relative_to(SITE)
        if served.parts[:1] == ("questions",):
            return str(ROOT / served)
        if served == pathlib.Path("viewer.html"):
            return str(self.viewer)
        return str(SITE / served)

    def do_GET(self) -> None:
        """js/config.js from the environment, pages with header and footer filled in, other files as they are."""
        if self.path.split("?")[0] == "/js/config.js":
            return self.send(config().encode("utf-8"), "text/javascript; charset=utf-8")
        name = self.path.split("?")[0].lstrip("/")
        if name in self.study:
            return self.send(render(name, self.study[name]).encode("utf-8"), "text/html; charset=utf-8")
        path = pathlib.Path(self.translate_path(self.path))
        if path.is_dir():
            path /= "index.html"
        if path.suffix != ".html" or path.parent != SITE or not path.exists():
            return super().do_GET()
        self.send(render(path.name, path.read_text(encoding="utf-8")).encode("utf-8"), "text/html; charset=utf-8")

    def end_headers(self) -> None:
        """Add the security headers to every response."""
        for name, value in headers().items():
            self.send_header(name, value)
        super().end_headers()

    def send(self, body: bytes, content_type: str) -> None:
        """Send a 200 response with this body."""
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    """Build the site, or with --serve serve site/ for local development."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", action="store_true", help="serve for local development instead of building")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8010)))  # PORT: set by preview tools
    args = parser.parse_args()
    if not args.serve:
        print(f"wrote {build()}")
        return
    viewer = view.build(FACTS, QUESTIONS, public=True)
    study = study_pages(Graph.load(FACTS), QUESTIONS)
    handler = functools.partial(DevHandler, directory=str(SITE), viewer=viewer, study=study)
    socketserver.TCPServer.allow_reuse_address = True  # restart right away on the same port
    with socketserver.TCPServer(("127.0.0.1", args.port), handler) as server:
        print(f"http://localhost:{args.port}  (Ctrl+C to stop)")
        server.serve_forever()


if __name__ == "__main__":
    main()
