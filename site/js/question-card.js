// Renders one question with its 3 options (A, B, C), and the keyboard shortcuts for them.

import { options } from './questions.js';

const LETTERS = ['A', 'B', 'C'];
const KEY_TO_OPTION = { a: 0, b: 1, c: 2, 1: 0, 2: 1, 3: 2 };

/**
 * Shows `question` in `container` and returns {pick(index)} for keyboard use.
 * choices: the options in display order (pass the same array again to show a question the same way twice).
 * picked: index of an option chosen earlier, shown as picked.
 * feedback true (practice): the first pick is final and right/wrong plus the explanations show at once.
 * feedback false (exam): the pick can be changed until the exam is handed in.
 * onAnswer(choice) runs on every pick.
 */
export function showQuestion(container, question, { choices = options(question), picked = null, feedback = true, header = '', onAnswer }) {
  container.replaceChildren(
    el('p', { className: 'question-meta' }, header),
    el('h2', { className: 'question-text' }, question.question),
    el('ol', { className: 'options' }, ...choices.map((choice, i) =>
      el('li', {}, el('button', { className: 'option', type: 'button', dataset: { index: i } },
        el('span', { className: 'letter' }, LETTERS[i]), el('span', {}, choice.text))))),
    el('div', { className: 'feedback', hidden: true }),
  );
  const buttons = [...container.querySelectorAll('.option')];
  const box = container.querySelector('.feedback');

  function mark(index) {
    buttons.forEach((b, i) => b.classList.toggle('picked', i === index));
    if (!feedback) return;
    buttons.forEach((b, i) => {
      b.disabled = true;
      b.classList.toggle('correct', choices[i].correct);
      b.classList.toggle('wrong', i === index && !choices[i].correct);
    });
    box.replaceChildren(...feedbackFor(question, choices[index]));
    box.hidden = false;
  }

  function pick(index) {
    if (!(index in choices) || buttons[index].disabled) return;
    mark(index);
    onAnswer(choices[index]);
  }

  container.querySelector('.options').addEventListener('click', (event) => {
    const button = event.target.closest('.option');
    if (button) pick(Number(button.dataset.index));
  });
  if (picked != null) mark(picked);
  return { pick };
}

/** Right or wrong, why the picked wrong option is wrong, and the explanation of the answer. */
export function feedbackFor(question, choice) {
  return [
    el('p', { className: choice.correct ? 'verdict right' : 'verdict wrong' },
      choice.correct ? 'Goed!' : `Fout. Het juiste antwoord is: ${question.answer}.`),
    choice.explanation ? el('p', {}, choice.explanation) : '',
    question.explanation ? el('p', {}, question.explanation) : '',
  ];
}

/**
 * Calls handlers.option(index) for A/B/C (or 1/2/3) and handlers.previous/next for the arrow keys.
 * Keys typed into a form field or with a modifier are left alone.
 */
export function onKeys(handlers) {
  document.addEventListener('keydown', (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.target.closest?.('input, select, textarea')) return;
    const key = event.key.toLowerCase();
    if (key in KEY_TO_OPTION) handlers.option?.(KEY_TO_OPTION[key]);
    else if (key === 'arrowleft') handlers.previous?.();
    else if (key === 'arrowright') handlers.next?.();
    else return;
    event.preventDefault();
  });
}

/** Small DOM helper: el('p', {className: 'x'}, 'text', childNode). Text is never parsed as HTML. */
export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  const { dataset, ...rest } = props;
  Object.assign(node, rest);
  Object.assign(node.dataset, dataset);
  node.append(...children.filter((c) => c !== '' && c != null));
  return node;
}
