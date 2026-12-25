"""Propose an empirical note for each correction made twice.

Reads the live episodic and empirical bundles and writes only to the output
directory the caller names. Merging the proposal is the approval. A promoted
note cites ``episodic/<key>`` as a source, which is how a later run knows the
correction is already promoted.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

import yaml

from strata.capture import (
    _RESERVED_KEYS,
    GENERATED_BY,
    CaptureUsage,
    _citations,
    _Entry,
    _layers,
    _Source,
    _split,
    list_corrections,
)

PROMOTE_AT = 2


@dataclass(frozen=True)
class Curated:
    """One reported key. ``new`` counts sources the promoted note does not list."""

    action: str
    key: str
    count: int
    path: str = ""
    new: int = 0


def curate(config_path: str | Path, out: str | Path) -> list[Curated]:
    """Write proposed notes to ``out``. The live bundles are only read."""
    layers = _layers(config_path)
    if layers.episodic is None or layers.empirical is None:
        raise CaptureUsage("curate needs an episodic and an empirical bundle in okf-core.toml")
    target = Path(out).resolve()
    for live in (layers.episodic, layers.empirical, layers.gold):
        if live is not None and target.is_relative_to(live):
            raise CaptureUsage(f"output directory is inside a live bundle: {target}")
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise CaptureUsage(f"output directory is not empty: {target}")

    corrections = list_corrections(layers.episodic)
    promoted = _promoted(layers.empirical)
    taken = {path.stem.casefold() for path in layers.empirical.glob("*.md")}
    results: list[Curated] = []
    notes: dict[Path, str] = {}
    for entry in corrections:
        count = len(entry.sources)
        if entry.key in promoted:
            path, known = promoted[entry.key]
            new = sum(source.id not in known for source in entry.sources)
            if new and count >= PROMOTE_AT:
                note = path.relative_to(layers.project).as_posix()
                results.append(Curated("repeated after promotion", entry.key, count, note, new))
        elif count < PROMOTE_AT:
            results.append(Curated("waiting", entry.key, count))
        else:
            name = _unused(entry.key, taken)
            taken.add(name)
            destination = target / f"{name}.md"
            notes[destination] = _render_note(entry)
            results.append(Curated("proposed", entry.key, count, str(destination)))
    for destination, text in notes.items():
        target.mkdir(parents=True, exist_ok=True)
        destination.write_text(text, encoding="utf-8", newline="\n")
    return results


def format_curation(results: list[Curated]) -> str:
    """Render a curation result. The text has no correction body and no actor."""
    lines: list[str] = []
    for item in results:
        lines += [f"curate: {item.action}", f"key: {item.key}", f"count: {item.count}"]
        if item.new:
            lines.append(f"new since promotion: {item.new}")
        if item.path:
            lines.append(f"path: {item.path}")
    if not any(item.action == "proposed" for item in results):
        lines.append("curate: nothing to propose")
    return "\n".join(lines) + "\n"


def _promoted(root: Path) -> dict[str, tuple[Path, set[str]]]:
    """Map each cited episodic key to a note citing it and the source ids listed there."""
    found: dict[str, tuple[Path, set[str]]] = {}
    for path in sorted(root.rglob("*.md")):
        if path.stem in _RESERVED_KEYS:
            continue
        try:
            front, _body = _split(path.read_text(encoding="utf-8").replace("\r\n", "\n"))
            sources = yaml.safe_load(front).get("sources")
        except (CaptureUsage, OSError, UnicodeError, yaml.YAMLError, AttributeError) as exc:
            raise CaptureUsage(f"{path}: empirical note frontmatter is not readable") from exc
        cited = [item for item in sources if isinstance(item, dict)] if isinstance(sources, list) else []
        ids = {str(source.get("id")) for source in cited}
        for source in cited:
            resource = str(source.get("resource"))
            if resource.startswith("episodic/"):
                _first, known = found.setdefault(resource.removeprefix("episodic/"), (path, set()))
                known |= ids
    return found


def _unused(name: str, taken: set[str]) -> str:
    while name.casefold() in taken:
        name += "-correction"
    return name


def _render_note(entry: _Entry) -> str:
    cited = _unused(entry.key, {source.id.casefold() for source in entry.sources})
    sources = (*entry.sources, _Source(cited, f"episodic/{entry.key}"))
    front = yaml.safe_dump(
        {
            "type": "note",
            "title": entry.title,
            "description": entry.description,
            "status": "stable",
            "superseded_by": [],
            "sources": [asdict(source) for source in sources],
            "generated": {"by": GENERATED_BY, "at": entry.generated_at},
            "verified": [asdict(item) for item in entry.verified],
        },
        sort_keys=False,
        allow_unicode=True,
    )
    return f"---\n{front}---\n\n{entry.statement}{_citations(sources)}\n"
