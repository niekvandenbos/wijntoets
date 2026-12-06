# Plan: wine, level and country questions

Facts the country ports stored but that give no question yet, and how to ask them. Order = exam value per effort.

## 1. Wines (WineContains, Production with `wine`, Maturation)

Most exam questions on France, Spain, Portugal and Italy are about a wine, not an area: "Van welke druiven wordt cava
gemaakt?", "Hoe wordt sherry gerijpt?", "Welke wijn is een vin doux naturel?".

- `wine-grapes` (WineContains, ask `grape`, form one/set): "Van welke druif wordt {wine} gemaakt?" / "Van welke
  druiven ...?". Wrong grapes: same rule as areas (placed ≥ 100 km away in another country), measured from the
  wine's area (`Wine.origin`).
- `wine-made` (Production with `wine`, ask `method`): "Hoe wordt {wine} gemaakt?" (cava: traditionele methode;
  prosecco: tankmethode). Pool: methods of the same kind.
- `wine-maturation` (Maturation, ask `method`/`vessel`): "Hoe rijpt {wine}?" (solera, botti, estufagem).
- `wine-area` (reverse, only when the wine has one origin): "Uit welk gebied komt {wine}?".
- `{style_wine}` falls back to the style's own name for styles without a colour (mousserend, versterkt), so
  Production questions on sparkling and fortified wine read right.

## 2. Levels per place (LevelOf)

- `level-of` (ask `level`): "Welke status heeft {area}?" (Rioja: DOCa; Constantia: Ward; Barolo: DOCG). Pool:
  levels of the same classification.
- `level-area` (reverse, form set): "Welke gebieden hebben de status DOCa?" when the facts list all of them.
- Order wording per scale: the classification gets the words of its scale from the facts that already exist (the
  level `definition`s), or one `scale` field on the classification Concept ("van droog naar zoet"). This is the one
  model change in this plan; it replaces "van laag naar hoog" for madeira types and port styles.
- Duplicate level names across classifications (Kabinett in Germany and Austria): the question text names the
  classification; the loader's duplicate-name review already flags them.

## 3. Country level

- `country-areas` (form set): "Welke gebieden liggen in Griekenland?" from `located_in`, wrong members from other
  countries of the same continent (exam Q49 style).
- `area-country`: "In welk land ligt Tokaj?" for exam-listed areas whose country isn't obvious from the name.
- Zones (Chile: Costa, Entre Cordilleras, Andes): ZoneMember edges get `zone` and `zone-members` questions like
  `located-in`/`contains-all`.
- Small countries ("ligging, omvang en productie"): needs hectares/hectoliters and a climate fact per country; a
  facts task first (POC has none), then the existing `largest` and climate templates cover it.

## 4. Smaller items

- `contains-all` when every child holds the region's name (Rioja Alta/Alavesa/Oriental): ask with the part after the
  region name ("Alta, Alavesa en Oriental"), wrong sets from other regions' parts.
- Claims on a grape (`subject` is a Grape): "Welke druif staat bekend om ...?".
- Synonyms whose `where` points into another country folder (treixadura): allowed once both folders exist; the
  loader already resolves keys across folders.
- zinfandel / primitivo: one node `primitivo` with a synonym `zinfandel` (where: usa), like morillon.
- Statements need three facts per area; small areas with two facts get none. Fine as is.

## Order of work

1 (wines) and 2 (LevelOf + scale wording) first: most exam questions, no new facts needed. Then 3, after the
France port lands. 4 as they come up.
