// Answer history per question, kept in the browser (localStorage).
// This module is the only place that stores progress. Logged in, localStorage is a cache of the account's progress:
// answers reach the server through log_round (backend.startRound), and sync() brings the server copy back here.

import { currentUser, enabled, mergeProgress, serverProgress } from './backend.js';
import { family, spreadFamilies } from './questions.js';

const KEY = 'wijntoets.progress';
const MERGED = 'wijntoets.merged.';  // + user id: this device's anonymous progress was added to that account
const DAY = 24 * 60 * 60 * 1000;  // in ms, like Date.now()
const COOLDOWN = 3 * DAY;  // a question waits this long after another question of its family was answered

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
  save();
}

function save() {
  try {
    localStorage.setItem(KEY, JSON.stringify(progress));
  } catch {
    // storage full or disabled: progress only lasts this visit
  }
}

/** Per question the entry with the most answers: counts only grow, so that one is the most recent. */
export function newest(a, b) {
  const out = { ...a };
  for (const [id, entry] of Object.entries(b)) {
    const mine = out[id];
    if (!mine || entry.right + entry.wrong > mine.right + mine.wrong) out[id] = entry;
  }
  return out;
}

/**
 * Logged in: brings the account's progress into this browser. The first time on this device, the device's own
 * progress is added to the account (merge_progress); after that the server copy is the truth. Entries with more
 * answers here win, for a round still on its way to the server. Resolves to true when progress changed.
 */
async function sync() {
  const user = await currentUser();
  if (!user) return false;
  let server;
  if (localStorage.getItem(MERGED + user.id)) {
    server = await serverProgress();
  } else {
    // shortcut: a round from the previous page still on its way is counted twice on this first merge; rare and small
    server = await mergeProgress(progress);
    localStorage.setItem(MERGED + user.id, '1');
  }
  const before = JSON.stringify(progress);
  progress = newest(server, progress);
  save();
  return JSON.stringify(progress) !== before;
}

/** Resolves to true when the account's progress changed what this browser had; pages re-render then. */
export const synced = enabled ? sync().catch(() => false) : Promise.resolve(false);

/** True when the last answer to this question was right. */
export function known(question) {
  return progress[question.id]?.last === true;
}

export function seen(question) {
  return question.id in progress;
}

/** {family: [[question id, ms timestamp of its last answer], ...]} of every answered question. */
function familyTimes() {
  const times = {};
  for (const [id, entry] of Object.entries(progress)) (times[family(id)] ??= []).push([id, entry.at ?? 0]);
  return times;
}

/**
 * Smart practice order, higher first: wrong last time, never seen, long ago, often wrong. Random spread within a band.
 * A question whose family had another question answered in the last COOLDOWN drops behind the unseen ones.
 */
export function priority(question, now = Date.now(), times = familyTimes()) {
  const siblings = (times[family(question.id)] ?? []).filter(([id]) => id !== question.id);
  const cooling = siblings.some(([, at]) => now - at < COOLDOWN) ? 50 : 0;
  const entry = progress[question.id];
  if (!entry) return 55 + Math.random() * 10 - cooling;
  const days = entry.at ? (now - entry.at) / DAY : 30;  // answered before timestamps were kept: treat as long ago
  const share = entry.right / (entry.right + entry.wrong);
  return (entry.last ? 0 : 60) + Math.min(days, 30) * 1.5 + (1 - share) * 25 + Math.random() * 8 - cooling;
}

/**
 * The questions of a smart round, highest priority first, but at most half of them answered wrong last time:
 * a round never repeats only failed questions, so redoing 10 failed ones takes at least 2 rounds of 10.
 * Fewer other questions than needed: topped up with more failed ones. One question per family while there are enough.
 */
export function smartRound(list, take, now = Date.now()) {
  const times = familyTimes();
  const ranked = spreadFamilies(list.map((q) => [priority(q, now, times), q]).sort((a, b) => b[0] - a[0]).map(([, q]) => q));
  const failed = ranked.filter((q) => seen(q) && !known(q));
  const others = ranked.filter((q) => !seen(q) || known(q));
  const half = Math.floor(take / 2);
  const round = [...failed.slice(0, half), ...others.slice(0, take - Math.min(half, failed.length))];
  return [...round, ...failed.slice(half, half + take - round.length)];
}

export function reset() {
  progress = {};
  localStorage.removeItem(KEY);
}

/** After logging out or deleting the account: the account's progress leaves this browser. */
export function forget() {
  reset();
  Object.keys(localStorage).filter((key) => key.startsWith(MERGED)).forEach((key) => localStorage.removeItem(key));
}
