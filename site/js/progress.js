// Answer history per question, kept in the browser (localStorage).
// This module is the only place that stores progress: syncing with an account later replaces it here.

const KEY = 'wijntoets.progress';

/** {questionId: {right: number, wrong: number, last: boolean}} */
function read() {
  try {
    return JSON.parse(localStorage.getItem(KEY)) ?? {};
  } catch {
    return {};
  }
}

let progress = read();

export function record(question, correct) {
  const entry = progress[question.id] ?? { right: 0, wrong: 0, last: false };
  entry[correct ? 'right' : 'wrong'] += 1;
  entry.last = correct;
  progress[question.id] = entry;
  try {
    localStorage.setItem(KEY, JSON.stringify(progress));
  } catch {
    // storage full or disabled: progress only lasts this visit
  }
}

/** True when the last answer to this question was right. */
export function known(question) {
  return progress[question.id]?.last === true;
}

export function seen(question) {
  return question.id in progress;
}

export function reset() {
  progress = {};
  localStorage.removeItem(KEY);
}
