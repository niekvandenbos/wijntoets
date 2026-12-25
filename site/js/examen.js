// Oefenexamen (practice exam): the theory part of the real exam (54 questions, 3 options each, 60% to pass), without feedback
// until the end; answers can be changed until handed in. Keys: A/B/C answer, ← and → move between questions;
// the numbered overview jumps to any question.
// Questions are drawn per part of the SDEN toetsmatrijs; the 6 tasting questions are left out.

import { EXAM_TERMS, country, loadQuestions, options, shuffle, subject } from './questions.js';
import { el, onKeys, reviewCard, showQuestion } from './question-card.js';
import { record } from './progress.js';
import { startRound } from './backend.js';

const PASS_RATE = 0.6;
const MINUTES = 68;  // the real exam gives 75 minutes for 60 questions
const LOW_TIME = 5 * 60_000;  // the timer turns red from here

// [label, number of questions, which questions count] per part of the toetsmatrijs.
// Parts with too few questions in the bank are topped up with other country questions.
const COUNTRY_GROUPS = [
  ['Frankrijk', 10, ['Frankrijk']],
  ['Italië', 5, ['Italië']],
  ['Spanje en Portugal', 6, ['Spanje', 'Portugal']],
  ['Duitsland en Oostenrijk', 6, ['Duitsland', 'Oostenrijk']],
  ['Verenigde Staten', 3, ['Verenigde Staten']],
  ['Zuid-Amerika', 3, ['Argentinië', 'Brazilië', 'Chili', 'Uruguay']],
  ['Zuid-Afrika', 2, ['Zuid-Afrika']],
  ['Australië, Nieuw-Zeeland en Azië', 1, ['Australië', 'Nieuw-Zeeland', 'China']],
];
const GRAPE_KINDS = new Set(['grape-set', 'grape-set-all', 'grape-area', 'pair-grape', 'most-planted']);
const OTHER_EUROPE = ['Overig Europa', 2];
const TERM_COUNTS = { '1.3': 2, '2a.3': 2, '2b.3': 2, '2c.3': 2, '3a.3': 2, '3b.3': 2, '5a.3': 2, '5b.3': 1, '6b.3': 1 };
const TOP_UP = 'Extra wijnlanden (andere onderwerpen hebben nog te weinig vragen)';

const intro = document.getElementById('intro');
const exam = document.getElementById('exam');
const card = document.getElementById('card');
const status = document.getElementById('status');
const timer = document.getElementById('timer');
const nextButton = document.getElementById('next');
const previousButton = document.getElementById('previous');
const results = document.getElementById('results');
const startButton = document.getElementById('start');
const overview = document.getElementById('overview');

let questions = [];
let paper = [];      // [{question, part, choices (display order), picked (index), choice}]
let current = 0;
let deadline = 0;
let tick = 0;
let onScreen = null;   // {pick} of the question shown, null outside the exam
let logging = null;    // backend round; answers go in when the exam is handed in (they can change until then)

/** The parts of the exam as [label, count, predicate], following the toetsmatrijs. */
function parts() {
  const isCountry = (q) => q.exam_term === '4.3';
  const grouped = new Set(COUNTRY_GROUPS.flatMap(([, , countries]) => countries));
  return [
    ...Object.entries(TERM_COUNTS).map(([term, n]) => [EXAM_TERMS[term], n, (q) => q.exam_term === term]),
    ...COUNTRY_GROUPS.map(([label, n, countries]) => [label, n, (q) => isCountry(q) && countries.includes(country(q))]),
    [...OTHER_EUROPE, (q) => isCountry(q) && !grouped.has(country(q))],
  ];
}

function draw() {
  // one question per subject, and per text: some kinds share one wording ("Welke combinatie van gebied en druif klopt?")
  const used = new Set();
  const take = (candidates, n, part) => {
    const picked = [];
    const kinds = new Map();
    const shuffled = shuffle(candidates);
    // first at most a third of a part per sort of question (France is mostly grape facts), then whatever is left
    for (const cap of [Math.ceil(n / 3), n]) {
      for (const question of shuffled) {
        if (picked.length === n) break;
        const sort = GRAPE_KINDS.has(question.kind) ? 'grapes' : question.kind;
        if ((kinds.get(sort) ?? 0) >= cap) continue;
        if (used.has(question.question) || used.has(subject(question.id))) continue;
        used.add(question.question).add(subject(question.id));
        kinds.set(sort, (kinds.get(sort) ?? 0) + 1);
        picked.push({ question, part, choices: options(question), picked: null, choice: null });
      }
    }
    return picked;
  };

  const drawn = [];
  let missing = 0;
  for (const [label, n, belongs] of parts()) {
    const picked = take(questions.filter(belongs), n, label);
    missing += n - picked.length;
    drawn.push(...picked);
  }
  // the bank has no questions yet for some parts (vineyard work, tasting, serving): fill up with country questions
  drawn.push(...take(questions.filter((q) => q.exam_term === '4.3'), missing, TOP_UP));
  return shuffle(drawn);
}

