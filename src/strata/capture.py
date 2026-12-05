"""Write one episodic correction per key.

A repeat of a key raises ``count`` and appends a source. A writable trigger
writes nothing. Bundle writes stay inside the episodic bundle root from
``okf-core.toml``. Entry locks live outside that bundle.
"""

from __future__ import annotations

import errno
import fcntl
import hashlib
import json
import os
import re
import tempfile
import tomllib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import yaml

GENERATED_BY = "process:strata-capture"
WRITE_TRIGGERS = frozenset({"explicit", "hook"})
_KEY = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_RESERVED_KEYS = frozenset({"index", "log"})
_SOURCE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*$")
_HUMAN = re.compile(r"^human:[A-Za-z0-9][A-Za-z0-9._-]*$")
_AT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_OWNED_FIELDS = frozenset(
    {
        "type",
        "title",
        "description",
        "key",
        "count",
        "status",
        "superseded_by",
        "sources",
        "generated",
        "verified",
    }
)
_TEXT_FIELDS = (
    "bundle",
    "key",
    "title",
    "description",
    "statement",
    "source_id",
    "source_resource",
    "verified_by",
    "at",
)


class CaptureUsage(Exception):
    """The call cannot be applied. Nothing was written."""


@dataclass(frozen=True)
class CaptureCall:
    trigger: str
    bundle: str = "episodic"
    key: str = ""
    title: str = ""
    description: str = ""
    statement: str = ""
    source_id: str = ""
    source_resource: str = ""
    verified_by: str = ""
    at: str = ""


@dataclass(frozen=True)
class Recorded:
    action: str
    key: str
    count: int
    path: str


@dataclass(frozen=True)
class Refused:
    reason: str
    trigger: str | None = None
    bundle: str | None = None


@dataclass(frozen=True)
class _Source:
    id: str
    resource: str


@dataclass(frozen=True)
class _Verified:
    by: str
    at: str


@dataclass(frozen=True)
class _Entry:
    key: str
    title: str
    description: str
    statement: str
    sources: tuple[_Source, ...]
    generated_at: str
    verified: tuple[_Verified, ...]
    extras: dict[str, Any]


@dataclass(frozen=True)
class _Write:
    key: str
    title: str
    description: str
    statement: str
    source: _Source
    verified_by: str
    at: str


@dataclass(frozen=True)
class _Layers:
    project: Path
    episodic: Path | None
    other_roots: frozenset[Path]


def call_from_mapping(data: Mapping[str, Any]) -> CaptureCall:
    """Parse one transcript record. Extra keys are ignored."""
    if not isinstance(data, Mapping):
        raise CaptureUsage("correction record must be an object")
    trigger = data.get("trigger")
    if not isinstance(trigger, str) or trigger == "":
        raise CaptureUsage("correction record needs a trigger")
    fields: dict[str, str] = {}
    for name in _TEXT_FIELDS:
        value = data.get(name, "")
        if value is None:
            value = ""
        if not isinstance(value, str):
            raise CaptureUsage(f"{name} must be a string")
        fields[name] = value
    bundle = fields.pop("bundle") or "episodic"
    return CaptureCall(trigger=trigger, bundle=bundle, **fields)


def correct(config_path: str | Path, call: CaptureCall) -> Recorded | Refused:
    """Record one correction into the episodic bundle, or refuse it.

    A writable trigger returns a refusal and does not read or write the
    bundle. Any other trigger that is not ``explicit`` or ``hook`` raises
    ``CaptureUsage`` and writes nothing.
    """
    if call.trigger == "writable":
        return Refused(reason="writable trigger", trigger=call.trigger)
    if call.trigger not in WRITE_TRIGGERS:
        raise CaptureUsage(f"trigger {call.trigger!r} cannot write")
    layers = _layers(config_path)
    root = _write_root(layers, call.bundle)
    if isinstance(root, Refused):
        return root
    write = _admit(call)
    return _apply(layers, root, write)


