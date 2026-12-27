"""Write one episodic occurrence per correction source.

Each source is stored as ``episodic/<key>/<source-id>.md``. The count for a
key is the number of distinct source ids. A leftover ``episodic/<key>.md`` is
still read, and the next new source for that key splits it into occurrence
files. A writable trigger writes nothing. Bundle writes stay inside the
episodic bundle root from ``okf-core.toml``.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import textwrap
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import yaml

GENERATED_BY = "process:strata-capture"
MAX_EXCERPT = 4096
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
    "invoked_by",
    "source_by",
    "evidence_excerpt",
    "evidence_ref",
    "evidence_version",
)


class CaptureUsage(Exception):
    """The call cannot be applied. Nothing was written."""


class CaptureConflict(CaptureUsage):
    """The source is already recorded with different evidence."""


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
    invoked_by: str = ""
    source_by: str = ""
    evidence_excerpt: str | None = None
    evidence_ref: str | None = None
    evidence_version: str | None = None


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
    evidence: dict[str, str] = field(default_factory=lambda: {"kind": "caller-account"})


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
    invoked_by: str


@dataclass(frozen=True)
class _Layers:
    project: Path
    episodic: Path | None
    empirical: Path | None
    gold: Path | None
    verifier_required: bool | None


def call_from_mapping(data: Mapping[str, Any]) -> CaptureCall:
    """Parse one transcript record. Extra keys are ignored."""
    if not isinstance(data, Mapping):
        raise CaptureUsage("correction record must be an object")
    trigger = data.get("trigger")
    if not isinstance(trigger, str) or trigger == "":
        raise CaptureUsage("correction record needs a trigger")
    fields: dict[str, str] = {}
    for name in _TEXT_FIELDS:
        value = data.get(name)
        if value is None:
            continue
        if not isinstance(value, str):
            raise CaptureUsage(f"{name} must be a string")
        fields[name] = value
    bundle = fields.pop("bundle", "") or "episodic"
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
    if layers.verifier_required is None:
        raise CaptureUsage(
            'okf-core.toml must say whether a correction needs a verifier: list "verified" under '
            "[profiles.episodic] in required_frontmatter (needed) or optional_frontmatter (not needed)"
        )
    write = _admit(call, layers.verifier_required)
    return _apply(layers.project, root, write)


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


def load_correction(root: Path, key: str) -> _Entry | None:
    """Return one correction for ``key``, with count taken from its files."""
    if key in _RESERVED_KEYS or _KEY.fullmatch(key) is None:
        return None
    ranked = _ranked(root, key)
    if not ranked:
        return None
    return _combine(key, ranked)


def list_corrections(root: Path) -> list[_Entry]:
    """Return one correction per key in the episodic bundle."""
    return [entry for key in _keys(root) if (entry := load_correction(root, key)) is not None]


def _layers(config_path: str | Path) -> _Layers:
    path = Path(config_path)
    if not path.is_file():
        raise CaptureUsage(f"config file does not exist: {path}")
    project = path.parent.resolve()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise CaptureUsage(f"invalid okf-core.toml: {exc}") from exc
    return _layers_from(project, data)


def _layers_from(project: Path, data: dict[str, Any]) -> _Layers:
    bundles = data.get("bundles") if isinstance(data, dict) else None
    if not isinstance(bundles, dict):
        raise CaptureUsage("okf-core.toml needs a bundles table")
    roots: dict[str, Path | None] = {}
    for name in ("episodic", "empirical"):
        spec = bundles.get(name)
        matches = isinstance(spec, dict) and spec.get("profile") == name
        roots[name] = _root_under(project, spec.get("bundle_root")) if matches else None
    gold = bundles.get("gold")
    roots["gold"] = _root_under(project, gold.get("bundle_root")) if isinstance(gold, dict) else None
    return _Layers(project=project, verifier_required=_verifier_required(data, "episodic"), **roots)


def _verifier_required(data: dict[str, Any], name: str) -> bool | None:
    """Read the project's choice from the field lists okf validates against."""
    profiles = data.get("profiles")
    profile = profiles.get(name) if isinstance(profiles, dict) else None
    if not isinstance(profile, dict):
        return None
    for listing, required in (("required_frontmatter", True), ("optional_frontmatter", False)):
        fields = profile.get(listing)
        if isinstance(fields, list) and "verified" in fields:
            return required
    return None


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
    if bundle != "episodic" or root is None:
        return Refused(reason="correct writes only the episodic bundle", bundle=bundle)
    return root


