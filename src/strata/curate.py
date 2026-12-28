"""List corrections and propose new or superseding changes to empirical notes.

The live bundles are only read. Copies go to the output directory the caller
names, with the recorded text as it is. A note covers a correction when one of
its sources has ``resource: episodic/<key>``. Each copied source also names its
own record in ``occurrence``, so a later run can count what the note lacks.
"""

from __future__ import annotations

from collections.abc import Collection, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from strata.capture import (
    _RESERVED_KEYS,
    CaptureUsage,
    _citations,
    _clock,
    _Entry,
    _Layers,
    _layers,
    _ranked,
    _Source,
    _split,
    list_corrections,
)

CURATED_BY = "process:strata-curate"
_EPISODIC = "episodic/"
# okf's third status, deprecated, withdraws a note. An unknown one doesn't count, so it hides nothing.
_CURRENT = ("draft", "stable")


@dataclass(frozen=True)
class Listed:
    """One correction. ``new`` counts occurrences that the notes citing it don't list."""

    key: str
    count: int
    note: str = ""
    new: int = 0
    copied: str = ""


def curate(
    config_path: str | Path,
    *,
    out: str | Path | None = None,
    keys: Collection[str] = (),
    from_count: int | None = None,
) -> list[Listed]:
    """List every correction. Copy the named keys, or those with at least ``from_count``, to ``out``."""
    layers = _layers(config_path)
    if layers.episodic is None or layers.empirical is None:
        raise CaptureUsage("curate needs an episodic and an empirical bundle in okf-core.toml")
    if keys and from_count is not None:
        raise CaptureUsage("pass either the keys to copy or the count to copy from")
    if from_count is not None and from_count < 1:
        raise CaptureUsage("the count to copy from must be at least 1")
    copying = bool(keys) or from_count is not None
    if copying != (out is not None):
        raise CaptureUsage("copying needs an output directory, and either the keys or a count to copy from")

    corrections = list_corrections(layers.episodic)
    if missing := sorted(set(keys) - {entry.key for entry in corrections}):
        raise CaptureUsage(f"no correction has the key {', '.join(missing)}")
    target = _output(layers, out) if out is not None else None

    covered = _covered(layers.empirical)
    taken = {path.stem.casefold() for path in layers.empirical.glob("*.md")}
    results: list[Listed] = []
    notes: dict[Path, str] = {}
    for entry in corrections:
        count = len(entry.sources)
        note, new, copied = "", 0, ""
        if entry.key in covered:
            paths, known = covered[entry.key]
            note = paths[0].relative_to(layers.project).as_posix()
            new = sum(source.id not in known for source in entry.sources)
        if target is not None and (entry.key in keys or (from_count is not None and count >= from_count)):
            name = _unused(entry.key, taken)
            taken.add(name)
            copied = str(target / f"{name}.md")
            notes[Path(copied)] = _render_note(entry, _ranked(layers.episodic, entry.key))
        results.append(Listed(entry.key, count, note, new, copied))
    for destination, text in notes.items():
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(text, encoding="utf-8", newline="\n")
    return results


def _output(layers: _Layers, out: str | Path) -> Path:
    target = Path(out).resolve()
    for live in (layers.episodic, layers.empirical, layers.gold):
        if live is not None and target.is_relative_to(live):
            raise CaptureUsage(f"output directory is inside a live bundle: {target}")
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise CaptureUsage(f"output directory is not empty: {target}")
    return target


def supersede(config_path: str | Path, old: str, new: str, *, out: str | Path) -> Path:
    """Propose a replacement by copying only the outdated note, at its original relative path."""
    layers = _layers(config_path)
    root = layers.empirical
    if root is None:
        raise CaptureUsage("superseding needs an empirical bundle in okf-core.toml")
    target = _output(layers, out)
    if old == new:
        raise CaptureUsage("a note cannot supersede itself")
    notes = {}
    for path, data, body in _current_notes(root):
        name = path.relative_to(root).with_suffix("").as_posix()
        if name in (old, new):
            notes[name] = path, data, body
    for name in (old, new):
        if name not in notes:
            raise CaptureUsage(f"no current empirical note named {name}")
    path, data, body = notes[old]
    data.update(status="deprecated", superseded_by=[new])
    front = yaml.safe_dump(data, sort_keys=False, allow_unicode=False)
    destination = target / path.relative_to(root)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(f"---\n{front}---\n\n{body}\n", encoding="utf-8", newline="\n")
    return destination


