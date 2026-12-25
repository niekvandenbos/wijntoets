// Loads the generated question bank (questions/*.jsonl) and derives the categories the site filters on.

// Every question has 3 options: the answer and 2 distractors. See generate.py for the full format.
// topic is "Land" or "Land – Streek"; exam_term is the SDEN toetsterm code.

export const EXAM_TERMS = {
  '1.3': 'Druivenrassen',
  '2a.3': 'Werk in de wijngaard',
  '2b.3': 'Ziekten en oogst',
  '2c.3': 'Klimaat en bodem',
  '3a.3': 'Wijnbereiding',
  '3b.3': 'Mousserende en versterkte wijn',
  '4.3': 'Wijnlanden en -streken',
  '5a.3': 'Etiketten en wetgeving',
  '5b.3': 'Verantwoord drinken',
  '6a.3': 'Wijn herkennen',
  '6b.3': 'Wijn serveren en adviseren',
};

export const GENERAL = 'Algemeen';

export function country(question) {
  return question.topic.split(' – ')[0];
}

/** The region within the country, or '' when the question is about the country as a whole. */
export function region(question) {
  return question.topic.split(' – ')[1] ?? '';
}

export async function loadQuestions() {
  const index = await fetchJson('questions/index.json');
  const files = await Promise.all(Object.keys(index).map((name) => fetchText(`questions/${name}.jsonl`)));
  return files.flatMap((text) => text.split('\n').filter(Boolean).map((line) => JSON.parse(line)));
}

/**
 * Questions about the same fact share a family: the anchor in the ID, so `contains:x` and `contains-all:x`, or
 * `synonym:muscat:austria` and `synonym-of:muscat:italy`; a chain belongs to the family of its first fact.
 */
export function family(id) {
  return id.slice(id.indexOf(':') + 1).split(':')[0].split('+')[0];
}

/** What a question is about, wider than its family: the Priorat's grapes, soil and causes share one subject. */
export function subject(id) {
  return family(id).replace(/^[a-z]{2}-(?:grapes|soil|cause|style)-/, '').replace(/-\d+$/, '');
}

/** The first question of each family, then the other ones, both in list order: a round only gets two questions of
 * one family when the selection has too few families. */
export function spreadFamilies(list) {
  const taken = new Set();
  const first = [];
  const rest = [];
  for (const question of list) {
    (taken.has(family(question.id)) ? rest : first).push(question);
    taken.add(family(question.id));
  }
  return [...first, ...rest];
}

/** Answer and distractors in random order, each as {text, explanation, correct}. */
export function options(question) {
  return shuffle([
    { text: question.answer, explanation: '', correct: true },
    ...question.distractors.map((d) => ({ ...d, correct: false })),
  ]);
}

export function shuffle(items) {
  const out = [...items];
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}

/** Sorted unique values, Dutch collation. */
export function uniqueSorted(values) {
  return [...new Set(values)].sort((a, b) => a.localeCompare(b, 'nl'));
}

async function fetchText(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url}: ${response.status}`);
  return response.text();
}

async function fetchJson(url) {
  return JSON.parse(await fetchText(url));
}
