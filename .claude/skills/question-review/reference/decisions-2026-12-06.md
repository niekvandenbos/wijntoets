# Maintainer decisions on the first full review (Austria, 6 Dec 2026)

Answers to proposed fixes. Follow them in later reviews; don't propose the rejected ones again.

- **No new metadata fields to patch question problems** (e.g. `complete: true` on a fact). Fix the generation rule
  instead: "more and more information" in the facts is the wrong direction.
- **Unstated is not false.** A value the facts don't link to an area may still be true there; never make it the NOT
  answer or a wrong row unless the facts clearly place it elsewhere. Big regions (Burgenland: soils "lopen sterk
  uiteen") are never complete, so soil NOT questions, all-wrong soil sets and wrong soil rows use subregions only.
- **Grapes of the whole country** (zweigelt, most planted red of Austria) are never a wrong answer for one of its
  areas. This holds for grapes only: "Austria makes red" doesn't make red typical for Niederösterreich.
- **Löss and leem are not `similar`.** "Kremstal – leem" stays a possible wrong row; it's a known content gap.
- **Too easy is fine** when the wrong options are simply weaker (a foreign grape in a wrong set). Only flag R5 when the
  question frame makes the answer obvious (a "within X" question offering places outside X).
- **Size:** asking for the largest subregion is fine; second or third largest, or ordering by size, is too detailed.
- **North/south:** only with a significant difference between the options; when unsure, skip the question.
- **A name that contains its region** (Südsteiermark in the Steiermark) gives the answer away: never the answer of a
  "which region / which area" question. As a wrong option it's fine.
- **Several causes:** the wrong options hold as many causes as the answer, and no cause in two wrong options.
- **Kabinett:** whether it ranks above or below Qualitätswein is unclear, so it has no rank (no order questions on it).
- **Content:** volcanic soil removed from Südsteiermark. The Neusiedlersee facts don't mention red wine or other grapes,
  but those can still be made or grown there: don't be strict about absent styles and grapes in small areas.
- **Direction questions** also need the options to be roughly in line: more north-south than east-west between them,
  so a far-away place that is only slightly further north is never the trap.
- **Everything in the graph is from the book**; what the book doesn't mention is unknown, not false. Wrong soils in
  sets and table rows therefore also come from far away (≥ 100 km), like NOT answers (gneis/graniet next to the
  Kamptal are out).