def format_listing(results: list[Listed]) -> str:
    """Render one line per correction. The text has no correction body and no actor."""
    lines = []
    for item in results:
        line = f"listed: {item.key}  count: {item.count}  note: {item.note or 'none'}"
        if item.note:
            line += f"  new since note: {item.new}"
        if item.copied:
            line += f"  copied: {item.copied}"
        lines.append(line + "\n")
    return "".join(lines) or "listed: no corrections\n"


def _current_notes(root: Path) -> Iterator[tuple[Path, dict[str, Any], str]]:
    """Yield the path, frontmatter and body of each note that is neither withdrawn nor superseded."""
    for path in sorted(root.rglob("*.md")):
        if path.stem in _RESERVED_KEYS:
            continue
        try:
            front, body = _split(path.read_text(encoding="utf-8").replace("\r\n", "\n"))
            data = yaml.safe_load(front)
            current = not data.get("superseded_by") and data.get("status", "stable") in _CURRENT
        except (CaptureUsage, OSError, UnicodeError, yaml.YAMLError, AttributeError) as exc:
            raise CaptureUsage(f"{path}: note frontmatter is not readable") from exc
        if current:
            yield path, data, body


def _covered(root: Path) -> dict[str, tuple[list[Path], dict[str, Path]]]:
    """Keep all covering notes per key and the first such note citing each source."""
    found: dict[str, tuple[list[Path], dict[str, Path]]] = {}
    for path, data, _body in _current_notes(root):
        sources = data.get("sources")
        keys: set[str] = set()
        ids: set[str] = set()
        records: dict[str, set[str]] = {}
        for source in sources if isinstance(sources, list) else []:
            if not isinstance(source, dict):
                continue
            # A copied source's resource is free text, so its occurrence is read instead.
            address = str(source.get("occurrence", source.get("resource")))
            if not address.startswith(_EPISODIC):
                ids.add(str(source.get("id")))
                continue
            key, _slash, source_id = address.removeprefix(_EPISODIC).partition("/")
            if source_id:
                records.setdefault(key, set()).add(source_id.removesuffix(".md"))
            else:
                keys.add(key)
        for key in keys:
            paths, known = found.setdefault(key, ([], {}))
            paths.append(path)
            for source_id in records.get(key, set()) | ids:
                known.setdefault(source_id, path)
    return found


def _unused(name: str, taken: set[str]) -> str:
    while name.casefold() in taken:
        name += "-correction"
    return name


def _render_note(entry: _Entry, occurrences: list[_Entry]) -> str:
    address = f"{_EPISODIC}{entry.key}"
    marker = _Source(_unused(entry.key, {source.id.casefold() for source in entry.sources}), address)
    sources: dict[str, dict[str, object]] = {}
    paragraphs: list[str] = []
    for occurrence in occurrences:
        fresh = tuple(source for source in occurrence.sources if source.id not in sources)
        for source in fresh:
            sources[source.id] = {
                "id": source.id,
                "resource": source.resource,
                "evidence": source.evidence,
                "occurrence": f"{address}/{source.id}",
                "title": occurrence.title,
                "description": occurrence.description,
            }
        if fresh:
            paragraphs.append(occurrence.statement + _citations(fresh))
    front = yaml.safe_dump(
        {
            "type": "note",
            "title": entry.title,
            "description": entry.description,
            "status": "stable",
            "superseded_by": [],
            "sources": [*sources.values(), {"id": marker.id, "resource": marker.resource}],
            "generated": {"by": CURATED_BY, "at": _clock("")},
        },
        sort_keys=False,
        # Escape U+0085 in excerpts so YAML readers don't fold it into a space.
        allow_unicode=False,
    )
    body = "\n\n".join([*paragraphs, f"Copied from `{address}`.{_citations((marker,))}"])
    return f"---\n{front}---\n\n{body}\n"
