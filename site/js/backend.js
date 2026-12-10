// The only module that talks to Supabase: login, round logging, reports and the server copy of progress.
// Everything here is optional: without config.url (local development) or when Supabase is down, practising works
// as before and these calls do nothing. Tables and functions: docs/database.md.

import config from './config.js';

export const enabled = Boolean(config.url);
const MAX_ITEMS = 200;  // log_round takes at most 200 answers per round

let clientPromise = null;

/** The supabase-js client, loaded on first use; null when disabled or the library failed to load. */
function client() {
  if (!enabled) return Promise.resolve(null);
  clientPromise ??= new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = 'js/vendor/supabase-2.120.0.js';
    script.onload = () => resolve(window.supabase.createClient(config.url, config.key, {
      db: { schema: config.schema },
      // pkce: the login link only works in the browser that asked for it, and no tokens end up in the URL
      auth: { flowType: 'pkce' },
      // keepalive for rounds only: one sent on pagehide still arrives after the page is gone. Not for the rest: the
      // browser refuses keepalive bodies over 64 KB, which a large merge_progress would hit.
      global: { fetch: (url, options) => fetch(url, { ...options, keepalive: String(url).endsWith('/rpc/log_round') }) },
    }));
    script.onerror = () => reject(new Error('supabase-js did not load'));
    document.head.append(script);
  }).catch(() => null);
  return clientPromise;
}

/** Calls a database function; throws when it fails. */
async function rpc(name, args) {
  const db = await client();
  if (!db) throw new Error('not available');
  const { data, error } = await db.rpc(name, args);
  if (error) throw new Error(error.message);
  return data;
}

/** The logged-in user ({id, email}) or null. Also finishes a login from a magic link in the URL. */
export async function currentUser() {
  const db = await client();
  if (!db) return null;
  const { data } = await db.auth.getSession();
  return data.session?.user ?? null;
}

/** Turnstile site key when logging in needs a CAPTCHA (Supabase Auth checks the token), else null. */
export const captchaKey = config.captcha ?? null;

/** Mails a login link that comes back to the account page. */
export async function sendLoginLink(email, captchaToken) {
  const db = await client();
  if (!db) throw new Error('not available');
  const { error } = await db.auth.signInWithOtp({
    email, options: { emailRedirectTo: new URL('account.html', location.href).href, captchaToken },
  });
  if (error) throw new Error(error.message);
}

export async function signOut() {
  const db = await client();
  await db?.auth.signOut();
}

/** Deletes the account now (progress goes, rounds stay anonymous), then signs out. */
export async function deleteAccount() {
  await rpc('delete_account');
  await signOut();
}

/** The account's progress from the server ({} when none yet). */
export async function serverProgress() {
  const db = await client();
  if (!db) throw new Error('not available');
  const { data, error } = await db.from('progress').select('data').maybeSingle();
  if (error) throw new Error(error.message);
  return data?.data ?? {};
}

/** Adds this device's anonymous progress to the account; returns the merged progress. Once per device. */
export const mergeProgress = (local) => rpc('merge_progress', { local });

/** Dutch text for a failed report: the anonymous limit asks to log in (report() in the database). */
export function reportError(error) {
  if (error.message.includes('log in')) return 'Er komen nu veel meldingen binnen, daarom is er tijdelijk een limiet voor meldingen zonder account. Log in om je melding toch te versturen.';
  if (error.message.includes('too many')) return 'Je hebt het maximum aantal meldingen voor dit uur bereikt. Probeer het later nog eens.';
  return `Versturen lukte niet (${error.message}). Probeer het later nog eens.`;
}

/** Reports a problem with a question (with its version), node or edge. */
export const report = (targetType, targetId, version, message) =>
  rpc('report', { target_type: targetType, target_id: targetId, version, message });

const openRounds = new Set();

/**
 * Starts logging a practice round or exam. answer() collects answers; finish() sends the round. A round left open is
 * sent as not completed when the page is hidden (practice only: exam answers can still change until handed in).
 * Sending again is safe (log_round stores only new answers), so a round hidden and finished later counts once.
 * A round of more than 200 answers is logged as several rounds.
 */
export function startRound(mode, topic, { sendOnLeave = true } = {}) {
  let id = crypto.randomUUID();
  let items = [];
  let started = Date.now();
  const send = (completed) => {
    if (!enabled || !items.length) return;
    const args = { round_id: id, mode, topic, seconds: Math.round((Date.now() - started) / 1000), completed, items };
    rpc('log_round', args).catch(() => {});  // logging must never get in the way of practising
  };
  const round = {
    answer(question, choice, ms = null) {
      items.push({ id: question.id, version: question.version, correct: choice.correct, choice: choice.text, ms });
      if (items.length === MAX_ITEMS) {
        send(true);
        id = crypto.randomUUID();
        items = [];
        started = Date.now();
      }
    },
    /** Sends the round; completed = false for a round stopped halfway. Call once, then drop the round. */
    finish(completed = true) {
      openRounds.delete(round);
      send(completed);
    },
    leave: () => send(false),
  };
  if (sendOnLeave) openRounds.add(round);
  return round;
}

if (enabled) {
  client();  // start loading now, so a round can still be sent when the page is hidden soon after
  addEventListener('pagehide', () => openRounds.forEach((round) => round.leave()));
}
