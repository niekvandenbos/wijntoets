"""Print SQL that syncs questions/**/*.jsonl into the question_versions table.

    uv run python sync_questions.py | psql "$DB_URL" -v ON_ERROR_STOP=1

The target schema comes from psql's search_path (PGOPTIONS="-c search_path=pr_12" for a PR preview). New versions
are added, known ones get the current distractors and explanation, and versions no longer in the files are marked
current = false. Nothing is deleted. See docs/database.md.
"""

from __future__ import annotations

import json
import pathlib

QUESTIONS = pathlib.Path(__file__).parent / "questions"
TAG = "$questions$"


def rows(folder: pathlib.Path = QUESTIONS) -> list[dict]:
    """Every question in the folder as a question_versions row (columns that aren't in the database left out).
    Stdlib only: CI runs this with the runner's python3, without the project's dependencies, so it can't use
    generator.output.Question. Every field is indexed directly, so a renamed field fails loudly (KeyError)."""
    out = []
    for path in sorted(folder.rglob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            q = json.loads(line)
            out.append({
                "id": q["id"],
                "version": q["version"],
                "kind": q["kind"],
                "exam_term": q["exam_term"],
                "topic": q["topic"],
                "nodes": q["nodes"],
                "question": q["question"],
                "answer": q["answer"],
                "distractors": [d["text"] for d in q["distractors"]],
                "explanation": q["explanation"],
            })
    return out


def sql(data: list[dict]) -> str:
    """One transaction that upserts the rows and marks versions missing from them as not current."""
    if not data:
        raise ValueError("no questions found: syncing nothing would mark every version as not current")
    payload = json.dumps(data, ensure_ascii=False)
    if TAG in payload:
        raise ValueError(f"question text contains the dollar-quote tag {TAG}")
    return f"""begin;
create temp table incoming on commit drop as
select * from jsonb_to_recordset({TAG}{payload}{TAG}::jsonb) as x (
  id text, version text, kind text, exam_term text, topic text, nodes text[], question text, answer text,
  distractors text[], explanation text);

insert into question_versions (id, version, kind, exam_term, topic, nodes, question, answer, distractors, explanation)
select id, version, kind, exam_term, topic, nodes, question, answer, distractors, explanation from incoming
on conflict (id, version) do update set
  kind = excluded.kind, exam_term = excluded.exam_term, topic = excluded.topic, nodes = excluded.nodes,
  distractors = excluded.distractors, explanation = excluded.explanation, current = true, last_seen = now();

update question_versions q set current = false
where current and not exists (select from incoming i where i.id = q.id and i.version = q.version);

select count(*) filter (where current) as current_versions, count(*) as all_versions from question_versions;
commit;
"""


if __name__ == "__main__":
    data = rows()
    print(sql(data))