function start() {
  paper = draw();
  logging = startRound('examen', null, { sendOnLeave: false });
  current = 0;
  deadline = Date.now() + MINUTES * 60_000;
  tick = setInterval(updateTimer, 1000);
  updateTimer();
  intro.hidden = true;
  results.hidden = true;
  document.getElementById('overview-box').open = matchMedia('(min-width: 768px)').matches;  // folded on phones
  exam.hidden = false;
  show();
}

function show() {
  const entry = paper[current];
  previousButton.disabled = current === 0;
  nextButton.textContent = current === paper.length - 1 ? 'Inleveren' : 'Volgende vraag';
  updateStatus();
  showOverview();
  onScreen = showQuestion(card, entry.question, {
    choices: entry.choices,
    picked: entry.picked,
    feedback: false,
    onAnswer(choice) {
      entry.picked = entry.choices.indexOf(choice);
      entry.choice = choice;
      updateStatus();
      showOverview();
    },
  });
}

function updateStatus() {
  status.textContent = `Vraag ${current + 1} van ${paper.length} · ${paper.filter((e) => e.choice).length} beantwoord`;
}

/** A numbered button per question: answered ones filled, the current one outlined; click to jump. */
function showOverview() {
  overview.replaceChildren(...paper.map((entry, i) => el('button', {
    type: 'button',
    className: `${entry.choice ? 'answered' : ''} ${i === current ? 'current' : ''}`.trim(),
    title: entry.choice ? `Vraag ${i + 1}: beantwoord` : `Vraag ${i + 1}: open`,
    onclick: () => go(i),
  }, String(i + 1))));
}

function go(index) {
  if (index < 0 || index >= paper.length) return;
  current = index;
  show();
}

function move(step) {
  go(current + step);
}

function next() {
  if (current < paper.length - 1) return move(1);
  const open = paper.filter((entry) => !entry.choice).length;
  if (!open || confirm(`Je hebt ${open} ${open === 1 ? 'vraag' : 'vragen'} nog niet beantwoord. Toch inleveren?`)) finish();
}

function updateTimer() {
  const left = Math.max(0, deadline - Date.now());
  const minutes = Math.floor(left / 60_000);
  const seconds = Math.floor((left % 60_000) / 1000);
  timer.textContent = `${minutes}:${String(seconds).padStart(2, '0')}`;
  timer.classList.toggle('low', left <= LOW_TIME);
  if (left === 0) finish(true);
}

function finish(timedOut = false) {
  clearInterval(tick);
  onScreen = null;
  exam.hidden = true;
  const answered = paper.filter((entry) => entry.choice);
  answered.forEach((entry) => record(entry.question, entry.choice.correct));
  answered.forEach((entry) => logging.answer(entry.question, entry.choice));
  logging.finish();

  const right = paper.filter((entry) => entry.choice?.correct).length;
  const needed = Math.ceil(PASS_RATE * paper.length);
  const passed = right >= needed;
  const wrong = paper.filter((entry) => !entry.choice?.correct);

  results.replaceChildren(
    el('h2', {}, passed ? 'Geslaagd!' : 'Nog niet geslaagd'),
    el('p', { className: 'score' }, `${right} van de ${paper.length} goed. Nodig om te slagen: ${needed}.`),
    el('p', {}, [timedOut ? 'De tijd was om.' : '',
      answered.length < paper.length ? `Niet beantwoord: ${paper.length - answered.length}.` : ''].filter(Boolean).join(' ')),
    partTable(),
    wrong.length ? el('h3', {}, 'Je fouten') : '',
    ...wrong.map(({ question, choice }) => reviewCard(question, choice)),
    el('p', {}, el('button', { className: 'button', type: 'button', onclick: start }, 'Nieuw oefenexamen')),
  );
  results.hidden = false;
  window.scrollTo(0, 0);
}

/** Score per part of the exam, in the order of the toetsmatrijs; the top-up last. */
function partTable() {
  const rows = [...parts().map(([label]) => label), TOP_UP].map((part) => {
    const inPart = paper.filter((entry) => entry.part === part);
    return [part, inPart.filter((entry) => entry.choice?.correct).length, inPart.length];
  }).filter(([, , total]) => total > 0);
  return el('table', { className: 'parts' },
    el('thead', {}, el('tr', {}, el('th', {}, 'Onderwerp'), el('th', {}, 'Goed'))),
    el('tbody', {}, ...rows.map(([part, right, total]) =>
      el('tr', {}, el('td', {}, part), el('td', {}, `${right} / ${total}`)))));
}

async function init() {
  try {
    questions = await loadQuestions();
  } catch (error) {
    startButton.replaceWith(el('p', {}, `De vragen konden niet worden geladen (${error.message}).`));
    return;
  }
  startButton.disabled = false;
}

startButton.addEventListener('click', start);
// leaving mid-exam (reload, back, a menu link) would lose the answers
addEventListener('beforeunload', (event) => { if (onScreen) event.preventDefault(); });
nextButton.addEventListener('click', next);
previousButton.addEventListener('click', () => move(-1));
onKeys({
  option: (index) => onScreen?.pick(index),
  previous: () => onScreen && move(-1),
  next: () => onScreen && move(1),
});
init();
