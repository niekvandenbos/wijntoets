---
name: graph-review
description: Review the wijntoets knowledge graph (facts/) for duplicates, gaps and scope before generating questions. Use when the user asks to check, audit or review the graph/facts, after adding or editing a country, or before a question review — "review the graph", "check Austria for gaps", "are there double definitions", "which regions miss hectares/grapes/styles".
---

# Graph review

Goal: a short, prioritised list of what in `facts/` is wrong, duplicated or missing, with a concrete fix per item.
Loading (`graph/loader.py`, `graph/graph.py`) already rejects broken references, non-slug keys and missing roles; this review is about
content that is valid but probably wrong or incomplete.

## 1. Run the automatic checks

```bash
uv run python -m graph.review --country austria
```

Leave out `--country` for everything. `graph/review.py` reports:

- `duplicate-text`: the same or nearly the same definition/explanation twice (one fact stored twice, or two
  facts that should be one edge with a list).
- `duplicate-name`: two nodes of one class with the same name or synonym (can't be told apart in a question).
- `duplicate-edge`: same type and roles.
- `place-gap`: an in-scope country/region/subregion without a main wine style (`AreaStyle` or `style_shares`),
  grapes (`GrapeSet`/`MostPlanted`/`Flagship`), `hectares`, `hectoliters` (not for subregions) or `lat`/`lon`.
- `unused`: an in-scope node in a country folder that no fact uses.

## 2. Check by reading (the script can't)

Read the country's files in `facts/<country>/` and check:

- **Scope.** If `docs/private/sden-exam.md` exists (private, never commit it), compare with its term list for the
  country: listed places/terms missing from the graph, and in-scope nodes the list doesn't name. The list names
  headline terms only (fendant is listed, chasselas is not, yet it is asked), so don't put supporting facts out of
  scope just because they're unlisted. Places shown only on the book's map: `in_scope: false`.
- **Explanations match their edge.** The explanation must state what the roles say, about the same place (e.g. a
  Weinviertel edge whose text is about Niederösterreich is wrong).
- **One fact, one edge.** Two edges with the same text → one edge with a list. A list of things that aren't true
  together → split.
- **Superlatives and rankings.** "Largest/second largest" claims that follow from `hectares` should not be stored.
- **Near-synonyms.** Factors that read as the same thing (heuvellandschap ~ glooiende hellingen) need `similar:`.
- **Dutch wording.** `name`, `article` (de/het/een) and, for places, `preposition` ("bij de Neusiedlersee") must read
  well inside a question.
- **Numbers.** `hectares`/`hectoliters` are one recent figure; flag figures that look inconsistent (children adding
  up to more than the parent).

## 3. Report, then fix with the maintainer

Write the findings as a numbered list, most important first, each with the file, the problem and the proposed fix.
Wait for the maintainer's numbered answers before editing.

Rules when fixing:
- Never invent facts or numbers (hectares, grapes, styles). Missing data is a question for the maintainer, with
  where in the book it is likely to be.
- Keys are permanent: fix display text via `name:`, never rename a key.
- Prefer `in_scope: false` over deleting, unless the maintainer says delete.
- Free text is Dutch and in our own words.
- After edits: `uv run python -m graph.review`, `uv run pytest -q`, `uv run python generate.py`.
