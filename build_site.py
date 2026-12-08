"""Build the static site into build/site/: site/ + questions/ + the graph viewer as viewer.html (shown in graaf.html and vragen.html).

    uv run python build_site.py           # build (CI deploys build/site/)
    uv run python build_site.py --serve   # serve on http://localhost:8010 for local development

--serve reads site/ and questions/ straight from disk, so edits show on reload. viewer.html is built once at start.
"""
from __future__ import annotations

import argparse
import functools
import http.server
import os
import pathlib
import shutil
import socketserver

import view

ROOT = pathlib.Path(__file__).parent
SITE = ROOT / "site"
QUESTIONS = ROOT / "questions"
OUT = ROOT / "build" / "site"


def build() -> pathlib.Path:
    graph = view.build(view.FACTS, public=True)
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(SITE, OUT)
    shutil.copytree(QUESTIONS, OUT / "questions")
    shutil.copy(graph, OUT / "viewer.html")
    return OUT


class DevHandler(http.server.SimpleHTTPRequestHandler):
    """Serves site/, with /questions/ from questions/ and /viewer.html from the public viewer build."""

    def translate_path(self, path: str) -> str:
        served = pathlib.Path(super().translate_path(path)).relative_to(SITE)
        if served.parts[:1] == ("questions",):
            return str(ROOT / served)
        if served == pathlib.Path("viewer.html"):
            return str(view.PUBLIC_OUT)
        return str(SITE / served)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", action="store_true", help="serve for local development instead of building")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8010)))  # PORT: set by preview tools
    args = parser.parse_args()
    if not args.serve:
        print(f"wrote {build()}")
        return
    view.build(view.FACTS, public=True)
    handler = functools.partial(DevHandler, directory=str(SITE))
    socketserver.TCPServer.allow_reuse_address = True  # restart right away on the same port
    with socketserver.TCPServer(("127.0.0.1", args.port), handler) as server:
        print(f"http://localhost:{args.port}  (Ctrl+C to stop)")
        server.serve_forever()


if __name__ == "__main__":
    main()
