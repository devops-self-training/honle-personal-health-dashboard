"""Memory profile for Workers AI health and sleep reviews.

Each review kind keeps one profile:
- `notes`: written by the user (goals, habits, conditions); the model never changes them.
- `memory`: written by the model. Each review ends with an updated profile between
  <memory> tags; the app strips it from the review text and stores it here.

The next review gets the notes, the memory and the previous review, so the model can
compare with what it saw and advised before.
"""

import re

from sqlalchemy.orm import Session

from app.models import AiMemory, HealthReview

MAX_NOTES_CHARS = 2000
MAX_MEMORY_CHARS = 2000
MAX_PREVIOUS_REVIEW_CHARS = 2500

_OPEN = re.compile(r"<memory>", re.I)
_BLOCK = re.compile(r"<memory>(.*?)</memory>", re.I | re.S)

MEMORY_FORMAT = """
## Memory update
After the review, write an updated memory profile between <memory> and </memory> tags.
The app saves it and gives it back to you at the next review. It is not shown inside the review.
- Up to 10 short bullets, under 150 words in total.
- Keep lasting facts: my baselines (usual sleep hours, bedtime, HRV, resting HR), patterns that repeat, and the actions you advised today, with today's date.
- Start from your current memory profile. Update or drop bullets that the new data contradicts.
- Do not repeat my own notes; the app keeps them separately."""


def get(db: Session, kind: str) -> AiMemory:
    """The stored profile, or an empty unsaved one."""
    return db.get(AiMemory, kind) or AiMemory(kind=kind, notes="", memory="")


def update(db: Session, kind: str, notes: str | None = None, memory: str | None = None) -> AiMemory:
    m = db.get(AiMemory, kind)
    if m is None:
        m = AiMemory(kind=kind, notes="", memory="")
        db.add(m)
    if notes is not None:
        m.notes = notes.strip()[:MAX_NOTES_CHARS]
    if memory is not None:
        m.memory = memory.strip()[:MAX_MEMORY_CHARS]
    db.commit()
    return m


def reset(db: Session, kind: str) -> None:
    m = db.get(AiMemory, kind)
    if m is not None:
        db.delete(m)
        db.commit()


def context(db: Session, kind: str) -> str:
    """Prompt section with the user's notes, the model's memory and the previous review."""
    m = db.get(AiMemory, kind)
    previous = db.query(HealthReview).filter(HealthReview.kind == kind).order_by(HealthReview.id.desc()).first()
    parts = ["\n## What you know about me from earlier reviews"]
    if m and m.notes:
        parts += ["### My notes (written by me)", m.notes]
    if m and m.memory:
        when = m.updated_at.date().isoformat() if m.updated_at else "unknown date"
        parts += [f"### Your memory profile (written by you, last updated {when})", m.memory]
    if previous:
        parts += [
            f"### Your previous review ({previous.created_at.date().isoformat()}, last {previous.days} days)",
            previous.text[:MAX_PREVIOUS_REVIEW_CHARS],
            "\nCompare with the previous review: say whether the advised actions seem followed and whether the numbers improved.",
        ]
    if len(parts) == 1:
        parts.append("_This is the first review; there is no memory yet._")
    return "\n".join(parts)


def split(answer: str) -> tuple[str, str | None]:
    """Split a model answer into (review text, new memory or None).

    An unclosed <memory> tag (answer cut off) is dropped from the review and the
    stored memory is kept.
    """
    opened = _OPEN.search(answer)
    if not opened:
        return answer.strip(), None
    closed = _BLOCK.search(answer)
    review = (answer[: opened.start()] + (answer[closed.end() :] if closed else "")).strip()
    memory = closed.group(1).strip() if closed else None
    return review, memory or None
