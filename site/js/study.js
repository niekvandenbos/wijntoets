// Study pages: adds a "Meld een fout" button to every fact, definition and example question (pages.py marks them
// with data-report = question|node|edge and data-id).

import { reportButton } from './question-card.js';

document.querySelectorAll('[data-report]').forEach((item) => {
  const { report, id, version } = item.dataset;
  item.append(reportButton({ id, version }, report));
});
