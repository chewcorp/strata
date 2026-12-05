"""Detect explicit corrections in text classified by a transcript reader."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from strata.capture import CaptureCall, Recorded, Refused, correct

_MARKER = re.compile(r"\bremember(?::|[ \t]+that\b)[ \t]*([^\r\n]+)", re.IGNORECASE)
_PERSON_MARKER = re.compile(r"^\s*" + _MARKER.pattern, _MARKER.flags | re.MULTILINE)


@dataclass(frozen=True)
class TranscriptText:
    """A reader must mark text not typed by the person as writable."""

    text: str
    source_id: str
    source_resource: str
    writable: bool


def analyze(
    config_path: str | Path, records: Iterable[TranscriptText], *, verified_by: str
) -> list[Recorded | Refused]:
    """Capture marked corrections, using their occurrence IDs for idempotency."""
    results: list[Recorded | Refused] = []
    for record in records:
        if record.writable:
            match = _MARKER.search(record.text)
            if match and match[1].strip():
                results.append(correct(config_path, CaptureCall(trigger="writable")))
            continue
        for index, match in enumerate(_PERSON_MARKER.finditer(record.text)):
            if not (statement := " ".join(match[1].split())):
                continue
            call = CaptureCall(
                trigger="explicit",
                key=_key(statement),
                title=statement,
                description=statement,
                statement=statement,
                source_id=f"{record.source_id}-{index}" if index else record.source_id,
                source_resource=record.source_resource,
                verified_by=verified_by,
            )
            results.append(correct(config_path, call))
    return results


def _key(statement: str) -> str:
    normalized = statement.casefold()
    slug = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")
    if 0 < len(slug) <= 80 and slug not in {"index", "log"} and slug == normalized.replace(" ", "-"):
        return slug
    digest = sha256(normalized.encode()).hexdigest()[:16]
    return f"{(slug[:63].rstrip('-') or 'correction')}-{digest}"
