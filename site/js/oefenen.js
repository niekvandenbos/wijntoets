// Practice: pick countries, a region and/or topics, then answer questions one by one with immediate feedback.
// Smart picks the questions you need most (progress.priority), random picks any; both take `count` of the selection.
// Keys: A/B/C answer, → (or Enter on the button) goes to the next question. The filters are remembered.

import { EXAM_TERMS, country, loadQuestions, region, shuffle, uniqueSorted } from './questions.js';
import { el, feedbackFor, onKeys, reportButton, showQuestion } from './question-card.js';
import { known, priority, record, seen } from './progress.js';

const ALL = '';
const WHOLE_COUNTRY = '-';  // region filter value: questions about the country itself, not one of its regions
const FILTERS_KEY = 'wijntoets.filters';

const setup = document.getElementById('setup');
const form = document.getElementById('filters');
const countryList = document.getElementById('countries');
const termList = document.getElementById('terms');
const regionSelect = form.elements.region;
const skipKnown = form.elements.skipKnown;
const matchCount = document.getElementById('match-count');
const mistakesButton = document.getElementById('mistakes');
const session = document.getElementById('session');
const card = document.getElementById('card');
const status = document.getElementById('status');
const nextButton = document.getElementById('next');

let questions = [];
let round = [];       // the questions of this round, in order
let queue = [];       // what is left of the round
let wrong = [];       // answered wrong this round
let answers = [];     // {question, choice} of this round, for the review at the end
let score = { asked: 0, right: 0 };
let current = null;   // {pick} of the question on screen, null when none is open

const checked = (list) => new Set([...list.querySelectorAll('input:checked')].map((input) => input.value));
const unchecked = (list) => [...list.querySelectorAll('input:not(:checked)')].map((input) => input.value);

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

/** Checkboxes for [value, label] entries, checked unless listed in `off`. */
function fillChoices(list, entries, off = []) {
  list.replaceChildren(...entries.map(([value, label]) =>
    el('label', {}, el('input', { type: 'checkbox', value, checked: !off.includes(value) }), label)));
}

/** The region filter only applies when exactly one country is chosen. */
function fillRegions(wanted = regionSelect.value) {
  const countries = checked(countryList);
  const only = countries.size === 1 ? [...countries][0] : null;
  const inCountry = only ? questions.filter((q) => country(q) === only) : [];
  const counts = countBy(inCountry, (q) => region(q) || WHOLE_COUNTRY);
  const regions = uniqueSorted(inCountry.map(region).filter(Boolean));
  regionSelect.disabled = regions.length === 0;
  regionSelect.closest('label').hidden = regionSelect.disabled;  // only for one country
  regionSelect.replaceChildren(...[
    [ALL, only ? `Alle streken (${inCountry.length})` : 'Alle streken'],
    [WHOLE_COUNTRY, `Alleen vragen over het land zelf (${counts[WHOLE_COUNTRY] ?? 0})`],
    ...regions.map((r) => [r, `${r} (${counts[r]})`]),
  ].map(([value, label]) => el('option', { value }, label)));
  regionSelect.value = regions.includes(wanted) || (wanted === WHOLE_COUNTRY && !regionSelect.disabled) ? wanted : ALL;
}

function saveFilters() {
  const filters = { countriesOff: unchecked(countryList), termsOff: unchecked(termList),
    region: regionSelect.value, skipKnown: skipKnown.checked, count: form.elements.count.value };
  try {
    localStorage.setItem(FILTERS_KEY, JSON.stringify(filters));
  } catch {
    // storage full or disabled: filters only last this visit
  }
}

function savedFilters() {
  try {
    return JSON.parse(localStorage.getItem(FILTERS_KEY)) ?? {};
  } catch {
    return {};
  }
}

const wrongLastTime = () => questions.filter((q) => seen(q) && !known(q));

function update() {
  const n = matching().length;
  const take = Number(form.elements.count.value) || n;
  matchCount.textContent = n === 0 ? 'Geen vragen in deze selectie'
    : n <= take ? `${n === 1 ? '1 vraag' : `${n} vragen`} in deze selectie` : `${take} van ${n} vragen in deze selectie`;
  form.elements.smart.disabled = form.elements.random.disabled = n === 0;
  saveFilters();
  updateSummary();
}

function updateSummary() {
  const seenCount = questions.filter(seen).length;
  const mistakes = wrongLastTime().length;
  document.getElementById('sum-seen').textContent = `${seenCount} / ${questions.length}`;
  document.getElementById('sum-known').textContent = questions.filter(known).length;
  document.getElementById('sum-wrong').textContent = mistakes;
  document.getElementById('mistakes-text').textContent = mistakes
    ? `${mistakes === 1 ? '1 vraag' : `${mistakes} vragen`} die je de laatste keer fout had, uit alle landen en onderwerpen.`
    : 'Nog geen foute vragen. Doe eerst een ronde.';
  mistakesButton.disabled = mistakes === 0;
}

