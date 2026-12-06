# wijntoets.nl

Practice questions for the Dutch wine certificate level 3 (Wijnbrevet niveau 3), generated from a knowledge graph of wine facts.

Independent project, not affiliated with or endorsed by SDEN. No guarantee of correctness.

Work in progress. See `docs/launch-plan.html` for the plan.

## Layout

- `graph/` – node and edge dataclasses (`model.py`) and the YAML loader with validation (`loader.py`).
- `facts/` – the facts, one file per topic (a country, or `_shared.yaml` for shared nodes). Keys and field names are English; the text content (names, definitions, explanations) is Dutch.

## Try it

```python
from graph.loader import Graph
g = Graph.load("facts")
print(len(g.nodes), len(g.edges))
```

Loading fails on duplicate keys, unknown references, unknown edge roles and cycles in `located_in`.