def format_report(outcome: Recorded | Refused) -> str:
    """Render a correction result. The text has no trigger body and no actor."""
    if isinstance(outcome, Refused):
        lines = ["correct: refused", f"reason: {outcome.reason}"]
        if outcome.trigger is not None:
            lines.append(f"trigger: {outcome.trigger}")
        if outcome.bundle is not None:
            lines.append(f"bundle: {outcome.bundle}")
        lines.append("written: false")
        return "\n".join(lines) + "\n"
    if isinstance(outcome, Recorded):
        return (
            f"correct: {outcome.action}\n"
            f"key: {outcome.key}\n"
            f"count: {outcome.count}\n"
            f"path: {outcome.path}\n"
        )
    raise CaptureUsage(f"unknown capture result {type(outcome).__name__}")


def _layers(config_path: str | Path) -> _Layers:
    path = Path(config_path)
    if not path.is_file():
        raise CaptureUsage(f"config file does not exist: {path}")
    project = path.parent.resolve()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise CaptureUsage(f"invalid okf-core.toml: {exc}") from exc
    bundles = data.get("bundles") if isinstance(data, dict) else None
    if not isinstance(bundles, dict):
        raise CaptureUsage("okf-core.toml needs a bundles table")
    episodic_spec = bundles.get("episodic")
    episodic: Path | None = None
    if isinstance(episodic_spec, dict) and episodic_spec.get("profile") == "episodic":
        episodic = _root_under(project, episodic_spec.get("bundle_root"))
    others: list[Path] = []
    for name, spec in bundles.items():
        if name == "episodic" or not isinstance(spec, dict):
            continue
        root = _root_under(project, spec.get("bundle_root"))
        if root is not None:
            others.append(root)
    return _Layers(project=project, episodic=episodic, other_roots=frozenset(others))


def _root_under(project: Path, raw: object) -> Path | None:
    if not isinstance(raw, str) or raw == "" or raw.startswith(("/", "\\")):
        return None
    relative = Path(raw)
    if relative.is_absolute() or ".." in relative.parts:
        return None
    resolved = (project / relative).resolve()
    if resolved != project and project not in resolved.parents:
        return None
    return resolved


def _write_root(layers: _Layers, bundle: str) -> Path | Refused:
    root = layers.episodic
    if bundle != "episodic" or root is None or _inside_other_bundle(root, layers.other_roots):
        return Refused(reason="correct writes only the episodic bundle", bundle=bundle)
    return root


def _inside_other_bundle(root: Path, others: frozenset[Path]) -> bool:
    return any(root == other or other in root.parents for other in others)


def _admit(call: CaptureCall) -> _Write:
    if call.key in _RESERVED_KEYS or _KEY.fullmatch(call.key) is None:
        raise CaptureUsage("key must be a lowercase slug inside the episodic bundle")
    if _SOURCE_ID.fullmatch(call.source_id) is None:
        raise CaptureUsage("source id must be a footnote slug")
    if _HUMAN.fullmatch(call.verified_by) is None:
        raise CaptureUsage("verified_by must name a person, as human:<id>")
    for name, value in (
        ("title", call.title),
        ("description", call.description),
        ("statement", call.statement),
        ("source_resource", call.source_resource),
    ):
        if value == "" or "\n" in value or "\r" in value:
            raise CaptureUsage(f"{name} must be one non-empty line")
    return _Write(
        key=call.key,
        title=call.title,
        description=call.description,
        statement=call.statement,
        source=_Source(call.source_id, call.source_resource),
        verified_by=call.verified_by,
        at=_clock(call.at),
    )


def _clock(value: str) -> str:
    if value == "":
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if _AT.fullmatch(value) is None:
        raise CaptureUsage("at must be an ISO 8601 UTC timestamp")
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise CaptureUsage("at must be an ISO 8601 UTC timestamp") from exc
    return value


def _apply(layers: _Layers, root: Path, write: _Write) -> Recorded:
    destination = (root / f"{write.key}.md").resolve()
    if destination.parent != root.resolve():
        raise CaptureUsage("key escapes the episodic bundle")
    roots = layers.other_roots
    if layers.episodic is not None:
        roots = roots | {layers.episodic}
    lock_fd = _open_lock(_lock_path(layers.project, destination, roots))
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        try:
            root.mkdir(parents=True, exist_ok=True)
            return _apply_locked(layers.project, destination, write)
        finally:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
    finally:
        os.close(lock_fd)


