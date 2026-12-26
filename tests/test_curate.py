"""Observable curation behaviour: what is proposed, and what is never touched."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from strata.capture import CaptureUsage, load_correction
from strata.curate import curate
from test_capture import (
    _cli,
    _document,
    _explicit,
    _legacy_specimen,
    _okf,
    _project,
    _replace,
    _snapshot,
    correct,
)

KEY = "stacked-pr-merge-base"


def _record(config: Path, key: str, *source_ids: str, **changes: str) -> None:
    for source_id in source_ids:
        call = _replace(_explicit(), key=key, source_id=source_id, **changes)
        correct(config, call)


def _actions(config: Path, out: Path) -> dict[str, str]:
    return {item.key: item.action for item in curate(config, out)}


def test_proposal_is_applied_then_repeated(tmp_path: Path) -> None:
    config = _project(tmp_path / "live", seed=True)
    statement = 'Quote "exactly": keep `[^x]`, #hash and café — as typed.'
    _record(config, "exact-text", "one", "two", statement=statement, title="No")
    _record(config, "only-once", "one")
    before = _snapshot(tmp_path / "live", dotfiles=True)
    out = tmp_path / "proposal" / "empirical"
    result = _cli("curate", "--config", str(config), "--out", str(out))

    assert result.returncode == 0, result.stderr
    assert "curate: waiting\nkey: only-once\ncount: 1\n" in result.stdout
    assert "nothing to propose" not in result.stdout
    assert statement not in result.stdout
    assert _snapshot(tmp_path / "live", dotfiles=True) == before
    assert sorted(path.name for path in out.iterdir()) == ["exact-text.md", f"{KEY}.md"]
    front, body = _document(out / "exact-text.md")
    entry = load_correction(tmp_path / "live" / "episodic", "exact-text")
    assert body == f"{statement}[^one][^two][^exact-text]\n"
    assert front["title"] == "No"
    assert front["generated"] == {"by": "process:strata-capture", "at": entry.generated_at}
    assert front["verified"] == [{"by": item.by, "at": item.at} for item in entry.verified]
    assert [source["id"] for source in front["sources"]] == ["one", "two", "exact-text"]
    assert front["sources"][-1]["resource"] == "episodic/exact-text"

    proposed = shutil.copy(config, tmp_path / "proposal")
    validation = _okf(Path(proposed), "empirical")
    assert "0 errors, 0 warnings" in validation.stderr, validation.stdout

    shutil.copytree(out, tmp_path / "live" / "empirical", dirs_exist_ok=True)
    assert "0 errors, 0 warnings" in _okf(config, "empirical").stderr
    again = _cli("curate", "--config", str(config), "--out", str(tmp_path / "again"))
    assert "curate: nothing to propose\n" in again.stdout
    assert "proposed" not in again.stdout
    assert "repeated" not in again.stdout
    assert not (tmp_path / "again").exists()

    _record(config, KEY, "third-time")
    repeated = _cli("curate", "--config", str(config), "--out", str(tmp_path / "again"))
    assert (
        f"curate: repeated after promotion\nkey: {KEY}\ncount: 3\n"
        f"new since promotion: 1\npath: empirical/{KEY}.md\n"
    ) in repeated.stdout
    assert "curate: nothing to propose\n" in repeated.stdout


def _promote(config: Path, out: Path) -> None:
    curate(config, out)
    shutil.copytree(out, config.parent / "empirical", dirs_exist_ok=True)


def test_repeat_with_the_key_as_its_source_id_is_reported(tmp_path: Path) -> None:
    config = _project(tmp_path / "live")
    _record(config, "aa", "one", "two")
    _promote(config, tmp_path / "out")
    _record(config, "aa", "aa")

    assert [(item.action, item.new) for item in curate(config, tmp_path / "again")] == [
        ("repeated after promotion", 1)
    ]


def test_source_id_shared_by_merged_corrections_is_reported(tmp_path: Path) -> None:
    config = _project(tmp_path / "live")
    _record(config, "aa", "one", "two")
    _record(config, "bb", "three", "four")
    _promote(config, tmp_path / "out")
    notes = [tmp_path / "live" / "empirical" / f"{key}.md" for key in ("aa", "bb")]
    (front, body), (other, _body) = map(_document, notes)
    front["sources"] += other["sources"]
    notes[0].write_text(f"---\n{yaml.safe_dump(front)}---\n\n{body}[^three][^four][^bb]\n", encoding="utf-8")
    notes[1].unlink()
    assert "0 errors, 0 warnings" in _okf(config, "empirical").stderr
    assert _actions(config, tmp_path / "again") == {}
    _record(config, "aa", "three")

    assert _actions(config, tmp_path / "again") == {"aa": "repeated after promotion"}


def test_source_text_naming_another_correction_does_not_promote_it(tmp_path: Path) -> None:
    config = _project(tmp_path / "live")
    _record(config, "aa", "one", "two", source_resource="episodic/bb")
    _record(config, "bb", "one")
    _promote(config, tmp_path / "out")
    assert _actions(config, tmp_path / "again") == {"bb": "waiting"}
    _record(config, "bb", "two")

    assert _actions(config, tmp_path / "again") == {"bb": "proposed"}


def test_old_layout_and_differing_text_use_the_reported_correction(tmp_path: Path) -> None:
    config = _project(tmp_path / "live")
    episodic = tmp_path / "live" / "episodic"
    (episodic / f"{KEY}.md").write_text(_legacy_specimen(), encoding="utf-8")
    _record(config, "differs", "late", "early")
    early = episodic / "differs" / "early.md"
    text = early.read_text(encoding="utf-8").replace("Check the base before merging.", "Earliest text.")
    early.write_text(text.replace("2026-11-21", "2026-11-20", 1), encoding="utf-8")
    before = _snapshot(tmp_path / "live", dotfiles=True)

    assert _actions(config, tmp_path / "out") == {KEY: "proposed", "differs": "proposed"}
    for key in (KEY, "differs"):
        entry = load_correction(episodic, key)
        assert _document(tmp_path / "out" / f"{key}.md")[1].startswith(entry.statement + "[^")
    assert "Earliest text." in (tmp_path / "out" / "differs.md").read_text(encoding="utf-8")
    assert _snapshot(tmp_path / "live", dotfiles=True) == before


def test_names_already_in_use_are_not_reused(tmp_path: Path) -> None:
    config = _project(tmp_path / "live")
    _record(config, KEY, KEY, "other")
    note = tmp_path / "live" / "empirical" / f"{KEY}.md"
    shutil.copy(tmp_path / "live" / "episodic" / KEY / "other.md", note)

    assert _actions(config, tmp_path / "out") == {KEY: "proposed"}
    front, _body = _document(tmp_path / "out" / f"{KEY}-correction.md")
    ids = [source["id"] for source in front["sources"]]
    assert sorted(ids) == sorted([KEY, "other", f"{KEY}-correction"])


@pytest.mark.parametrize("out", ["episodic", "empirical/new", "gold/new", "used"])
def test_output_directory_must_be_new_and_outside_live_bundles(tmp_path: Path, out: str) -> None:
    config = _project(tmp_path, seed=True, gold=True)
    (tmp_path / "used").mkdir()
    (tmp_path / "used" / f"{KEY}.md").write_text("mine\n", encoding="utf-8")
    before = _snapshot(tmp_path, dotfiles=True)
    result = _cli("curate", "--config", str(config), "--out", str(tmp_path / out))

    assert result.returncode == 2
    assert "output directory is" in result.stderr
    assert _snapshot(tmp_path, dotfiles=True) == before


def test_unreadable_empirical_note_stops_the_run(tmp_path: Path) -> None:
    config = _project(tmp_path, seed=True)
    bad = tmp_path / "empirical" / "bad.md"
    bad.write_text("no frontmatter\n", encoding="utf-8")

    with pytest.raises(CaptureUsage, match="bad.md"):
        curate(config, tmp_path / "out")
    assert not (tmp_path / "out").exists()
