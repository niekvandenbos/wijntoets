// Practice: pick countries, a region and/or topics, then answer questions one by one with immediate feedback.
// Keys: A/B/C answer, → (or Enter on the button) goes to the next question.

import { EXAM_TERMS, country, loadQuestions, region, shuffle, uniqueSorted } from './questions.js';
import { el, onKeys, showQuestion } from './question-card.js';
import { known, record, reset, seen } from './progress.js';

const ALL = '';
const WHOLE_COUNTRY = '-';  // region filter value: questions about the country itself, not one of its regions

const form = document.getElementById('filters');
const countryList = document.getElementById('countries');
const termList = document.getElementById('terms');
const regionSelect = form.elements.region;
const skipKnown = form.elements.skipKnown;
const matchCount = document.getElementById('match-count');
const session = document.getElementById('session');
const card = document.getElementById('card');
const status = document.getElementById('status');
const nextButton = document.getElementById('next');

let questions = [];
let queue = [];
let score = { asked: 0, right: 0 };
let current = null;   // {pick} of the question on screen, null when none is open

const checked = (list) => new Set([...list.querySelectorAll('input:checked')].map((input) => input.value));

function matching() {
  const countries = checked(countryList);
  const terms = checked(termList);
  const wantRegion = regionSelect.disabled ? ALL : regionSelect.value;
  return questions.filter((q) =>
    countries.has(country(q))
    && terms.has(q.exam_term)
    && (wantRegion === ALL || region(q) === (wantRegion === WHOLE_COUNTRY ? '' : wantRegion))
    && !(skipKnown.checked && known(q)));
}

/** Checkboxes for [value, label] entries, all checked. */
function fillChoices(list, entries) {
  list.replaceChildren(...entries.map(([value, label]) =>
    el('label', { className: 'check' }, el('input', { type: 'checkbox', value, checked: true }), label)));
}

/** The region filter only applies when exactly one country is chosen. */
function fillRegions() {
  const countries = checked(countryList);
  const only = countries.size === 1 ? [...countries][0] : null;
  const regions = only ? uniqueSorted(questions.filter((q) => country(q) === only).map(region).filter(Boolean)) : [];
  regionSelect.disabled = regions.length === 0;
  const current = regionSelect.value;
  regionSelect.replaceChildren(...[[ALL, 'Alle streken'], [WHOLE_COUNTRY, 'Het land zelf'], ...regions.map((r) => [r, r])]
    .map(([value, label]) => el('option', { value }, label)));
  regionSelect.value = regions.includes(current) || current === WHOLE_COUNTRY ? current : ALL;
}

function updateCount() {
  const n = matching().length;
  matchCount.textContent = n === 1 ? '1 vraag' : `${n} vragen`;
  form.elements.start.disabled = n === 0;
}

/** New questions first, then ones answered wrong last time, then the rest; random within each group. */
function order(list) {
  const rank = (q) => (!seen(q) ? 0 : known(q) ? 2 : 1);
  return [0, 1, 2].flatMap((r) => shuffle(list.filter((q) => rank(q) === r)));
}

function start(event) {
  event.preventDefault();
  queue = order(matching());
  score = { asked: 0, right: 0 };
  form.hidden = true;
  session.hidden = false;
  next();
}

function next() {
  const question = queue.shift();
  if (!question) return finish();
  nextButton.hidden = true;
  current = showQuestion(card, question, {
    header: `${question.topic} · ${EXAM_TERMS[question.exam_term] ?? question.exam_term}`,
    onAnswer(choice) {
      record(question, choice.correct);
      score.asked += 1;
      if (choice.correct) score.right += 1;
      updateStatus();
      nextButton.hidden = false;
      nextButton.textContent = queue.length ? 'Volgende vraag' : 'Afronden';
      nextButton.focus({ preventScroll: true });
    },
  });
  updateStatus();
}

function updateStatus() {
  status.textContent = `${score.right} van ${score.asked} goed · nog ${queue.length} ${queue.length === 1 ? 'vraag' : 'vragen'}`;
}

function finish() {
  current = null;
  nextButton.hidden = true;
  const percent = score.asked ? Math.round((100 * score.right) / score.asked) : 0;
  card.replaceChildren(
    el('h2', {}, 'Klaar!'),
    el('p', {}, `Je had ${score.right} van de ${score.asked} vragen goed (${percent}%).`),
  );
  status.textContent = '';
}

function stop() {
  current = null;
  session.hidden = true;
  form.hidden = false;
  updateCount();
}

function countBy(list, key) {
  const counts = {};
  for (const item of list) counts[key(item)] = (counts[key(item)] ?? 0) + 1;
  return counts;
}

async function init() {
  try {
    questions = await loadQuestions();
  } catch (error) {
    matchCount.textContent = `De vragen konden niet worden geladen (${error.message}).`;
    return;
  }
  const counts = countBy(questions, country);
  fillChoices(countryList, uniqueSorted(Object.keys(counts)).map((c) => [c, `${c} (${counts[c]})`]));
  const present = new Set(questions.map((q) => q.exam_term));
  fillChoices(termList, Object.entries(EXAM_TERMS).filter(([code]) => present.has(code)));
  fillRegions();
  updateCount();
}

form.addEventListener('click', (event) => {
  const button = event.target.closest('[data-select]');
  if (!button) return;
  const all = button.dataset.select === 'all';
  button.closest('fieldset').querySelectorAll('input[type=checkbox]').forEach((input) => { input.checked = all; });
  fillRegions();
  updateCount();
});
countryList.addEventListener('change', fillRegions);
form.addEventListener('change', updateCount);
form.addEventListener('submit', start);
nextButton.addEventListener('click', next);
document.getElementById('stop').addEventListener('click', stop);
document.getElementById('reset').addEventListener('click', () => {
  if (confirm('Je voortgang in deze browser wissen?')) {
    reset();
    updateCount();
  }
});
onKeys({
  option: (index) => current?.pick(index),
  next: () => { if (!nextButton.hidden) next(); },
});

init();
