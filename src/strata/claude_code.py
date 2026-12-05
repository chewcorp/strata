"""Read text blocks from a finished Claude Code JSONL transcript."""

import json
from collections.abc import Iterator
from hashlib import sha256
from pathlib import Path

from strata.analyze import TranscriptText
from strata.capture import CaptureUsage


def read_transcript(path: Path) -> Iterator[TranscriptText]:
    uri = path.resolve().as_uri()
    try:
        with path.open(encoding="utf-8") as transcript:
            for line_number, line in enumerate(transcript, start=1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise CaptureUsage(f"transcript line {line_number} is not JSON") from exc
                if not isinstance(row, dict):
                    raise CaptureUsage(f"transcript line {line_number} is not an object")
                for index, (text, writable) in enumerate(_user_text(row)):
                    identity = json.dumps([row.get("sessionId"), row.get("uuid"), index])
                    yield TranscriptText(
                        text=text,
                        source_id="claude-" + sha256(identity.encode()).hexdigest(),
                        source_resource=f"{uri}#L{line_number}",
                        writable=writable,
                    )
    except (OSError, UnicodeError) as exc:
        raise CaptureUsage(f"cannot read transcript: {path}") from exc


def _user_text(row: dict) -> Iterator[tuple[str, bool]]:
    message = row.get("message")
    if row.get("type") != "user" or not isinstance(message, dict) or message.get("role") != "user":
        return
    content = message.get("content")
    writable = (
        not isinstance(row.get("sessionId"), str)
        or not row["sessionId"]
        or not isinstance(row.get("uuid"), str)
        or not row["uuid"]
        or any(
            row.get(flag)
            for flag in ("isMeta", "isSidechain", "isCompactSummary", "isVisibleInTranscriptOnly")
        )
        or "toolUseResult" in row
    )
    if isinstance(content, str):
        yield content, writable
    elif isinstance(content, list):
        blocks = [block for block in content if isinstance(block, dict)]
        writable = writable or any(block.get("type") == "tool_result" for block in blocks)
        for block in blocks:
            if block.get("type") == "tool_result":
                yield from ((text, True) for text in _result_text(block.get("content")))
            elif block.get("type") == "text" and isinstance(block.get("text"), str):
                yield block["text"], writable


def _result_text(content: object) -> Iterator[str]:
    if isinstance(content, str):
        yield content
    elif isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
                yield block["text"]