def _evidence(call: CaptureCall) -> dict[str, str]:
    excerpt, ref, version = call.evidence_excerpt, call.evidence_ref, call.evidence_version
    if excerpt is not None:
        if ref is not None or version is not None:
            raise CaptureUsage("give an evidence excerpt or a versioned reference, not both")
        if not excerpt.strip() or len(excerpt) > MAX_EXCERPT:
            raise CaptureUsage(f"evidence_excerpt must be nonblank and at most {MAX_EXCERPT} characters")
        evidence = {"kind": "excerpt", "excerpt": excerpt}
    elif ref is not None or version is not None:
        if not ref or not ref.strip() or not version or not version.strip():
            raise CaptureUsage("a reference needs both evidence_ref and evidence_version")
        evidence = {"kind": "reference", "ref": ref, "version": version}
    else:
        evidence = {"kind": "caller-account"}
    if call.source_by:
        evidence["by"] = call.source_by
    return evidence


def _admit(call: CaptureCall, verifier_required: bool) -> _Write:
    if call.key in _RESERVED_KEYS or _KEY.fullmatch(call.key) is None:
        raise CaptureUsage("key must be a lowercase slug inside the episodic bundle")
    if _SOURCE_ID.fullmatch(call.source_id) is None:
        raise CaptureUsage("source id must be a footnote slug")
    if (call.verified_by or verifier_required) and _HUMAN.fullmatch(call.verified_by) is None:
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
        source=_Source(call.source_id, call.source_resource, _evidence(call)),
        verified_by=call.verified_by,
        at=_clock(call.at),
        invoked_by=call.invoked_by,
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


def _apply(project: Path, root: Path, write: _Write) -> Recorded:
    destination = _occurrence_path(root, write.key, write.source.id)
    existing = load_correction(root, write.key)
    if existing is not None:
        for source in existing.sources:
            if source.id != write.source.id:
                continue
            if source != write.source:
                raise CaptureConflict(f"different evidence for {write.key}/{source.id}")
            return _recorded("present", project, _present_path(root, write.key, source.id), existing)
    _refuse_reserved_source(write.source.id)
    if existing is not None:
        _refuse_case_conflict(write.source.id, existing.sources)
        _migrate_legacy(root, write.key)
    entry = _Entry(
        key=write.key,
        title=write.title,
        description=write.description,
        statement=write.statement,
        sources=(write.source,),
        generated_at=write.at,
        verified=(_Verified(write.verified_by, write.at),) if write.verified_by else (),
        extras={},
    )
    if write.invoked_by:
        invocation = {"by": write.invoked_by}
        if write.verified_by:
            invocation["verified_by"] = write.verified_by
        entry.extras["invocations"] = {write.source.id: invocation}
    _atomic_write(destination, _render(entry))
    recorded = load_correction(root, write.key)
    if recorded is None:
        raise CaptureUsage("episodic entry was not written")
    return _recorded("written", project, destination, recorded)


def _recorded(action: str, project: Path, destination: Path, entry: _Entry) -> Recorded:
    return Recorded(
        action=action,
        key=entry.key,
        count=len(entry.sources),
        path=destination.relative_to(project).as_posix(),
    )


def _keys(root: Path) -> list[str]:
    found: set[str] = set()
    if not root.is_dir():
        return []
    for path in root.iterdir():
        if path.name.startswith("."):
            continue
        if path.is_file() and path.suffix == ".md" and path.stem not in _RESERVED_KEYS and _KEY.fullmatch(path.stem):
            found.add(path.stem)
        elif path.is_dir() and path.name not in _RESERVED_KEYS and _KEY.fullmatch(path.name) and any(path.glob("*.md")):
            found.add(path.name)
    return sorted(found)


def _occurrences(root: Path, key: str) -> list[_Entry]:
    found: list[_Entry] = []
    legacy = root / f"{key}.md"
    if legacy.exists():
        if not legacy.is_file():
            raise CaptureUsage(f"episodic entry path is not a file: {legacy}")
        found.append(_read_entry(legacy, key, source_id=None))
    folder = root / key
    if folder.exists():
        if not folder.is_dir():
            raise CaptureUsage(f"episodic key path is not a directory: {folder}")
        for path in sorted(folder.glob("*.md")):
            if path.name.startswith("."):
                continue
            if not path.is_file():
                raise CaptureUsage(f"episodic entry path is not a file: {path}")
            found.append(_read_entry(path, key, source_id=path.stem))
    return found


def _read_entry(path: Path, key: str, source_id: str | None) -> _Entry:
    try:
        entry = _load(path, key)
    except CaptureUsage as exc:
        raise CaptureUsage(f"{path}: {exc}") from exc
    except (OSError, UnicodeError) as exc:
        raise CaptureUsage(f"{path}: episodic entry is not readable") from exc
    if source_id is not None:
        if len(entry.sources) != 1 or entry.sources[0].id != source_id:
            raise CaptureUsage(f"{path}: occurrence file must hold its own source id")
    return entry


