"""Print a project's current memory as one pack, in the project's order and within its limit.

Every bundle is only read. The order and the limit come from ``strata.toml``
beside ``okf-core.toml``, because okf refuses settings it doesn't know. Neither
has a default.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from strata.capture import CaptureUsage, _layers, list_corrections
from strata.curate import _covered, _current_notes

SETTINGS = "strata.toml"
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


@dataclass(frozen=True)
class _Item:
    layer: str
    path: str
    title: str
    body: str
    sources: list[str]
    verified_by: list[str]
    count: int = 0


def recall(config_path: str | Path) -> Pack:
    """Read every current note and correction, and return those that fit."""
    settings = _settings(config_path)
    if missing := unset(config_path):
        raise CaptureUsage(f"still to choose: {'; '.join(missing)}")
    order, limit = settings["order"], settings["limit_characters"]
    if not isinstance(order, list) or not order or any(name not in _CHOICES for name in order):
        raise CaptureUsage(f"order in {SETTINGS} must be a list from {', '.join(_CHOICES)}")
    if type(limit) is not int or limit < 1:
        raise CaptureUsage(f"limit_characters in {SETTINGS} must be a whole number above 0")

    items = sorted(_items(config_path), key=lambda item: (*(_rank(item, name) for name in order), item.path))
    too_small = CaptureUsage(f"limit_characters in {SETTINGS} is too small to print anything: {limit}")
    if not items:
        if len(_EMPTY) > limit:
            raise too_small
        return Pack(_EMPTY, [])
    texts = [_render(item) for item in items]
    size = sum(map(len, texts))
    for kept in range(len(items), -1, -1):
        left_out = len(items) - kept
        note = f"=== left out: {left_out} of {len(items)}, over the limit ===\n" if left_out else ""
        if size + len(note) <= limit:
            return Pack("".join(texts[:kept]) + note, [item.path for item in items[kept:]])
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


def _items(config_path: str | Path) -> list[_Item]:
    layers = _layers(config_path)
    bundles = tomllib.loads(Path(config_path).read_text(encoding="utf-8"))["bundles"]
    for name in _LAYERS:
        if getattr(layers, name) is None and (name in bundles or name == "empirical"):
            raise CaptureUsage(f"bundle {name!r} in okf-core.toml is missing or unusable by strata")
    items = [
        _Item(
            layer=layer,
            path=path.relative_to(layers.project).as_posix(),
            title=str(data.get("title", path.stem)),
            body=body or str(data.get("description", "")),
            sources=[_source(source) for source in _listed(data.get("sources"))],
            verified_by=[
                str(item["by"]) for item in _listed(data.get("verified")) if isinstance(item, dict) and "by" in item
            ],
        )
        for layer, root in (("empirical", layers.empirical), ("gold", layers.gold))
        if root is not None
        for path, data, body in _current_notes(root)
    ]
    if layers.episodic is not None:
        covered = _covered(layers.empirical)
        folder = layers.episodic.relative_to(layers.project).as_posix()
        items += [
            _Item(
                layer="episodic",
                path=f"{folder}/{entry.key}" + ("" if (layers.episodic / entry.key).is_dir() else ".md"),
                title=entry.title,
                body=entry.statement,
                sources=[f"{source.id}: {source.resource}" for source in entry.sources],
                verified_by=[item.by for item in entry.verified],
                count=len(entry.sources),
            )
            for entry in list_corrections(layers.episodic)
            if entry.key not in covered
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
    lines += ["sources:", *(f"- {source}" for source in item.sources)] if item.sources else ["sources: none"]
    return "\n".join([*lines, "", item.body, "", ""])
