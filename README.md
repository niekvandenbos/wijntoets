# wijntoets.nl

Practice questions for the Dutch wine certificate level 3 (Wijnbrevet niveau 3), generated from a knowledge graph of wine facts.

Independent project, not affiliated with or endorsed by SDEN. No guarantee of correctness.

Work in progress. See `docs/launch-plan.html` for the plan.

## Layout

- `graph/` – node and edge dataclasses (`model.py`) and the YAML loader with validation (`loader.py`).
- `facts/` – the facts: `_shared.yaml` and `_terroir.yaml` for shared nodes, one folder per country (`facts/austria/`). Keys are English ASCII slugs; the text content (names, definitions, explanations) is Dutch.
- `generate.py` – generates `questions/<country>.jsonl` and `questions/index.json` from the facts.
- `view.py` – local graph viewer (`uv run python view.py`, then open http://localhost:8000).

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
