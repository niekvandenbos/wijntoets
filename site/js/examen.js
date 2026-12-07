// Oefenexamen (practice exam): the theory part of the real exam (54 questions, 3 options each, 60% to pass), without feedback
// until the end; answers can be changed until handed in. Keys: A/B/C answer, ← and → move between questions.
// Questions are drawn per part of the SDEN toetsmatrijs; the 6 tasting questions are left out.

import { EXAM_TERMS, country, loadQuestions, options, shuffle } from './questions.js';
import { el, feedbackFor, onKeys, showQuestion } from './question-card.js';
import { record } from './progress.js';

const PASS_RATE = 0.6;
const MINUTES = 68;  // the real exam gives 75 minutes for 60 questions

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
const OTHER_EUROPE = ['Overig Europa', 2];
const TERM_COUNTS = { '1.3': 2, '2a.3': 2, '2b.3': 2, '2c.3': 2, '3a.3': 2, '3b.3': 2, '5a.3': 2, '5b.3': 1, '6b.3': 1 };

const intro = document.getElementById('intro');
const exam = document.getElementById('exam');
const card = document.getElementById('card');
const status = document.getElementById('status');
const timer = document.getElementById('timer');
const nextButton = document.getElementById('next');
const previousButton = document.getElementById('previous');
const results = document.getElementById('results');
const startButton = document.getElementById('start');

let questions = [];
let paper = [];      // [{question, part, choices (display order), picked (index), choice}]
let current = 0;
let deadline = 0;
let tick = 0;
let onScreen = null;   // {pick} of the question shown, null outside the exam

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
  // by text, not by id: some kinds share one wording ("Welke combinatie van gebied en druif klopt?")
  const used = new Set();
  const take = (candidates, n, part) => {
    const picked = [];
    for (const question of shuffle(candidates)) {
      if (picked.length === n) break;
      if (used.has(question.question)) continue;
      used.add(question.question);
      picked.push({ question, part, choices: options(question), picked: null, choice: null });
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
  drawn.push(...take(questions.filter((q) => q.exam_term === '4.3'), missing, 'Aanvulling: wijnlanden'));
  return shuffle(drawn);
}

function start() {
  paper = draw();
  current = 0;
  deadline = Date.now() + MINUTES * 60_000;
  tick = setInterval(updateTimer, 1000);
  updateTimer();
  intro.hidden = true;
  results.hidden = true;
  exam.hidden = false;
  show();
}

function show() {
  const entry = paper[current];
  previousButton.disabled = current === 0;
  nextButton.textContent = current === paper.length - 1 ? 'Inleveren' : 'Volgende vraag';
  updateStatus();
  onScreen = showQuestion(card, entry.question, {
    choices: entry.choices,
    picked: entry.picked,
    feedback: false,
    onAnswer(choice) {
      entry.picked = entry.choices.indexOf(choice);
      entry.choice = choice;
      updateStatus();
    },
  });
}

function updateStatus() {
  status.textContent = `Vraag ${current + 1} van ${paper.length} · ${paper.filter((e) => e.choice).length} beantwoord`;
}

function move(step) {
  const target = current + step;
  if (target < 0 || target >= paper.length) return;
  current = target;
  show();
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
  if (left === 0) finish();
}

function finish() {
  clearInterval(tick);
  onScreen = null;
  exam.hidden = true;
  const answered = paper.filter((entry) => entry.choice);
  answered.forEach((entry) => record(entry.question, entry.choice.correct));

  const right = paper.filter((entry) => entry.choice?.correct).length;
  const needed = Math.ceil(PASS_RATE * paper.length);
  const passed = right >= needed;
  const wrong = paper.filter((entry) => !entry.choice?.correct);

  results.replaceChildren(
    el('h2', {}, passed ? 'Geslaagd!' : 'Nog niet geslaagd'),
    el('p', { className: 'score' }, `${right} van de ${paper.length} goed. Nodig om te slagen: ${needed}.`),
    answered.length < paper.length ? el('p', {}, `De tijd was om: ${paper.length - answered.length} vragen niet beantwoord.`) : '',
    partTable(),
    wrong.length ? el('h3', {}, 'Je fouten') : '',
    ...wrong.map(({ question, choice }) => el('div', { className: 'review' },
      el('p', { className: 'question-meta' }, question.topic),
      el('p', { className: 'question-text' }, question.question),
      ...(choice ? feedbackFor(question, choice) : [el('p', { className: 'verdict wrong' }, `Niet beantwoord. Het juiste antwoord is: ${question.answer}.`)]))),
    el('p', {}, el('button', { className: 'button', type: 'button', onclick: start }, 'Nieuw oefenexamen')),
  );
  results.hidden = false;
  window.scrollTo(0, 0);
}

/** Score per part of the exam. */
function partTable() {
  const byPart = new Map();
  for (const { part, choice } of paper) {
    const row = byPart.get(part) ?? { right: 0, total: 0 };
    row.total += 1;
    if (choice?.correct) row.right += 1;
    byPart.set(part, row);
  }
  return el('table', { className: 'parts' },
    el('thead', {}, el('tr', {}, el('th', {}, 'Onderdeel'), el('th', {}, 'Goed'))),
    el('tbody', {}, ...[...byPart].map(([part, { right, total }]) =>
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
nextButton.addEventListener('click', next);
previousButton.addEventListener('click', () => move(-1));
onKeys({
  option: (index) => onScreen?.pick(index),
  previous: () => onScreen && move(-1),
  next: () => onScreen && move(1),
});
init();
