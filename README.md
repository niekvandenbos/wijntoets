# wijntoets.nl

Practice questions for the Dutch wine certificate level 3 (Wijnbrevet niveau 3), generated from a knowledge graph of wine facts.
Live at **[wijntoets.nl](https://wijntoets.nl)**.

Independent project, not affiliated with or endorsed by SDEN. No guarantee of correctness.

Work in progress. See `docs/launch-plan.html` for the plan.

Found a wrong fact or question? [Open an issue](https://github.com/niekvandenbos/wijntoets/issues).

## Layout

- `graph/` – node and edge models (`nodes.py`, `edges.py`, pydantic), the YAML loader (`loader.py`) and the `Graph` with its cross-file checks (`graph.py`).
- `facts/` – the facts: `_shared.yaml` and `_terroir.yaml` for shared nodes, one folder per country (`facts/austria/`). Keys are English ASCII slugs; the text content (names, definitions, explanations) is Dutch.
- `generate.py` – generates `questions/<country>.jsonl` and `questions/index.json` from the facts; the generator itself is in `generator/` (question kinds in `generator/kinds/`).
- `view.py` – local graph viewer and editor (`uv run python view.py`, then open http://localhost:8000); the YAML editing itself is in `graph/editor.py`.
- `site/` – the static website (vanilla HTML/JS, no build step): practice, oefenexamen, progress, and the viewer (`viewer.html`, shown in `graaf.html` and `vragen.html`).
- `build_site.py` – builds `build/site/` (site + questions + graph); `--serve` serves it on http://localhost:8010 for development.
- `wrangler.jsonc`, `.github/workflows/` – CI runs the tests (Python, site, database) and checks `questions/` is up to
  date; `deploy.yml` deploys each PR to a preview URL and, once CI passes on `main`, runs `supabase db push` and then
  deploys the Cloudflare Worker `wijntoets`.
- `supabase/` – database schema, functions and tests; `sync_questions.py` loads `questions/` into it. See
  `docs/database.md`.

## Try it

```python
from graph.loader import Graph
g = Graph.load("facts")
print(len(g.nodes), len(g.edges))
```

Loading fails with the file name on duplicate keys, keys that are not ASCII slugs, unknown sections or fields,
unknown references, unknown or missing edge roles and cycles in `located_in`.

```bash
uv run python generate.py
```

```bash
uv run pytest
```

```bash
node --test tests/*.test.mjs
```

## Licence

- Code: MIT, see `LICENSE`.
- Content (`facts/`, `questions/`): [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). You may reuse and adapt it, also commercially, as long as you credit wijntoets.nl and share your version under the same licence.
