// Answer history per question, kept in the browser (localStorage).
// This module is the only place that stores progress: syncing with an account later replaces it here.

const KEY = 'wijntoets.progress';

/** {questionId: {right: number, wrong: number, last: boolean, at: ms timestamp of the last answer}} */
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
  entry.at = Date.now();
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

/** Smart practice order, higher first: wrong last time, never seen, long ago, often wrong. Random spread within a band. */
export function priority(question, now = Date.now()) {
  const entry = progress[question.id];
  if (!entry) return 55 + Math.random() * 10;
  const days = entry.at ? (now - entry.at) / 864e5 : 30;  // answered before timestamps were kept: treat as long ago
  const share = entry.right / (entry.right + entry.wrong);
  return (entry.last ? 0 : 60) + Math.min(days, 30) * 1.5 + (1 - share) * 25 + Math.random() * 8;
}

export function reset() {
  progress = {};
  localStorage.removeItem(KEY);
}