_LOCK_CANDIDATES = (Path(".strata") / "locks", Path(".strata-capture-locks"))


def _lock_path(project: Path, destination: Path, roots: frozenset[Path]) -> Path:
    """Lock file beside the project, outside every bundle, stable across calls."""
    for relative in _LOCK_CANDIDATES:
        directory = _lock_directory(project, relative, roots)
        if directory is not None:
            digest = hashlib.sha256(str(destination).encode()).hexdigest()
            return directory / digest
    raise CaptureUsage("no lock directory sits outside the bundles")


def _lock_directory(project: Path, relative: Path, roots: frozenset[Path]) -> Path | None:
    cursor = project
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise CaptureUsage("refusing to follow a lock directory symlink")
    resolved = cursor.resolve()
    project_root = project.resolve()
    if resolved != project_root and project_root not in resolved.parents:
        return None
    for root in roots:
        if resolved == root or root in resolved.parents or resolved in root.parents:
            return None
    try:
        cursor.mkdir(parents=True, exist_ok=True)
    except OSError:
        raise CaptureUsage(
            f"Could not create {cursor}. "
            "That lock directory sits next to okf-core.toml. "
            "If a file is already there, move the file and run the command again."
        )
    if cursor.is_symlink() or not cursor.is_dir():
        raise CaptureUsage("refusing to follow a lock directory symlink")
    return cursor.resolve()


def _open_lock(path: Path) -> int:
    try:
        return os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise CaptureUsage(f"{path} is a symlink. Correct will not follow it.")
        raise CaptureUsage(f"Could not lock {path}.")


def _apply_locked(project: Path, destination: Path, write: _Write) -> Recorded:
    if destination.is_symlink():
        raise CaptureUsage("refusing to write through a symlink")
    if destination.exists() and not destination.is_file():
        raise CaptureUsage("episodic entry path is not a file")
    if destination.is_file():
        entry = _load(destination, write.key)
        if any(source.id == write.source.id for source in entry.sources):
            return _recorded("present", project, destination, entry)
        entry = _Entry(
            key=entry.key,
            title=entry.title,
            description=entry.description,
            statement=entry.statement,
            sources=entry.sources + (write.source,),
            generated_at=entry.generated_at,
            verified=entry.verified,
            extras=entry.extras,
        )
    else:
        entry = _Entry(
            key=write.key,
            title=write.title,
            description=write.description,
            statement=write.statement,
            sources=(write.source,),
            generated_at=write.at,
            verified=(_Verified(write.verified_by, write.at),),
            extras={},
        )
    _atomic_write(destination, _render(entry))
    return _recorded("written", project, destination, entry)


def _recorded(action: str, project: Path, destination: Path, entry: _Entry) -> Recorded:
    return Recorded(
        action=action,
        key=entry.key,
        count=len(entry.sources),
        path=destination.resolve().relative_to(project).as_posix(),
    )


