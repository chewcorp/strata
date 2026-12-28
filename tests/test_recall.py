"""Observable recall behaviour: what is printed, in which order, and what is left out."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from strata.capture import CaptureUsage
from strata.recall import recall
from test_capture import _cli, _legacy_specimen, _okf, _project, _snapshot
from test_curate import KEY, _adopt, _record

ALL = 100_000


def _store(tmp_path: Path) -> Path:
    config = _project(tmp_path, seed=True, gold=True)
    (tmp_path / "gold" / "sentinel.md").unlink()
    text = config.read_text(encoding="utf-8").replace('"gold"\nprofile = "empirical"', '"gold"\nprofile = "gold"')
    config.write_text(text + "\n[profiles.gold]\noptional_frontmatter = [\"sources\"]\n", encoding="utf-8")
    # The shape of real gold notes: no verified, no status, and sources without an id.
    _note(tmp_path / "gold" / "upstream.md", sources=[{"title": "A book", "resource": "https://example.invalid"}])
    return config


def _note(path: Path, **front: object) -> None:
    front = {"type": "note", "title": path.stem, "description": "Synthetic.", **front}
    path.write_text(f"---\n{yaml.safe_dump(front)}---\n\nText of {path.stem}.\n", encoding="utf-8")


def _choose(config: Path, order: object, limit: object = ALL) -> Path:
    text = f"[recall]\norder = {order}\nlimit_characters = {limit}\n"
    (config.parent / "strata.toml").write_text(text, encoding="utf-8")
    return config


def _paths(text: str) -> list[str]:
    return [line[4:-4] for line in text.splitlines() if line.startswith("=== ") and "left out" not in line]


def test_each_item_carries_its_provenance_and_no_file_changes(tmp_path: Path) -> None:
    config = _choose(_store(tmp_path), ["episodic", "gold"])
    assert "0 errors, 0 warnings" in _okf(config, "gold").stderr
    before = _snapshot(tmp_path, dotfiles=True)
    result = _cli("recall", "--config", str(config))

    assert (result.returncode, result.stderr) == (0, "")
    correction, gold, note = result.stdout.split("=== ")[1:]
    assert "\nlayer: episodic\nbundle: episodic\nverified by: human:fixture\ncount: 2\nsources:\n- first" in correction
    assert "- repeat-correction: The same correction repeated.\n\nA pull request merged into" in correction
    assert "\nlayer: gold\nbundle: gold\nverified by: nobody\nsources:\n- A book: https://example.invalid\n" in gold
    assert "\nlayer: empirical\nbundle: empirical\nverified by: human:fixture\nsources:\n- namespace-corr" in note
    assert _snapshot(tmp_path, dotfiles=True) == before


def test_only_current_notes_are_printed(tmp_path: Path) -> None:
    config = _choose(_store(tmp_path), ["empirical"])
    _note(tmp_path / "empirical" / "old.md", status="stable", superseded_by=["org-namespace"])
    _note(tmp_path / "gold" / "withdrawn.md", status="deprecated")
    assert _paths(recall(config).text) == ["empirical/org-namespace.md", f"episodic/{KEY}", "gold/upstream.md"]


@pytest.mark.parametrize(
    ("order", "expected"),
    [
        (["gold", "count"], ["gold", "twice", "once", "note"]),
        (["count"], ["twice", "once", "note", "gold"]),
        (["verified", "empirical"], ["note", "twice", "once", "gold"]),
        (["empirical", "gold", "episodic", "verified"], ["note", "gold", "twice", "once"]),
    ],
)
def test_the_project_sets_the_order(tmp_path: Path, order: list[str], expected: list[str]) -> None:
    config = _store(tmp_path)
    text = config.read_text(encoding="utf-8").replace('  "verified",\n', "", 1)
    config.write_text(text.replace('["invocations"]', '["invocations", "verified"]'), encoding="utf-8")
    _record(config, "a-single", "one", verified_by="")
    names = {
        "empirical/org-namespace.md": "note", "gold/upstream.md": "gold",
        f"episodic/{KEY}": "twice", "episodic/a-single": "once",
    }
    assert [names[path] for path in _paths(recall(_choose(config, order)).text)] == expected


def test_a_cited_correction_is_printed_once_as_the_note(tmp_path: Path) -> None:
    config = _choose(_store(tmp_path), ["episodic"])
    _adopt(config, tmp_path / "copies", KEY)
    assert _paths(recall(config).text) == ["empirical/org-namespace.md", f"empirical/{KEY}.md", "gold/upstream.md"]


def test_the_pack_stops_at_the_limit_and_names_the_rest(tmp_path: Path) -> None:
    config = _choose(_store(tmp_path), ["gold"])
    whole = recall(config).text
    paths = _paths(whole)
    for limit in range(60, len(whole) + 1):
        pack = recall(_choose(config, ["gold"], limit))
        assert len(pack.text) <= limit
        assert _paths(pack.text) + pack.left_out == paths
        assert (f"left out: {len(pack.left_out)} of 3" in pack.text) == bool(pack.left_out)
    assert pack.text == whole

    result = _cli("recall", "--config", str(_choose(config, ["gold"], len(whole) - 1)))
    assert (result.returncode, result.stderr) == (0, f"left out: {paths[-1]}\n")


def test_an_empty_store_says_so(tmp_path: Path) -> None:
    config = _choose(_project(tmp_path), ["count"])
    (tmp_path / "empirical").rmdir()
    result = _cli("recall", "--config", str(config))
    assert (result.returncode, result.stdout) == (0, "recall: there is no memory\n")
    with pytest.raises(CaptureUsage, match="too small"):
        recall(_choose(config, ["count"], len(result.stdout) - 1))


def test_a_correction_in_the_previous_layout_is_named_by_its_file(tmp_path: Path) -> None:
    config = _choose(_project(tmp_path), ["count"])
    (tmp_path / "episodic" / f"{KEY}.md").write_text(_legacy_specimen(), encoding="utf-8")
    assert _paths(recall(config).text) == [f"episodic/{KEY}.md"]


@pytest.mark.parametrize(
    ("settings", "named"),
    [
        (None, ["Set order", "Set limit_characters"]),
        ("[recall]\nlimit_characters = 9000\n", ["Set order"]),
        ('[recall]\norder = ["count"]\n', ["Set limit_characters"]),
        ('[recall]\norder = ["newest"]\nlimit_characters = 9000\n', ["order in strata.toml"]),
        ("[recall]\norder = []\nlimit_characters = 9000\n", ["order in strata.toml"]),
        ('[recall]\norder = ["count"]\nlimit_characters = 0\n', ["above 0"]),
        ('[recall]\norder = ["count"]\nlimit_characters = 5\n', ["too small"]),
        ("recall = 1\n", ["must be a table"]),
        ("not toml", ["cannot read"]),
    ],
)
def test_a_missing_or_unusable_setting_stops(tmp_path: Path, settings: str | None, named: list[str]) -> None:
    config = _store(tmp_path)
    if settings is not None:
        (tmp_path / "strata.toml").write_text(settings, encoding="utf-8")
    result = _cli("recall", "--config", str(config))
    assert (result.returncode, result.stdout) == (2, "")
    assert all(text in result.stderr for text in named)
    assert result.stderr.count("Set ") == sum(text.startswith("Set ") for text in named)


def test_a_bundle_strata_cannot_use_is_not_skipped(tmp_path: Path) -> None:
    config = _choose(_store(tmp_path), ["count"])
    config.write_text(config.read_text(encoding="utf-8").replace('root = "gold"', 'root = "../gold"'), encoding="utf-8")
    with pytest.raises(CaptureUsage, match="'gold'"):
        recall(config)


def test_select_current_keys_across_layers_before_the_limit(tmp_path: Path) -> None:
    config = _choose(_store(tmp_path), ["episodic", "gold"])
    expected = recall(config).text
    _note(tmp_path / "empirical" / "old.md", superseded_by=["org-namespace"])
    _note(tmp_path / "gold" / "other.md")
    args = ("recall", "--config", str(config), "--key", "old", "--key", "upstream",
            "--key", KEY, "--key", "org-namespace", "--key", KEY)
    result = _cli(*args)
    assert (result.returncode, result.stdout, result.stderr) == (0, expected, "")

    _choose(config, ["episodic", "gold"], len(expected) - 1)
    limited = _cli(*args)
    assert limited.stdout.endswith("=== left out: 1 of 3, over the limit ===\n")
    assert limited.stderr == "left out: empirical/org-namespace.md\n"


def test_query_uses_all_hits_and_leaves_the_store_alone(tmp_path: Path) -> None:
    config = _choose(_store(tmp_path), ["gold", "episodic"])
    config.write_text(config.read_text().replace('[bundles.gold]', '[bundles.gold]\nokf_cache_dir = ".cache"'))
    for i in range(12):
        _note(tmp_path / "gold" / f"guide-{i}.md", title="Merge guide")
    _note(tmp_path / "empirical" / "old.md", title="Merge", superseded_by=["guide"])
    _note(tmp_path / "empirical" / "current.md", title="Merge")
    before = _snapshot(tmp_path, dotfiles=True)
    result = _cli("recall", "--config", str(config), "--query", "merge")
    assert (result.returncode, result.stderr) == (0, "")
    assert _paths(result.stdout) == sorted(f"gold/guide-{i}.md" for i in range(12)) + [
        f"episodic/{KEY}", "empirical/current.md",
    ]
    assert _snapshot(tmp_path, dotfiles=True) == before
    assert not (tmp_path / "gold" / ".cache").exists()


def test_new_occurrence_selects_its_covering_note(tmp_path: Path) -> None:
    config = _choose(_store(tmp_path), ["episodic"])
    _adopt(config, tmp_path / "copies", KEY)
    (tmp_path / "empirical" / f"{KEY}.md").rename(tmp_path / "empirical" / "guide.md")
    assert "new since note" not in recall(config).text
    _record(config, KEY, "third", statement="Watch the canary.")
    before = _snapshot(tmp_path, dotfiles=True)
    for args in [("--key", KEY), ("--key", "guide"), ("--query", "canary")]:
        result = _cli("recall", "--config", str(config), *args)
        assert (result.returncode, result.stderr) == (0, "")
        assert _paths(result.stdout) == ["empirical/guide.md"]
        assert f"new since note: 1\n- {KEY}/third\n" in result.stdout
        assert result.stdout in recall(config).text
    assert _snapshot(tmp_path, dotfiles=True) == before


@pytest.mark.parametrize("flag", ["--key", "--query"])
def test_no_match_is_success_even_with_a_tiny_limit(tmp_path: Path, flag: str) -> None:
    config = _choose(_store(tmp_path), ["count"])
    args = ("recall", "--config", str(config), flag, "absent")
    result = _cli(*args)
    assert (result.returncode, result.stdout, result.stderr) == (0, "recall: no matches\n", "")
    _choose(config, ["count"], 1)
    tiny = _cli(*args)
    assert (tiny.returncode, tiny.stdout, tiny.stderr) == (0, "", "recall: no matches\n")


def test_occurrence_hit_uses_first_note_citing_that_source(tmp_path: Path) -> None:
    config = _choose(_project(tmp_path), ["empirical"])
    for name, title in [("a", "Original"), ("z", "Canary")]:
        _record(config, "topic", name, title=title)
        _adopt(config, tmp_path / name, "topic")
        (tmp_path / "empirical/topic.md").rename(tmp_path / f"empirical/{name}-guide.md")
    _record(config, "topic", "third", title="Finch")

    def query(term: str) -> str:
        result = _cli("recall", "--config", str(config), "--query", term)
        assert (result.returncode, result.stderr) == (0, "")
        return result.stdout

    cited = query("canary")
    assert _paths(cited) == ["empirical/z-guide.md"]
    assert "- z: " in cited
    assert "new since note: 1\n- topic/third\n" in cited
    assert recall(config, keys=["z-guide"]).text == cited
    assert recall(config).text.count("new since note: 1\n- topic/third\n") == 2
    uncited = query("finch")
    assert _paths(uncited) == ["empirical/a-guide.md"]
    assert "new since note: 1\n- topic/third\n" in uncited


@pytest.mark.parametrize("mask", range(1, 8))
def test_only_requested_layers_participate(tmp_path: Path, mask: int) -> None:
    config = _choose(_store(tmp_path), ["empirical"])
    names = ["episodic", "empirical", "gold"]
    scopes = [name for bit, name in enumerate(names) if mask & (1 << bit)]
    _note(tmp_path / "gold/guide.md", title="Merge")
    _note(tmp_path / "empirical/guide.md", title="Merge", sources=[{"resource": f"episodic/{KEY}"}])
    # Even broken content outside this view must not affect search or coverage.
    for name in set(names) - set(scopes):
        (tmp_path / name / "broken.md").write_text("unreadable")
    for pack in (recall(config, scopes=scopes, keys=[KEY, "guide"]), recall(config, scopes=scopes, query="merge")):
        expected = set(scopes)
        if "empirical" in scopes:
            expected.discard("episodic")
        assert {path.split("/")[0] for path in _paths(pack.text)} == expected
        assert ("new since note" in pack.text) == (mask & 3 == 3)
        assert pack.episodic_keys == ((KEY,) if "episodic" in expected else ())
        assert not pack.left_out


def test_mcp_provenance_follows_pack_selection_and_limit(tmp_path: Path) -> None:
    from strata._mcp import _pack

    config = _choose(_store(tmp_path), ["gold"])
    args = {"scopes": ["gold", "episodic"]}
    gold = recall(config, scopes=["gold"]).text
    _choose(config, ["gold"], len(gold) + 60)
    limited = _pack(str(config), args)
    assert limited["left_out"] == [f"episodic/{KEY}"]
    assert limited["occurrences"] == []
    full = recall(_choose(config, ["gold"]), **args)
    _choose(config, ["gold"], len(full.text))
    pack = _pack(str(config), args)
    assert not pack["left_out"]
    assert pack["provenance_truncated"]
    assert len(pack["occurrences"]) < 2


def test_mcp_counts_escaped_evidence_at_the_json_boundary(tmp_path: Path) -> None:
    import json
    from strata._mcp import _pack

    config = _choose(_project(tmp_path), ["episodic"])
    _record(config, KEY, "one", evidence_excerpt="a" * 2000)
    _record(config, KEY, "two", evidence_excerpt="日" * 2000)
    args = {"scopes": ["episodic"]}
    full = _pack(str(config), args)
    size = len(json.dumps(full["occurrences"]))
    assert size > 8000 and len(full["occurrences"]) == 2
    assert _pack(str(_choose(config, ["episodic"], size)), args) == full
    short = _pack(str(_choose(config, ["episodic"], size - 1)), args)
    assert short["provenance_truncated"] and short["occurrences"] == full["occurrences"][:1]
