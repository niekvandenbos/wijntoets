// Practice: pick countries, a region and/or topics, then answer questions one by one with immediate feedback.
// Smart picks the questions you need most (progress.priority), random picks any; both take `count` of the selection.
// Keys: A/B/C answer, ← goes back through answered questions, → (or Enter on the button) forward. The filters are remembered.

import { EXAM_TERMS, country, loadQuestions, options, region, shuffle, spreadFamilies, uniqueSorted } from './questions.js';
import { el, onKeys, reviewCard, showQuestion } from './question-card.js';
import { known, record, seen, smartRound, synced } from './progress.js';
import { startRound } from './backend.js';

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
const previousButton = document.getElementById('previous');

let questions = [];
// The round being played, null before the first one:
// list: its questions in order; shown: {question, choices (display order), choice (null until answered), shownAt} so far;
// at: index in `shown` of the question on screen; logging: the backend round, null once finished.
let round = null;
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

/** `count` questions of the selection: smart = progress.smartRound, random = any. Shown in random order. */
function pick(mode) {
  const list = matching();
  const take = Number(form.elements.count.value) || list.length;
  if (mode === 'random') return shuffle(spreadFamilies(shuffle(list)).slice(0, take));
  return shuffle(smartRound(list, take));
}

/** What a round is about, for the log: the region or the one country chosen, else null (mixed). */
function roundTopic() {
  const countries = checked(countryList);
  if (countries.size !== 1) return null;
  return regionSelect.value && regionSelect.value !== WHOLE_COUNTRY ? regionSelect.value : [...countries][0];
}

function play(list, topic = roundTopic()) {
  round?.logging?.finish(false);
  round = { list, shown: [], at: 0, logging: startRound('oefenen', topic) };
  setup.hidden = true;
  session.hidden = false;
  advance();
}

/** The next question of the round, or the end screen when none is left. */
function advance() {
  const question = round.list[round.shown.length];
  if (!question) return finish();
  round.shown.push({ question, choices: options(question), choice: null, shownAt: Date.now() });
  round.at = round.shown.length - 1;
  render();
}

/** Shows shown[at]: open when not answered yet, else with its answer and explanation (going back is read-only). */
function render() {
  const entry = round.shown[round.at];
  const { question, choices } = entry;
  current = showQuestion(card, question, {
    choices,
    picked: entry.choice ? choices.indexOf(entry.choice) : null,
    onAnswer(choice) {
      entry.choice = choice;
      record(question, choice.correct);
      round.logging.answer(question, choice, Math.min(Date.now() - entry.shownAt, 3_600_000));
      showMeta(entry);
      updateNav();
      nextButton.focus({ preventScroll: true });
    },
  });
  if (entry.choice) showMeta(entry);
  updateNav();
}

// no country, region or topic before answering: they can give the answer away ("In welke regio ligt ...?")
function showMeta({ question }) {
  card.querySelector('.question-meta').textContent = `${question.topic} · ${EXAM_TERMS[question.exam_term] ?? question.exam_term}`;
}

const rightCount = () => round.shown.filter((entry) => entry.choice?.correct).length;

function updateNav() {
  const { list, shown, at } = round;
  previousButton.hidden = at === 0;
  nextButton.hidden = !shown[at].choice;
  nextButton.textContent = at < list.length - 1 ? 'Volgende vraag' : 'Afronden';
  status.textContent = `Vraag ${at + 1} van ${list.length} · ${rightCount()} goed`;
}

function forward() {
  if (nextButton.hidden) return;
  if (round.at < round.shown.length - 1) {
    round.at += 1;
    render();
  } else {
    advance();
  }
}

function back() {
  if (round.at === 0) return;
  round.at -= 1;
  render();
}

function finish() {
  current = null;
  round.logging.finish();
  round.logging = null;
  nextButton.hidden = previousButton.hidden = true;
  status.textContent = '';
  const { list, shown } = round;
  const right = rightCount();
  const wrong = shown.filter((entry) => !entry.choice.correct).map((entry) => entry.question);
  const percent = shown.length ? Math.round((100 * right) / shown.length) : 0;
  const button = (label, onclick, secondary = true) =>
    el('button', { className: secondary ? 'button secondary' : 'button', type: 'button', onclick }, label);
  card.replaceChildren(
    el('h2', {}, 'Klaar!'),
    el('p', {}, `Je had ${right} van de ${shown.length} vragen goed (${percent}%).`),
    el('p', { className: 'actions' },
      wrong.length ? button(`Herhaal foute vragen (${wrong.length})`, () => play(shuffle(wrong), null), false) : '',
      button('Opnieuw', () => play(shuffle(list), null), wrong.length > 0),
      button('Andere selectie', stop),
      el('a', { href: 'voortgang.html' }, 'Voortgang')),
    el('h3', {}, 'Alle vragen van deze ronde'),
    ...shown.map(({ question, choice }) => reviewCard(question, choice)),
  );
  window.scrollTo(0, 0);
}

function stop() {
  current = null;
  round?.logging?.finish(false);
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
  // a study page links here with ?land=: that country only, all its topics
  const land = new URLSearchParams(location.search).get('land');
  if (land in counts) Object.assign(saved, { countriesOff: Object.keys(counts).filter((c) => c !== land), termsOff: [], region: ALL });
  fillChoices(countryList, uniqueSorted(Object.keys(counts)).map((c) => [c, `${c} (${counts[c]})`]), saved.countriesOff);
  const present = new Set(questions.map((q) => q.exam_term));
  fillChoices(termList, Object.entries(EXAM_TERMS).filter(([code]) => present.has(code)), saved.termsOff);
  skipKnown.checked = Boolean(saved.skipKnown);
  if (saved.count) form.elements.count.value = saved.count;
  fillRegions(saved.region ?? ALL);
  update();
  if (await synced) update();  // the account's progress arrived: counts and smart picks change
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
nextButton.addEventListener('click', forward);
previousButton.addEventListener('click', back);
mistakesButton.addEventListener('click', () => play(shuffle(wrongLastTime()), null));
document.getElementById('stop').addEventListener('click', stop);
onKeys({
  option: (index) => current?.pick(index),
  previous: () => { if (current) back(); },
  next: () => { if (current) forward(); },
});

init();