def _load(path: Path, key: str) -> _Entry:
    front, body = _split(path.read_text(encoding="utf-8").replace("\r\n", "\n"))
    try:
        data = yaml.safe_load(front)
    except yaml.YAMLError as exc:
        raise CaptureUsage("episodic entry is not readable") from exc
    if not isinstance(data, dict):
        raise CaptureUsage("episodic entry is not readable")
    if data.get("type") != "correction" or data.get("key") != key:
        raise CaptureUsage("episodic entry key does not match the call")
    if data.get("status") != "stable" or data.get("superseded_by") != []:
        raise CaptureUsage("episodic entry can no longer take a repeat")
    generated = data.get("generated")
    if not isinstance(generated, dict) or generated.get("by") != GENERATED_BY:
        raise CaptureUsage("episodic entry was not written by process:strata-capture")
    generated_at = generated.get("at")
    if not isinstance(generated_at, str):
        raise CaptureUsage("episodic entry generated.at is not a timestamp")
    sources = _sources(data.get("sources"))
    title = data.get("title")
    description = data.get("description")
    if not isinstance(title, str) or not isinstance(description, str):
        raise CaptureUsage("episodic entry is missing title or description")
    if data.get("count") != len(sources):
        raise CaptureUsage("episodic entry count does not match its sources")
    suffix = _citations(sources)
    if not body.endswith(suffix):
        raise CaptureUsage("episodic entry citations were edited")
    statement = body[: -len(suffix)]
    if statement == "":
        raise CaptureUsage("episodic entry has an empty statement")
    extras = {name: value for name, value in data.items() if name not in _OWNED_FIELDS}
    return _Entry(
        key=key,
        title=title,
        description=description,
        statement=statement,
        sources=sources,
        generated_at=generated_at,
        verified=_verified(data.get("verified")),
        extras=extras,
    )


def _sources(value: object) -> tuple[_Source, ...]:
    if not isinstance(value, list) or not value:
        raise CaptureUsage("episodic entry sources are missing")
    sources: list[_Source] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, dict):
            raise CaptureUsage("episodic entry has a malformed source")
        source_id = item.get("id")
        resource = item.get("resource")
        if not isinstance(source_id, str) or not isinstance(resource, str):
            raise CaptureUsage("episodic entry has a malformed source")
        if source_id in seen:
            raise CaptureUsage("episodic entry repeats a source id")
        seen.add(source_id)
        sources.append(_Source(source_id, resource))
    return tuple(sources)


def _verified(value: object) -> tuple[_Verified, ...]:
    items = [value] if isinstance(value, dict) else value
    if not isinstance(items, list) or not items:
        raise CaptureUsage("episodic entry verified list is missing")
    verified: list[_Verified] = []
    for item in items:
        if not isinstance(item, dict):
            raise CaptureUsage("episodic entry has a malformed verified entry")
        by = item.get("by")
        at = item.get("at")
        if not isinstance(by, str) or not isinstance(at, str):
            raise CaptureUsage("episodic entry has a malformed verified entry")
        verified.append(_Verified(by, at))
    return tuple(verified)


def _split(text: str) -> tuple[str, str]:
    if not text.startswith("---\n"):
        raise CaptureUsage("episodic entry has no frontmatter")
    lines = text.splitlines(keepends=True)
    for index in range(1, len(lines)):
        if lines[index].rstrip("\n") != "---":
            continue
        body = "".join(lines[index + 1 :])
        if body.startswith("\n"):
            body = body[1:]
        if body.endswith("\n"):
            body = body[:-1]
        return "".join(lines[1:index]), body
    raise CaptureUsage("episodic entry frontmatter is not closed")


def _citations(sources: tuple[_Source, ...]) -> str:
    return "".join(f"[^{source.id}]" for source in sources)


def _render(entry: _Entry) -> str:
    lines = [
        "---",
        "type: correction",
        f"title: {_quote(entry.title)}",
        f"description: {_quote(entry.description)}",
        f"key: {_quote(entry.key)}",
        f"count: {len(entry.sources)}",
        "status: stable",
        "superseded_by: []",
        "sources:",
    ]
    for source in entry.sources:
        lines.append(f"  - id: {_quote(source.id)}")
        lines.append(f"    resource: {_quote(source.resource)}")
    lines.append("generated:")
    lines.append(f"  by: {GENERATED_BY}")
    lines.append(f"  at: {_quote(entry.generated_at)}")
    lines.append("verified:")
    for item in entry.verified:
        lines.append(f"  - by: {_quote(item.by)}")
        lines.append(f"    at: {_quote(item.at)}")
    if entry.extras:
        dumped = yaml.safe_dump(entry.extras, sort_keys=True, default_flow_style=False)
        lines.extend(dumped.strip("\n").split("\n"))
    lines.extend(["---", "", entry.statement + _citations(entry.sources)])
    return "\n".join(lines) + "\n"


def _quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".", suffix=".tmp", dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