def _ranked(root: Path, key: str) -> list[_Entry]:
    return sorted(_occurrences(root, key), key=lambda entry: (entry.generated_at, _first_source(entry)))


def _combine(key: str, ranked: list[_Entry]) -> _Entry:
    chosen = ranked[0]
    sources: list[_Source] = []
    seen: set[str] = set()
    invocations: dict[str, Any] = {}
    extras = {name: value for name, value in chosen.extras.items() if name != "invocations"}
    for entry in ranked:
        for source in entry.sources:
            if source.id in seen:
                continue
            seen.add(source.id)
            sources.append(source)
        recorded = entry.extras.get("invocations")
        if isinstance(recorded, dict):
            for source_id, value in recorded.items():
                invocations.setdefault(source_id, value)
    if invocations:
        extras["invocations"] = invocations
    return _Entry(
        key=key,
        title=chosen.title,
        description=chosen.description,
        statement=chosen.statement,
        sources=tuple(sources),
        generated_at=chosen.generated_at,
        verified=chosen.verified,
        extras=extras,
    )


def _first_source(entry: _Entry) -> str:
    return min(source.id for source in entry.sources)


def _migrate_legacy(root: Path, key: str) -> None:
    legacy = root / f"{key}.md"
    if not legacy.is_file():
        return
    entry = _read_entry(legacy, key, source_id=None)
    for source in entry.sources:
        _refuse_reserved_source(source.id)
    _refuse_legacy_case_conflict(entry.sources)
    for source in entry.sources:
        destination = _occurrence_path(root, key, source.id)
        if destination.is_file():
            continue
        extras = {name: value for name, value in entry.extras.items() if name != "invocations"}
        recorded = entry.extras.get("invocations")
        if isinstance(recorded, dict) and source.id in recorded:
            extras["invocations"] = {source.id: recorded[source.id]}
        piece = _Entry(
            key=entry.key,
            title=entry.title,
            description=entry.description,
            statement=entry.statement,
            sources=(source,),
            generated_at=entry.generated_at,
            verified=entry.verified,
            extras=extras,
        )
        _atomic_write(destination, _render(piece))
    legacy.unlink()


def _present_path(root: Path, key: str, source_id: str) -> Path:
    occurrence = root / key / f"{source_id}.md"
    if occurrence.is_file():
        return occurrence
    return root / f"{key}.md"


def _refuse_reserved_source(source_id: str) -> None:
    if source_id.casefold() in _RESERVED_KEYS:
        raise CaptureUsage(f"source id {source_id!r} is reserved")


def _refuse_case_conflict(source_id: str, sources: tuple[_Source, ...]) -> None:
    folded = source_id.casefold()
    for source in sources:
        if source.id != source_id and source.id.casefold() == folded:
            raise CaptureUsage(
                f"source id {source_id!r} matches recorded source id {source.id!r} when case is ignored"
            )


def _refuse_legacy_case_conflict(sources: tuple[_Source, ...]) -> None:
    seen: dict[str, str] = {}
    for source in sources:
        folded = source.id.casefold()
        previous = seen.get(folded)
        if previous is not None and previous != source.id:
            raise CaptureUsage(
                f"source id {source.id!r} matches recorded source id {previous!r} when case is ignored"
            )
        seen[folded] = source.id


def _occurrence_path(root: Path, key: str, source_id: str) -> Path:
    if _SOURCE_ID.fullmatch(source_id) is None:
        raise CaptureUsage("source id must be a footnote slug")
    folder = root / key
    destination = folder / f"{source_id}.md"
    resolved_root = root.resolve()
    resolved = destination.resolve()
    if resolved.parent != resolved_root / key or resolved_root not in resolved.parents:
        raise CaptureUsage("source id must stay inside the key folder")
    return destination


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
        # Older records have a resource but no separate evidence.
        evidence = item.get("evidence", {"kind": "caller-account"})
        if not isinstance(evidence, dict) or not all(isinstance(v, str) for v in evidence.values()):
            raise CaptureUsage("episodic entry has malformed evidence")
        sources.append(_Source(source_id, resource, evidence))
    return tuple(sources)


def _verified(value: object) -> tuple[_Verified, ...]:
    if value is None:
        return ()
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
        details = yaml.safe_dump(
            {"resource": source.resource, "evidence": source.evidence}, sort_keys=False, default_flow_style=False
        )
        lines.append(textwrap.indent(details.rstrip("\n"), "    "))
    lines.append("generated:")
    lines.append(f"  by: {GENERATED_BY}")
    lines.append(f"  at: {_quote(entry.generated_at)}")
    if entry.verified:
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
