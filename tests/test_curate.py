"""Observable curation behaviour: what is listed, what is copied, and what is never touched."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from strata.capture import CaptureUsage
from strata.curate import curate
from test_capture import (
    FIXTURES,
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
        correct(config, _replace(_explicit(), key=key, source_id=source_id, **changes))


def _listed(config: Path) -> dict[str, tuple[int, str, int]]:
    return {item.key: (item.count, item.note, item.new) for item in curate(config)}


def _adopt(config: Path, out: Path, *keys: str) -> None:
    curate(config, out=out, keys=keys)
    shutil.copytree(out, config.parent / "empirical", dirs_exist_ok=True)


def _hand_note(config: Path, name: str, *sources: dict[str, str], kind: str = "note") -> None:
    front = {
        "type": kind, "title": name, "description": "Written by hand.", "status": "stable", "superseded_by": [],
        "sources": list(sources), "generated": {"by": "human:ann", "at": "2026-12-01T00:00:00Z"},
    }
    cited = "".join(f"[^{source['id']}]" for source in sources)
    text = f"---\n{yaml.safe_dump(front, sort_keys=False)}---\n\nBy hand.{cited}\n"
    (config.parent / "empirical" / f"{name}.md").write_text(text, encoding="utf-8")
    assert "0 errors, 0 warnings" in _okf(config, "empirical").stderr


def test_default_run_lists_every_correction_and_writes_nothing(tmp_path: Path) -> None:
    config = _project(tmp_path, seed=True)
    _record(config, "only-once", "one", statement="Recorded text.")
    before = _snapshot(tmp_path, dotfiles=True)
    result = _cli("curate", "--config", str(config))

    assert result.returncode == 0, result.stderr
    assert result.stdout == f"listed: only-once  count: 1  note: none\nlisted: {KEY}  count: 2  note: none\n"
    assert _snapshot(tmp_path, dotfiles=True) == before


def test_named_correction_is_copied_adopted_and_repeated(tmp_path: Path) -> None:
    config = _project(tmp_path / "live", seed=True)
    statement = 'Quote "exactly": keep `[^x]`, #hash and café — as typed.'
    _record(config, "exact-text", "one", statement=statement, title="No [^nowhere]", at="2026-12-01T00:00:00Z")
    _record(config, "exact-text", "two", statement="Said another way.", title="Yes", at="2026-12-02T00:00:00Z")
    _record(config, "only-once", "one")
    before = _snapshot(tmp_path / "live", dotfiles=True)
    out = tmp_path / "copies" / "empirical"
    result = _cli("curate", "--config", str(config), "--out", str(out), "--key", "exact-text", "--key", "only-once")

    assert result.returncode == 0, result.stderr
    assert f"listed: exact-text  count: 2  note: none  copied: {out / 'exact-text.md'}\n" in result.stdout
    assert statement not in result.stdout
    assert _snapshot(tmp_path / "live", dotfiles=True) == before
    assert sorted(path.name for path in out.iterdir()) == ["exact-text.md", "only-once.md"]
    front, body = _document(out / "exact-text.md")
    assert body == f"{statement}[^one]\n\nSaid another way.[^two]\n\nCopied from `episodic/exact-text`.[^exact-text]\n"
    assert "verified" not in front
    assert front["title"] == "No [^nowhere]"
    assert [source.get("title") for source in front["sources"]] == ["No [^nowhere]", "Yes", None]
    assert front["sources"][-1] == {"id": "exact-text", "resource": "episodic/exact-text"}

    shutil.copytree(out, tmp_path / "live" / "empirical", dirs_exist_ok=True)
    assert "0 errors, 0 warnings" in _okf(config, "empirical").stderr
    assert _listed(config)["exact-text"] == (2, "empirical/exact-text.md", 0)
    _record(config, "exact-text", "three")
    again = _cli("curate", "--config", str(config))
    assert "listed: exact-text  count: 3  note: empirical/exact-text.md  new since note: 1\n" in again.stdout


def test_count_copies_only_corrections_that_reach_it(tmp_path: Path) -> None:
    config = _project(tmp_path / "live")
    _record(config, "once", "one")
    _record(config, "twice", "one", "two")
    _record(config, "thrice", "one", "two", "three")
    result = _cli("curate", "--config", str(config), "--out", str(tmp_path / "out"), "--from-count", "3")

    assert result.returncode == 0, result.stderr
    assert [path.name for path in (tmp_path / "out").iterdir()] == ["thrice.md"]


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--out", "out", "--key", KEY, "--key", "absent"], "no correction has the key absent"),
        (["--out", "out"], "copying needs"),
        (["--supersede", "old", "new"], "needs --out"),
        (["--supersede", "old", "new", "--out", "empirical/new"], "output directory is"),
        (["--supersede", "old", "new", "--key", KEY], "not allowed with"),
        (["--key", KEY], "copying needs"),
        (["--out", "out", "--from-count", "0"], "at least 1"),
        (["--out", "out", "--key", KEY, "--from-count", "2"], "not allowed with"),
        (["--out", "episodic", "--key", KEY], "output directory is"),
        (["--out", "empirical/new", "--key", KEY], "output directory is"),
        (["--out", "gold/new", "--key", KEY], "output directory is"),
        (["--out", "used", "--key", KEY], "output directory is"),
    ],
)
def test_refused_calls_write_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, args: list[str], message: str
) -> None:
    config = _project(tmp_path, seed=True, gold=True)
    (tmp_path / "used").mkdir()
    (tmp_path / "used" / f"{KEY}.md").write_text("mine\n", encoding="utf-8")
    before = _snapshot(tmp_path, dotfiles=True)
    monkeypatch.chdir(tmp_path)
    result = _cli("curate", "--config", str(config), *args)

    assert result.returncode == 2
    assert message in result.stderr
    assert _snapshot(tmp_path, dotfiles=True) == before


@pytest.mark.parametrize("suffix", ["", ".md"])
def test_citing_one_occurrence_does_not_cover_the_correction(tmp_path: Path, suffix: str) -> None:
    config = _project(tmp_path)
    _record(config, "aa", "one", "two")
    _hand_note(config, "partial", {"id": "one", "resource": f"episodic/aa/one{suffix}"})
    assert _listed(config) == {"aa": (2, "", 0)}


def test_hand_written_note_without_occurrence_raises_no_false_count(tmp_path: Path) -> None:
    config = _project(tmp_path)
    _record(config, "aa", "one", "two")
    ids = [{"id": name, "resource": "Said in review."} for name in ("one", "two")]
    _hand_note(config, "by-hand", *ids, {"id": "all", "resource": "episodic/aa"})
    assert _listed(config) == {"aa": (2, "empirical/by-hand.md", 0)}
    _record(config, "aa", "three")
    assert _listed(config) == {"aa": (3, "empirical/by-hand.md", 1)}


def test_replaced_note_no_longer_covers_the_correction(tmp_path: Path) -> None:
    config = _project(tmp_path)
    _record(config, "aa", "one", "two")
    whole, one, two = ({"id": name, "resource": text} for name, text in (("k", "episodic/aa"), ("one", "x"), ("two", "x")))
    _hand_note(config, "first", whole, one, two)
    assert _listed(config) == {"aa": (2, "empirical/first.md", 0)}
    note = tmp_path / "empirical" / "first.md"
    note.write_text(note.read_text(encoding="utf-8").replace("superseded_by: []", "superseded_by: [newer]"), encoding="utf-8")
    assert _listed(config) == {"aa": (2, "", 0)}
    _hand_note(config, "newer", whole, one)
    assert _listed(config) == {"aa": (2, "empirical/newer.md", 1)}


@pytest.mark.parametrize(
    ("status", "covers"), [("draft", True), ("stable", True), ("deprecated", False), ("retired", False)]
)
def test_only_a_draft_or_stable_note_covers_the_correction(tmp_path: Path, status: str, covers: bool) -> None:
    config = _project(tmp_path)
    _record(config, "aa", "one")
    _hand_note(config, "note", {"id": "k", "resource": "episodic/aa"}, {"id": "one", "resource": "x"})
    note = tmp_path / "empirical" / "note.md"
    note.write_text(note.read_text(encoding="utf-8").replace("status: stable", f"status: {status}"), encoding="utf-8")
    assert _listed(config) == {"aa": (1, "empirical/note.md" if covers else "", 0)}


def test_repeat_with_the_key_as_its_source_id_is_listed(tmp_path: Path) -> None:
    config = _project(tmp_path / "live")
    _record(config, "aa", "one", "two")
    _adopt(config, tmp_path / "out", "aa")
    _record(config, "aa", "aa")
    assert _listed(config)["aa"] == (3, "empirical/aa.md", 1)


def test_source_id_shared_by_merged_copies_is_listed(tmp_path: Path) -> None:
    config = _project(tmp_path / "live")
    _record(config, "aa", "one", "two")
    _record(config, "bb", "three", "four")
    _adopt(config, tmp_path / "out", "aa", "bb")
    notes = [tmp_path / "live" / "empirical" / f"{key}.md" for key in ("aa", "bb")]
    (front, body), (other, _body) = map(_document, notes)
    front["sources"] += other["sources"]
    notes[0].write_text(f"---\n{yaml.safe_dump(front)}---\n\n{body}[^three][^four][^bb]\n", encoding="utf-8")
    notes[1].unlink()
    assert _listed(config) == {key: (2, "empirical/aa.md", 0) for key in ("aa", "bb")}
    _record(config, "aa", "three")
    assert _listed(config)["aa"] == (3, "empirical/aa.md", 1)


def test_source_text_naming_another_correction_does_not_cover_it(tmp_path: Path) -> None:
    config = _project(tmp_path / "live")
    _record(config, "aa", "one", source_resource="episodic/bb")
    _record(config, "bb", "one")
    _adopt(config, tmp_path / "out", "aa")
    assert _listed(config)["bb"] == (1, "", 0)


def test_old_layout_correction_is_copied_with_every_source(tmp_path: Path) -> None:
    config = _project(tmp_path / "live")
    (tmp_path / "live" / "episodic" / f"{KEY}.md").write_text(_legacy_specimen(), encoding="utf-8")
    curate(config, out=tmp_path / "out", keys=[KEY])
    front, _body = _document(tmp_path / "out" / f"{KEY}.md")
    assert len(front["sources"]) == curate(config)[0].count + 1


def test_names_already_in_use_are_not_reused(tmp_path: Path) -> None:
    config = _project(tmp_path / "live")
    _record(config, KEY, KEY, "other")
    shutil.copy(tmp_path / "live" / "episodic" / KEY / "other.md", tmp_path / "live" / "empirical" / f"{KEY}.md")
    curate(config, out=tmp_path / "out", keys=[KEY])
    front, _body = _document(tmp_path / "out" / f"{KEY}-correction.md")
    assert sorted(source["id"] for source in front["sources"]) == sorted([KEY, "other", f"{KEY}-correction"])


def test_unreadable_empirical_note_stops_the_run(tmp_path: Path) -> None:
    config = _project(tmp_path, seed=True)
    (tmp_path / "empirical" / "bad.md").write_text("no frontmatter\n", encoding="utf-8")
    with pytest.raises(CaptureUsage, match="bad.md"):
        curate(config, out=tmp_path / "out", keys=[KEY])
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    ("old_type", "new_type", "excerpt"),
    [
        ("note", "note", None),
        ("note", "guide", None),
        ("guide", "note", None),
        ("note", "note", "afternoon\u0085evening"),
        ("note", "note", "afternoon\u2028evening"),
    ],
)
def test_supersede_proposes_only_the_old_note_and_recall_skips_it_after_adoption(
    tmp_path: Path, old_type: str, new_type: str, excerpt: str | None
) -> None:
    live = tmp_path / "live"
    config = _project(live)
    shutil.copy(FIXTURES / "strata.toml", live)
    (live / "empirical" / "topic").mkdir()
    if excerpt is None:
        _hand_note(config, "topic/old", {"id": "one", "resource": "First observation."}, kind=old_type)
    else:
        _record(config, "old", "one", evidence_excerpt=excerpt)
        _adopt(config, tmp_path / "copies", "old")
        (live / "empirical/old.md").rename(live / "empirical/topic/old.md")
    _hand_note(config, "new", {"id": "two", "resource": "Later observation."}, kind=new_type)
    before = _snapshot(live, dotfiles=True)
    out = tmp_path / "proposal"
    result = _cli("curate", "--config", str(config), "--out", str(out), "--supersede", "topic/old", "new")

    assert result.returncode == 0, result.stderr
    assert _snapshot(live, dotfiles=True) == before
    assert list(_snapshot(out, dotfiles=True)) == ["topic/old.md"]
    front, body = _document(live / "empirical/topic/old.md")
    assert _document(out / "topic/old.md") == ({**front, "status": "deprecated", "superseded_by": ["new"]}, body)

    applied = tmp_path / "applied"
    shutil.copytree(live, applied)
    shutil.copytree(out, applied / "empirical", dirs_exist_ok=True)
    if excerpt is not None:
        retired, _ = _document(applied / "empirical/topic/old.md")
        assert retired["sources"][0]["evidence"]["excerpt"] == excerpt
    assert "0 errors, 0 warnings" in _okf(applied / config.name, "empirical").stderr
    pack = _cli("recall", "--config", str(applied / config.name))
    assert pack.returncode == 0, pack.stderr
    assert "=== empirical/new.md ===" in pack.stdout
    assert "topic/old" not in pack.stdout


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("missing", "new", "no current empirical note named missing"),
        ("old", "missing", "no current empirical note named missing"),
        ("old", "old", "cannot supersede itself"),
        ("old", "retired", "no current empirical note named retired"),
    ],
)
def test_invalid_replacement_writes_nothing(tmp_path: Path, old: str, new: str, message: str) -> None:
    config = _project(tmp_path)
    _hand_note(config, "old", {"id": "one", "resource": "Observation."})
    original = tmp_path / "empirical/old.md"
    shutil.copy(original, tmp_path / "empirical/new.md")
    retired = tmp_path / "empirical/retired.md"
    retired.write_text(original.read_text(encoding="utf-8").replace("status: stable", "status: deprecated"), encoding="utf-8")
    before = _snapshot(tmp_path, dotfiles=True)
    out = tmp_path / "proposal"
    result = _cli("curate", "--config", str(config), "--out", str(out), "--supersede", old, new)

    assert result.returncode == 2
    assert message in result.stderr
    assert not out.exists()
    assert _snapshot(tmp_path, dotfiles=True) == before
