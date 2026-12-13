"""The questions/*.jsonl contract: one Question per line, keys in field order. The site, the viewer and
sync_questions.py read these files."""
import hashlib
import json
import pathlib
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

N_DISTRACTORS = 2
# SDEN toetstermen (exam terms)
ExamTerm = Literal["1.3", "2a.3", "2b.3", "2c.3", "3a.3", "3b.3", "4.3", "5a.3", "5b.3", "6a.3", "6b.3"]
# 1.3 grapes, 2b.3 harvest/noble rot, 2c.3 climate and soil, 3a.3 winemaking, 4.3 countries and regions,
# 5a.3 labels and terms, 6a.3 tasting
GRAPES, CLIMATE, MAKING, REGIONS, LABELS, TASTING = "1.3", "2c.3", "3a.3", "4.3", "5a.3", "6a.3"


def digest(*parts: str | tuple) -> str:
    """Stable hash; a tuple (set, row, statement option) counts as one part."""
    flat = (p if isinstance(p, str) else "+".join(map(str, p)) for p in parts)
    return hashlib.sha1("\x1f".join(flat).encode()).hexdigest()


class Distractor(BaseModel):
    """A wrong option with why it is wrong."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    text: str
    explanation: Annotated[str, Field(min_length=1)]   # why this option is wrong


class Question(BaseModel):
    """One question line. Structural problems are generator bugs, so they fail loudly (fair-question checks skip
    instead)."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    id: str
    version: str                     # 8 hex of hash(question, answer): a changed question is a new version
    kind: str
    exam_term: ExamTerm
    taxonomy: Literal["kennis", "inzicht", "toepassing"]
    topic: str
    question: str
    answer: str
    distractors: Annotated[tuple[Distractor, ...], Field(min_length=N_DISTRACTORS, max_length=N_DISTRACTORS)]
    explanation: str
    date_sensitive: bool
    nodes: list[str]

    @staticmethod
    def version_of(question: str, answer: str) -> str:
        """The version: 8 hex of the hash of question and answer (distractors and explanation excluded)."""
        return digest(question, answer)[:8]

    @model_validator(mode="after")
    def _options(self) -> Self:
        """Options are unique (case-insensitive) and no text has an unfilled placeholder."""
        options = [self.answer, *(d.text for d in self.distractors)]
        if len({o.lower() for o in options}) != len(options):
            raise ValueError(f"{self.id}: options are not unique: {options}")
        if any("{" in t or "}" in t for t in [self.question, *options]):
            raise ValueError(f"{self.id}: unfilled placeholder in {self.question!r} / {options}")
        return self


def read_previous(folder: pathlib.Path) -> dict[str, Question]:
    """The committed questions under folder, by ID (for sticky picks)."""
    previous: dict[str, Question] = {}
    for path in folder.rglob("*.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line:
                question = Question.model_validate_json(line)
                previous[question.id] = question
    return previous


def write(files: dict[str, list[Question]], folder: pathlib.Path) -> None:
    """Write each questions file (removing files that are no longer made) and index.json (ID -> version)."""
    folder.mkdir(exist_ok=True)
    for stale in {p.relative_to(folder).with_suffix("").as_posix() for p in folder.rglob("*.jsonl")} - set(files):
        (folder / f"{stale}.jsonl").unlink()
    for name, qs in files.items():   # name is the facts folder: "austria" or "france/bordeaux"
        (folder / f"{name}.jsonl").parent.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps(q.model_dump(), ensure_ascii=False) + "\n" for q in qs]
        (folder / f"{name}.jsonl").write_text("".join(lines), encoding="utf-8")
    index = {name: {q.id: q.version for q in qs} for name, qs in sorted(files.items())}
    (folder / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
