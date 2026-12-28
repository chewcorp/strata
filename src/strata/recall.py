"""Print a project's current memory as one pack, in the project's order and within its limit.

Every bundle is only read. The order and the limit come from ``strata.toml``
beside ``okf-core.toml``, because okf refuses settings it doesn't know. Neither
has a default.
"""

from __future__ import annotations

import sqlite3
import sys
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from strata.capture import CaptureUsage, _layers, list_corrections
from strata.curate import _covered, _current_notes

SETTINGS = "strata.toml"
NO_MATCHES = "recall: no matches\n"
_LAYERS = ("empirical", "gold", "episodic")
_EMPTY = "recall: there is no memory\n"
_CHOICES = (*_LAYERS, "verified", "count")
_NEEDED = {
    "order": f"the order of the pack. Set order, a list from {', '.join(_CHOICES)}",
    "limit_characters": "the size limit of the pack. Set limit_characters, a whole number above 0",
}


@dataclass(frozen=True)
class Pack:
    """``text`` is within the project's limit. ``left_out`` names what did not fit, in order."""

    text: str
    left_out: list[str]
    episodic_keys: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Item:
    layer: str
    path: str
    title: str
    body: str
    sources: list[str]
    verified_by: list[str]
    key: str = ""
    count: int = 0
    new: tuple[str, ...] = ()


def recall(
    config_path: str | Path, *, keys: Sequence[str] = (), query: str | None = None, scopes: Sequence[str] = _LAYERS,
) -> Pack:
    """Return the selected current items that fit, in project order."""
    settings = _settings(config_path)
    if missing := unset(config_path):
        raise CaptureUsage(f"still to choose: {'; '.join(missing)}")
    order, limit = settings["order"], settings["limit_characters"]
    if not isinstance(order, list) or not order or any(name not in _CHOICES for name in order):
        raise CaptureUsage(f"order in {SETTINGS} must be a list from {', '.join(_CHOICES)}")
    if type(limit) is not int or limit < 1:
        raise CaptureUsage(f"limit_characters in {SETTINGS} must be a whole number above 0")

    if keys and query is not None:
        raise CaptureUsage("choose either keys or a query")
    items = _items(config_path, set(keys), query, set(scopes))
    items.sort(key=lambda item: (*(_rank(item, name) for name in order), item.path))
    too_small = CaptureUsage(f"limit_characters in {SETTINGS} is too small to print anything: {limit}")
    if not items:
        if keys or query is not None:
            return Pack(NO_MATCHES if len(NO_MATCHES) <= limit else "", [])
        if len(_EMPTY) > limit:
            raise too_small
        return Pack(_EMPTY, [])
    texts = [_render(item) for item in items]
    size = sum(map(len, texts))
    for kept in range(len(items), -1, -1):
        left_out = len(items) - kept
        note = f"=== left out: {left_out} of {len(items)}, over the limit ===\n" if left_out else ""
        if size + len(note) <= limit:
            included = tuple(item.key for item in items[:kept] if item.layer == "episodic")
            return Pack("".join(texts[:kept]) + note, [item.path for item in items[kept:]], included)
        size -= len(texts[kept - 1])
    raise too_small


def unset(config_path: str | Path) -> list[str]:
    """Return one line per recall setting the project still has to choose."""
    settings = _settings(config_path)
    return [f"{what}, under [recall] in {SETTINGS}" for name, what in _NEEDED.items() if name not in settings]


def _settings(config_path: str | Path) -> dict[str, Any]:
    path = Path(config_path).parent / SETTINGS
    try:
        settings = tomllib.loads(path.read_text(encoding="utf-8")).get("recall", {}) if path.exists() else {}
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise CaptureUsage(f"cannot read {path}: {exc}") from exc
    if not isinstance(settings, dict):
        raise CaptureUsage(f"recall must be a table in {path}")
    return settings


