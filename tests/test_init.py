"""Observable init behaviour: what is added, kept and refused."""

from __future__ import annotations

import shutil
import tomllib
from pathlib import Path

import pytest

from strata.capture import CaptureUsage
from strata.init import init
from test_capture import FIXTURES, RC1, _cli, _okf, _snapshot

LAYERS = ("episodic", "empirical", "gold")


def test_fresh_project_validates_and_a_second_run_changes_nothing(tmp_path: Path) -> None:
    config = tmp_path / "okf-core.toml"
    first = _cli("init", "--config", str(config))

    assert first.returncode == 0, first.stderr
    assert first.stdout.count("init: added: ") == 6
    assert [name for name in LAYERS if f"init: created: {name}/\n" in first.stdout] == list(LAYERS)
    written = tomllib.loads(config.read_text(encoding="utf-8"))
    intended = tomllib.loads((FIXTURES / "okf-core.toml").read_text(encoding="utf-8"))
    assert {**written["bundles"], **intended["bundles"]} == written["bundles"]
    for name in LAYERS:
        assert "0 errors, 0 warnings" in _okf(config, name).stderr
    assert "verified" not in config.read_text(encoding="utf-8")
    for name in ("episodic", "empirical"):
        assert first.stdout.count(f"under [profiles.{name}]\n") == 1
    before = _snapshot(tmp_path)
    second = _cli("init", "--config", str(config))
    assert second.stdout.startswith("init: no changes\ninit: still to choose: ")
    assert _snapshot(tmp_path) == before

    stopped = _cli("correct", "--config", str(config), "--replay", str(RC1))
    assert stopped.returncode == 2 and "[profiles.episodic]" in stopped.stderr
    text = config.read_text(encoding="utf-8").replace('  "generated",\n', '  "generated",\n  "verified",\n')
    config.write_text(text, encoding="utf-8")
    for name in LAYERS:
        shutil.copytree(FIXTURES / name, tmp_path / name, dirs_exist_ok=True)
        assert "0 errors, 0 warnings" in _okf(config, name).stderr
    head, order, limit = _cli("init", "--config", str(config)).stdout.splitlines()
    assert head == "init: no changes" and "Set order" in order and "Set limit_characters" in limit
    shutil.copy(FIXTURES / "strata.toml", tmp_path)
    assert _cli("init", "--config", str(config)).stdout == "init: no changes\n"
    assert config.read_text(encoding="utf-8") == text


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


def test_an_unreadable_strata_toml_stops_before_anything_is_written(tmp_path: Path) -> None:
    (tmp_path / "strata.toml").write_text("not toml", encoding="utf-8")
    result = _cli("init", "--config", str(tmp_path / "okf-core.toml"))
    assert result.returncode == 2 and "cannot read" in result.stderr
    assert [path.name for path in tmp_path.iterdir()] == ["strata.toml"]
