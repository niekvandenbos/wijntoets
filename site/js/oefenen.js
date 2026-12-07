// Practice: pick a country, region and/or topic, then answer questions one by one with immediate feedback.

import { EXAM_TERMS, country, loadQuestions, region, shuffle, uniqueSorted } from './questions.js';
import { el, showQuestion } from './question-card.js';
import { known, record, reset, seen } from './progress.js';

const ALL = '';
const WHOLE_COUNTRY = '-';  // region filter value: questions about the country itself, not one of its regions

const form = document.getElementById('filters');
const countrySelect = form.elements.country;
const regionSelect = form.elements.region;
const termSelect = form.elements.term;
const skipKnown = form.elements.skipKnown;
const matchCount = document.getElementById('match-count');
const session = document.getElementById('session');
const card = document.getElementById('card');
const status = document.getElementById('status');
const nextButton = document.getElementById('next');

let questions = [];
let queue = [];
let score = { asked: 0, right: 0 };

function matching() {
  const wantCountry = countrySelect.value;
  const wantRegion = regionSelect.value;
  const wantTerm = termSelect.value;
  return questions.filter((q) =>
    (wantCountry === ALL || country(q) === wantCountry)
    && (wantRegion === ALL || region(q) === (wantRegion === WHOLE_COUNTRY ? '' : wantRegion))
    && (wantTerm === ALL || q.exam_term === wantTerm)
    && !(skipKnown.checked && known(q)));
}

function setOptions(select, entries) {
  const current = select.value;
  select.replaceChildren(...entries.map(([value, label]) => el('option', { value }, label)));
  select.value = entries.some(([value]) => value === current) ? current : ALL;
}

function fillCountries() {
  const counts = countBy(questions, country);
  setOptions(countrySelect, [[ALL, 'Alle landen'],
    ...uniqueSorted(Object.keys(counts)).map((c) => [c, `${c} (${counts[c]})`])]);
}

function fillRegions() {
  const inCountry = questions.filter((q) => country(q) === countrySelect.value);
  const regions = uniqueSorted(inCountry.map(region).filter(Boolean));
  regionSelect.disabled = regions.length === 0;
  setOptions(regionSelect, [[ALL, 'Alle streken'], [WHOLE_COUNTRY, 'Het land zelf'], ...regions.map((r) => [r, r])]);
}

function fillTerms() {
  const present = new Set(questions.map((q) => q.exam_term));
  setOptions(termSelect, [[ALL, 'Alle onderwerpen'],
    ...Object.entries(EXAM_TERMS).filter(([code]) => present.has(code))]);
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
  showQuestion(card, question, {
    header: `${question.topic} · ${EXAM_TERMS[question.exam_term] ?? question.exam_term}`,
    onAnswer(correct) {
      record(question, correct);
      score.asked += 1;
      if (correct) score.right += 1;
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
  nextButton.hidden = true;
  const percent = score.asked ? Math.round((100 * score.right) / score.asked) : 0;
  card.replaceChildren(
    el('h2', {}, 'Klaar!'),
    el('p', {}, `Je had ${score.right} van de ${score.asked} vragen goed (${percent}%).`),
  );
  status.textContent = '';
}

function stop() {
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
  fillCountries();
  fillRegions();
  fillTerms();
  updateCount();
}

countrySelect.addEventListener('change', fillRegions);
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

init();
