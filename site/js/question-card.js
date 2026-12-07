// Renders one question with its 3 options (A, B, C).

import { options } from './questions.js';

const LETTERS = ['A', 'B', 'C'];

/**
 * Shows `question` in `container`. onAnswer(correct) runs once, when an option is picked.
 * feedback: true marks right and wrong at once and shows the explanations (practice);
 * false only marks the pick (exam).
 */
export function showQuestion(container, question, { onAnswer, feedback = true, header = '' }) {
  const choices = options(question);
  container.replaceChildren(
    el('p', { className: 'question-meta' }, header),
    el('h2', { className: 'question-text' }, question.question),
    el('ol', { className: 'options' }, ...choices.map((choice, i) =>
      el('li', {}, el('button', { className: 'option', type: 'button', dataset: { index: i } },
        el('span', { className: 'letter' }, LETTERS[i]), el('span', {}, choice.text))))),
    el('div', { className: 'feedback', hidden: true }),
  );
  const buttons = [...container.querySelectorAll('.option')];
  buttons[0].focus({ preventScroll: true });

  container.querySelector('.options').addEventListener('click', (event) => {
    const button = event.target.closest('.option');
    if (!button || button.disabled) return;
    const choice = choices[button.dataset.index];
    buttons.forEach((b) => { b.disabled = true; });
    button.classList.add('picked');
    if (feedback) {
      buttons.forEach((b, i) => b.classList.toggle('correct', choices[i].correct));
      if (!choice.correct) button.classList.add('wrong');
      showFeedback(container.querySelector('.feedback'), question, choice);
    }
    onAnswer(choice.correct, choice);
  });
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

function showFeedback(box, question, choice) {
  box.replaceChildren(...feedbackFor(question, choice));
  box.hidden = false;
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
