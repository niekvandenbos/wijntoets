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

/**
 * The questions of a smart round, highest priority first, but at most half of them answered wrong last time:
 * a round never repeats only failed questions, so redoing 10 failed ones takes at least 2 rounds of 10.
 * Fewer other questions than needed: topped up with more failed ones.
 */
export function smartRound(list, take, now = Date.now()) {
  const ranked = (qs) => qs.map((q) => [priority(q, now), q]).sort((a, b) => b[0] - a[0]).map(([, q]) => q);
  const failed = ranked(list.filter((q) => seen(q) && !known(q)));
  const others = ranked(list.filter((q) => !seen(q) || known(q)));
  const half = Math.floor(take / 2);
  const round = [...failed.slice(0, half), ...others.slice(0, take - Math.min(half, failed.length))];
  return [...round, ...failed.slice(half, half + take - round.length)];
}

export function reset() {
  progress = {};
  localStorage.removeItem(KEY);
}
