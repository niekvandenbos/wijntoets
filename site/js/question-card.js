// Renders one question with its 3 options (A, B, C), and the keyboard shortcuts for them.

import { options } from './questions.js';
import { enabled, report, reportError } from './backend.js';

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
    buttons.forEach((b, i) => {
      b.classList.toggle('picked', i === index);
      b.setAttribute('aria-pressed', String(i === index));
    });
    if (!feedback) return;
    buttons.forEach((b, i) => {
      b.disabled = true;
      b.classList.toggle('correct', choices[i].correct);
      b.classList.toggle('wrong', i === index && !choices[i].correct);
    });
    box.replaceChildren(...feedbackFor(question, choices[index]), reportButton(question));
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
      choice.correct ? 'Goed!' : `Fout. Het juiste antwoord is: ${sentence(question.answer)}`),
    choice.explanation ? el('p', {}, choice.explanation) : '',
    question.explanation ? el('p', {}, question.explanation) : '',
  ];
}

/** A question on the results screen: the answer given (choice null: none), right or wrong and why, and "Meld een fout". */
export function reviewCard(question, choice) {
  return el('div', { className: choice?.correct ? 'review right' : 'review' },
    el('p', { className: 'question-meta' }, question.topic),
    el('p', { className: 'question-text' }, question.question),
    ...(choice ? [el('p', {}, `Jouw antwoord: ${choice.text}`), ...feedbackFor(question, choice)]
      : [el('p', { className: 'verdict wrong' }, `Niet beantwoord. Het juiste antwoord is: ${sentence(question.answer)}`),
        question.explanation ? el('p', {}, question.explanation) : '']),
    reportButton(question));
}

/** Ends text with a full stop unless it already ends with a punctuation mark. */
export function sentence(text) {
  return /[.!?]$/.test(text) ? text : `${text}.`;
}

/** "Meld een fout": a small form that stores the report with the target's id (and for a question its version);
 * `target` is a question, or {id} with type 'node' or 'edge' (backend.report). */
export function reportButton(target, type = 'question') {
  const githubLink = () => el('a', { href: 'https://github.com/niekvandenbos/wijntoets/issues' }, 'GitHub');
  const row = el('div', { className: 'report-row' });
  const button = el('button', { className: 'link report', type: 'button', dataset: { id: target.id } }, 'Meld een fout');
  button.onclick = () => {
    if (!enabled) {
      row.replaceChildren(el('span', { className: 'report-note' }, 'Melden kan hier niet. Meld de fout op ', githubLink(), '.'));
      return;
    }
    const text = el('textarea', { className: 'field', required: true, maxLength: 2000,
      placeholder: 'Wat klopt er niet? Een bron helpt.', ariaLabel: 'Wat klopt er niet?' });
    const note = el('span', { className: 'report-note', role: 'status' });
    const send = el('button', { className: 'button secondary', type: 'submit' }, 'Verstuur');
    const form = el('form', { className: 'report-form' }, text, el('p', { className: 'actions' }, send, note));
    form.onsubmit = async (event) => {
      event.preventDefault();
      send.disabled = true;
      try {
        await report(type, target.id, target.version ?? null, text.value.trim());
        row.replaceChildren(el('span', { className: 'report-note' }, 'Bedankt, je melding is verstuurd.'));
      } catch (error) {
        note.replaceChildren(reportError(error), ' ', el('a', { href: 'account.html' }, 'Inloggen'), ' · of meld het op ', githubLink(), '.');
        send.disabled = false;
      }
    };
    row.replaceChildren(form);
    text.focus();
  };
  row.append(button);
  return row;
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
