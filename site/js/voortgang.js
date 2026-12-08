// Progress page: per country and per topic, how many questions you have seen and how many you know.

import { EXAM_TERMS, country, loadQuestions, uniqueSorted } from './questions.js';
import { el } from './question-card.js';
import { known, reset, seen } from './progress.js';

const box = document.getElementById('progress');

/** One table: a row per group with seen, known and a bar of the known share. */
function table(title, groups) {
  return el('section', {},
    el('h2', {}, title),
    el('table', { className: 'progress-table' },
      el('thead', {}, el('tr', {}, el('th', {}, ''), el('th', {}, 'Gezien'), el('th', {}, 'Gekend'), el('th', {}, ''))),
      el('tbody', {}, ...groups.map(([label, list]) => {
        const knownCount = list.filter(known).length;
        const percent = Math.round((100 * knownCount) / list.length);
        return el('tr', {},
          el('td', {}, label),
          el('td', {}, `${list.filter(seen).length} / ${list.length}`),
          el('td', {}, `${knownCount}`),
          el('td', { className: 'bar-cell' }, el('progress', { max: 100, value: percent, title: `${percent}% gekend` })));
      }))));
}

function groupBy(list, key) {
  const groups = new Map();
  for (const item of list) groups.set(key(item), [...(groups.get(key(item)) ?? []), item]);
  return groups;
}

let questions = [];

async function init() {
  try {
    questions = await loadQuestions();
  } catch (error) {
    box.textContent = `De vragen konden niet worden geladen (${error.message}).`;
    return;
  }
  render();
}

function render() {
  const byCountry = groupBy(questions, country);
  const byTerm = groupBy(questions, (q) => q.exam_term);
  box.replaceChildren(
    table('Totaal', [['Alle vragen', questions]]),
    table('Per land', uniqueSorted(byCountry.keys()).map((c) => [c, byCountry.get(c)])),
    table('Per onderwerp', Object.keys(EXAM_TERMS).filter((t) => byTerm.has(t)).map((t) => [EXAM_TERMS[t], byTerm.get(t)])),
  );
}

document.getElementById('reset').addEventListener('click', () => {
  if (!confirm('Je voortgang in deze browser wissen? Dit kan niet ongedaan worden gemaakt.')) return;
  reset();
  document.getElementById('notice').textContent = 'Je voortgang is gewist.';
  if (questions.length) render();
});

init();