/** `count` questions of the selection: smart = highest priority first, random = any. Shown in random order. */
function pick(mode) {
  const list = matching();
  const take = Number(form.elements.count.value) || list.length;
  if (mode === 'random') return shuffle(list).slice(0, take);
  const now = Date.now();
  const ranked = list.map((q) => [priority(q, now), q]).sort((a, b) => b[0] - a[0]);
  return shuffle(ranked.slice(0, take).map(([, q]) => q));
}

function play(list) {
  round = list;
  queue = [...list];
  wrong = [];
  answers = [];
  score = { asked: 0, right: 0 };
  setup.hidden = true;
  session.hidden = false;
  next();
}

function next() {
  const question = queue.shift();
  if (!question) return finish();
  nextButton.hidden = true;
  const term = EXAM_TERMS[question.exam_term] ?? question.exam_term;
  // no country, region or topic before answering: they can give the answer away ("In welke regio ligt ...?")
  current = showQuestion(card, question, {
    onAnswer(choice) {
      record(question, choice.correct);
      answers.push({ question, choice });
      score.asked += 1;
      if (choice.correct) score.right += 1;
      else wrong.push(question);
      card.querySelector('.question-meta').textContent = `${question.topic} · ${term}`;
      updateStatus();
      nextButton.hidden = false;
      nextButton.textContent = queue.length ? 'Volgende vraag' : 'Afronden';
      nextButton.focus({ preventScroll: true });
    },
  });
  updateStatus();
}

function updateStatus() {
  status.textContent = `Vraag ${round.length - queue.length} van ${round.length} · ${score.right} goed`;
}

function finish() {
  current = null;
  nextButton.hidden = true;
  status.textContent = '';
  const percent = score.asked ? Math.round((100 * score.right) / score.asked) : 0;
  const button = (label, onclick, secondary = true) =>
    el('button', { className: secondary ? 'button secondary' : 'button', type: 'button', onclick }, label);
  card.replaceChildren(
    el('h2', {}, 'Klaar!'),
    el('p', {}, `Je had ${score.right} van de ${score.asked} vragen goed (${percent}%).`),
    el('p', { className: 'actions' },
      wrong.length ? button(`Herhaal foute vragen (${wrong.length})`, () => play(shuffle(wrong)), false) : '',
      button('Opnieuw', () => play(shuffle(round)), wrong.length > 0),
      button('Andere selectie', stop),
      el('a', { href: 'voortgang.html' }, 'Voortgang')),
    el('h3', {}, 'Alle vragen van deze ronde'),
    ...answers.map(({ question, choice }) => el('div', { className: choice.correct ? 'review right' : 'review' },
      el('p', { className: 'question-meta' }, question.topic),
      el('p', { className: 'question-text' }, question.question),
      el('p', {}, `Jouw antwoord: ${choice.text}`),
      ...feedbackFor(question, choice),
      reportButton(question))),
  );
  window.scrollTo(0, 0);
}

function stop() {
  current = null;
  session.hidden = true;
  setup.hidden = false;
  update();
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
  const saved = savedFilters();
  const counts = countBy(questions, country);
  fillChoices(countryList, uniqueSorted(Object.keys(counts)).map((c) => [c, `${c} (${counts[c]})`]), saved.countriesOff);
  const present = new Set(questions.map((q) => q.exam_term));
  fillChoices(termList, Object.entries(EXAM_TERMS).filter(([code]) => present.has(code)), saved.termsOff);
  skipKnown.checked = Boolean(saved.skipKnown);
  if (saved.count) form.elements.count.value = saved.count;
  fillRegions(saved.region ?? ALL);
  update();
}

form.addEventListener('click', (event) => {
  const button = event.target.closest('[data-select]');
  if (!button) return;
  const all = button.dataset.select === 'all';
  button.closest('fieldset').querySelectorAll('input[type=checkbox]').forEach((input) => { input.checked = all; });
  fillRegions();
  update();
});
countryList.addEventListener('change', () => fillRegions());
form.addEventListener('change', update);
form.addEventListener('submit', (event) => {
  event.preventDefault();
  play(pick(event.submitter?.name === 'random' ? 'random' : 'smart'));
});
nextButton.addEventListener('click', next);
mistakesButton.addEventListener('click', () => play(shuffle(wrongLastTime())));
document.getElementById('stop').addEventListener('click', stop);
onKeys({
  option: (index) => current?.pick(index),
  next: () => { if (!nextButton.hidden) next(); },
});

init();
