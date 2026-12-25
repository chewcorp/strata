"""Observable init behaviour: what is added, kept and refused."""

from __future__ import annotations

import shutil
import tomllib
from pathlib import Path

import pytest

from strata.capture import CaptureUsage
from strata.init import init
from test_capture import FIXTURES, _cli, _okf, _snapshot

LAYERS = ("episodic", "empirical", "gold")


def test_fresh_project_validates_and_a_second_run_changes_nothing(tmp_path: Path) -> None:
    config = tmp_path / "okf-core.toml"
    first = _cli("init", "--config", str(config))

    assert first.returncode == 0, first.stderr
    assert first.stdout.count("init: added: ") == 6
    assert [name for name in LAYERS if f"init: created: {name}/\n" in first.stdout] == list(LAYERS)
    written = tomllib.loads(config.read_text(encoding="utf-8"))
    intended = tomllib.loads((FIXTURES / "okf-core.toml").read_text(encoding="utf-8"))
    for table in ("profiles", "bundles"):
        assert {**written[table], **intended[table]} == written[table]
    for name in LAYERS:
        shutil.copytree(FIXTURES / name, tmp_path / name, dirs_exist_ok=True)
        assert "0 errors, 0 warnings" in _okf(config, name).stderr
    before = _snapshot(tmp_path)
    second = _cli("init", "--config", str(config))
    assert second.stdout == "init: no changes\n"
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("ending", ["\n", "", "\r\n"])
def test_existing_settings_are_kept(tmp_path: Path, ending: str) -> None:
    config = tmp_path / "okf-core.toml"
    kept = (
        '# mine\n[bundles.gold]\nbundle_root = "upstream/gold"\nprofile = "house"\n\n'
        '[profiles.house]\n\n[bundles.notes]\nbundle_root = "notes"  # keep'
    ).replace("\n", ending or "\n") + ending
    config.write_bytes(kept.encode())
    init(config)

    assert config.read_bytes().startswith(kept.encode())
    bundles = tomllib.loads(config.read_text(encoding="utf-8"))["bundles"]
    assert bundles["gold"] == {"bundle_root": "upstream/gold", "profile": "house"}
    assert (tmp_path / "upstream" / "gold").is_dir()
    assert not (tmp_path / "gold").exists()
    assert init(config) == []


@pytest.mark.parametrize(
    "text",
    [
        '[bundles.episodic]\nbundle_root = "episodic"\nprofile = "other"\n',
        '[bundles.gold]\nbundle_root = "../gold"\n',
        '[bundles.notes]\nbundle_root = "empirical"\n',
        '[defaults]\nbundle_root = "empirical"\n\n[bundles.notes]\n',
        '[bundles.gold]\nbundle_root = "taken/gold"\n',
        'bundles = { notes = { bundle_root = "notes" } }\n',
        "bundles = 1\n",
        "not toml",
    ],
)
def test_conflict_stops_before_anything_is_written(tmp_path: Path, text: str) -> None:
    config = tmp_path / "okf-core.toml"
    config.write_text(text, encoding="utf-8")
    (tmp_path / "taken").write_text("a file\n", encoding="utf-8")
    before = sorted(tmp_path.rglob("*")), _snapshot(tmp_path)

    with pytest.raises(CaptureUsage):
        init(config)
    assert (sorted(tmp_path.rglob("*")), _snapshot(tmp_path)) == before