def _search(config_path: str | Path, query: str, scopes: set[str]) -> set[Path]:
    """Refresh okf's index outside the store, including all hits before packing."""
    try:
        from okf_core.config import ConfigError, load_config
        from okf_core.search import SearchConfigError, search_concepts
    except ImportError as exc:
        raise CaptureUsage("query needs okf-core 0.6.0 installed alongside strata") from exc

    hits: set[Path] = set()
    try:
        config = load_config(config_path)
        with TemporaryDirectory() as cache:
            for name in _LAYERS:
                if name not in scopes:
                    continue
                bundle = config.bundles.get(name)
                if bundle is None or not bundle.bundle_root.exists():
                    continue
                temporary = bundle.model_copy(update={"okf_cache_dir": Path(cache) / name})
                result = search_concepts(temporary, query, limit=sys.maxsize)
                for problem in result.problems:
                    raise CaptureUsage(f"{problem.path}: {problem.message}")
                hits.update(hit.path for hit in result.results)
    except (ConfigError, SearchConfigError, OSError, sqlite3.Error) as exc:
        raise CaptureUsage(f"okf search failed: {exc}") from exc
    return hits


def _items(config_path: str | Path, keys: set[str], query: str | None, scopes: set[str]) -> list[_Item]:
    layers = _layers(config_path)
    bundles = tomllib.loads(Path(config_path).read_text(encoding="utf-8"))["bundles"]
    if not scopes or not scopes.issubset(_LAYERS):
        raise CaptureUsage("choose at least one known layer")
    for name in _LAYERS:
        if name in scopes and getattr(layers, name) is None and (name in bundles or name == "empirical"):
            raise CaptureUsage(f"bundle {name!r} in okf-core.toml is missing or unusable by strata")
    all_items = not keys and query is None
    hits = _search(config_path, query, scopes) if query is not None else set()
    new: dict[Path, list[str]] = {}
    items: list[_Item] = []
    if "episodic" in scopes and layers.episodic is not None:
        covered = _covered(layers.empirical) if "empirical" in scopes else {}
        for entry in list_corrections(layers.episodic):
            path = layers.episodic / entry.key
            if not path.is_dir():
                path = layers.episodic / f"{entry.key}.md"
            selected = all_items or entry.key in keys or path in hits
            matched = {source.id for source in entry.sources if path / f"{source.id}.md" in hits}
            if entry.key in covered:
                notes, known = covered[entry.key]
                if selected:
                    hits.add(notes[0])
                hits.update(known.get(source_id, notes[0]) for source_id in matched)
                for source in entry.sources:
                    if source.id not in known:
                        for note in notes:
                            new.setdefault(note, []).append(f"{entry.key}/{source.id}")
                continue
            if not selected and not matched:
                continue
            items.append(_Item(
                layer="episodic",
                key=entry.key,
                path=path.relative_to(layers.project).as_posix(),
                title=entry.title,
                body=entry.statement,
                sources=[f"{source.id}: {source.resource}" for source in entry.sources],
                verified_by=[item.by for item in entry.verified],
                count=len(entry.sources),
            ))
    items += [
        _Item(
            layer=layer,
            new=tuple(new.get(path, ())),
            path=path.relative_to(layers.project).as_posix(),
            title=str(data.get("title", path.stem)),
            body=body or str(data.get("description", "")),
            sources=[_source(source) for source in _listed(data.get("sources"))],
            verified_by=[
                str(item["by"]) for item in _listed(data.get("verified")) if isinstance(item, dict) and "by" in item
            ],
        )
        for layer, root in (("empirical", layers.empirical), ("gold", layers.gold))
        if layer in scopes and root is not None
        for path, data, body in _current_notes(root)
        if all_items or path in hits or path.relative_to(root).with_suffix("").as_posix() in keys
    ]
    return items


def _listed(value: object) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _source(source: object) -> str:
    if not isinstance(source, dict):
        return str(source)
    return ": ".join(str(value) for value in (source.get("id", source.get("title")), source.get("resource")) if value)


def _rank(item: _Item, name: str) -> int:
    """Sort what ``name`` asks for first."""
    if name == "count":
        return -item.count
    if name == "verified":
        return not any(by.startswith("human:") for by in item.verified_by)
    return item.layer != name


def _render(item: _Item) -> str:
    # The bundle has the layer's name in the one layout strata supports.
    lines = [
        f"=== {item.path} ===",
        f"title: {item.title}",
        f"layer: {item.layer}",
        f"bundle: {item.layer}",
        f"verified by: {', '.join(item.verified_by) or 'nobody'}",
    ]
    if item.layer == "episodic":
        lines.append(f"count: {item.count}")
    if item.new:
        lines.append(f"new since note: {len(item.new)}")
        lines.extend(f"- {address}" for address in item.new)
    lines += ["sources:", *(f"- {source}" for source in item.sources)] if item.sources else ["sources: none"]
    return "\n".join([*lines, "", item.body, "", ""])
