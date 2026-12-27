"""Add the episodic, empirical and gold bundles to a project's okf-core.toml.

Missing tables are appended to the end of the file, so what is already there
stays byte for byte. Everything is checked before anything is written. Whether
``verified`` is needed is the project's choice, so the profiles leave it out.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from strata.capture import CaptureUsage, _layers_from, _root_under, _verifier_required
from strata.recall import unset as recall_unset

# Gold is written upstream, so its profile asks for nothing beyond okf's own checks.
_PROFILES = {
    "episodic": """[profiles.episodic]
optional_frontmatter = ["invocations"]
required_frontmatter = [
  "sources",
  "generated",
  "status",
  "superseded_by",
  "count",
  "key",
]
""",
    "empirical": """[profiles.empirical]
required_frontmatter = [
  "sources",
  "generated",
  "status",
  "superseded_by",
]
""",
    "gold": "[profiles.gold]\n",
}


def init(config_path: str | Path) -> list[str]:
    """Add what is missing and return one line per change, or change nothing."""
    path = Path(config_path)
    project = path.parent.resolve()
    if not project.is_dir():
        raise CaptureUsage(f"project folder does not exist: {project}")
    try:
        text = path.read_bytes().decode("utf-8") if path.exists() else ""
        data = tomllib.loads(text)
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise CaptureUsage(f"cannot read {path}: {exc}") from exc

    profiles, bundles = data.get("profiles", {}), data.get("bundles", {})
    if not isinstance(profiles, dict) or not isinstance(bundles, dict):
        raise CaptureUsage(f"profiles and bundles must be tables in {path}")
    defaults = data.get("defaults")
    inherited = defaults.get("bundle_root") if isinstance(defaults, dict) else None
    tables = {f"profiles.{name}": _PROFILES[name] for name in _PROFILES if name not in profiles}
    for name in _PROFILES:
        if name in bundles:
            continue
        for other, spec in bundles.items():
            if isinstance(spec, dict) and _root_under(project, spec.get("bundle_root", inherited)) == project / name:
                raise CaptureUsage(f"bundle {other!r} already uses the folder {name}")
        tables[f"bundles.{name}"] = f'[bundles.{name}]\nbundle_root = "{name}"\nprofile = "{name}"\n'

    added = "\n".join(tables.values())
    if text and added:
        added = ("\n" if text.endswith("\n") else "\n\n") + added
    try:
        layers = _layers_from(project, tomllib.loads(text + added))
    except tomllib.TOMLDecodeError as exc:
        raise CaptureUsage(f"cannot add tables to {path}: {exc}") from exc
    folders: list[Path] = []
    for name in _PROFILES:
        root = getattr(layers, name)
        if root is None:
            raise CaptureUsage(f"bundle {name!r} in {path} has a profile or folder strata cannot use")
        if any(place.exists() and not place.is_dir() for place in (root, *root.parents)):
            raise CaptureUsage(f"bundle {name!r} needs a folder, but a file is in the way: {root}")
        if not root.exists():
            folders.append(root)
    recall_unset(path)  # An unreadable strata.toml stops here, before anything is written.

    for root in folders:
        root.mkdir(parents=True, exist_ok=True)
    if added:
        with path.open("a", encoding="utf-8", newline="") as handle:
            handle.write(added)
    return [f"added: [{table}]" for table in tables] + [
        f"created: {root.relative_to(project).as_posix()}/" for root in folders
    ]


def unset(config_path: str | Path) -> list[str]:
    """Return one line per setting the project still has to choose."""
    data = tomllib.loads(Path(config_path).read_text(encoding="utf-8"))
    return [
        f'still to choose: whether {what} needs a verifier. Add "verified" to required_frontmatter '
        f"(needed) or optional_frontmatter (not needed) under [profiles.{name}]"
        for name, what in (("episodic", "a correction"), ("empirical", "an empirical note"))
        if _verifier_required(data, name) is None
    ] + [f"still to choose: {line}" for line in recall_unset(config_path)]
