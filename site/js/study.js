// Study pages: every ⋯ (details.more, made by pages.py) opens a popup with the graph link and, here, a
// "Meld een fout" button and a close button. pages.py marks facts, definitions and examples with
// data-report = question|node|edge and data-id.

import { reportButton, el } from './question-card.js';

document.querySelectorAll('[data-report]').forEach((item) => {
  const { report, id, version } = item.dataset;
  const popup = item.querySelector(':scope > .more > .popup');
  (popup ?? item).append(reportButton({ id, version }, report));
});

const panels = [...document.querySelectorAll('details.more')];
panels.forEach((panel) => {
  const popup = panel.querySelector('.popup');
  popup.prepend(el('button', { className: 'more-close', type: 'button', ariaLabel: 'Sluiten', onclick: () => { panel.open = false; } }, '×'));
  panel.addEventListener('toggle', () => {
    if (!panel.open) return;
    panels.filter((other) => other !== panel).forEach((other) => { other.open = false; });
    // shift left as far as it sticks out; not innerWidth, which phones widen to fit the overflow
    popup.style.left = '0px';
    popup.style.left = `${Math.min(0, document.documentElement.clientWidth - 8 - popup.getBoundingClientRect().right)}px`;
  });
});
// click outside the open popup or Escape closes it; composedPath, because a clicked button may already be replaced
document.addEventListener('click', (event) => panels.forEach((panel) => { if (!event.composedPath().includes(panel)) panel.open = false; }));
document.addEventListener('keydown', (event) => { if (event.key === 'Escape') panels.forEach((panel) => { panel.open = false; }); });
