"""Evidence belongs to an occurrence. Retry decisions use only that source."""

import json
import subprocess
import sys
from dataclasses import replace
from itertools import product
from pathlib import Path

import pytest
import yaml

from strata.capture import (
    MAX_EXCERPT,
    CaptureConflict,
    CaptureUsage,
    correct,
    load_correction,
)
from test_capture import (
    _cli, _document, _explicit, _legacy_specimen, _okf, _project, _snapshot, _verifier,
)


def test_capture_keeps_evidence_separate_and_private_to_the_store(tmp_path: Path) -> None:
    config = _project(tmp_path)
    args = [
        "correct", "--config", str(config), "--trigger", "explicit", "--key", "gauge",
        "--source-id", "A", "--source-resource", "log-1", "--title", "Gauge",
        "--description", "Reading", "--statement", "Check units.", "--invoked-by", "seat:alpha",
        "--source-by", "meter", "--verified-by", "human:tester", "--evidence-excerpt",
    ]
    excerpt = 'a: "12"\n---\n[^A] \u2028🧭'.ljust(MAX_EXCERPT)
    assert _cli(*args, excerpt).returncode == 0
    path = tmp_path / "episodic/gauge/A.md"
    original = path.read_bytes()
    entry = load_correction(tmp_path / "episodic", "gauge")
    assert entry.statement == "Check units."
    assert entry.sources[0].evidence == {"kind": "excerpt", "excerpt": excerpt, "by": "meter"}
    assert entry.extras["invocations"]["A"]["by"] == "seat:alpha"
    assert entry.verified[0].by == "human:tester"
    assert "0 errors, 0 warnings" in _okf(config, "episodic").stderr

    conflict = _cli(*args, "other reading")
    assert conflict.returncode == 1
    assert "correct: conflict" in conflict.stderr and "other reading" not in conflict.stderr
    assert path.read_bytes() == original
    assert "correct: present" in _cli(*args, excerpt, "--at", "2030-01-01T00:00:00Z").stdout
    assert path.read_bytes() == original

    result = subprocess.run(
        [sys.executable, "-m", "strata._mcp", str(config), "get"],
        input='{"key":"gauge"}', text=True, capture_output=True, check=True,
    )
    assert json.loads(result.stdout)["result"]["sources"] == [{"id": "A", "resource": "log-1"}]


@pytest.mark.parametrize("role", ["invoked_by", "source_by", "verified_by", None])
def test_only_supplied_roles_are_stored(tmp_path: Path, role: str | None) -> None:
    config = _verifier(_project(tmp_path), "optional")
    fields = {"invoked_by": "", "source_by": "", "verified_by": ""}
    if role:
        fields[role] = "human:one"
    call = replace(_explicit(), **fields, evidence_ref="archive/reading", evidence_version="01")
    front, _ = _document(tmp_path / correct(config, call).path)
    evidence = front["sources"][0]["evidence"]
    assert evidence["kind"] == "reference"
    assert (evidence["ref"], evidence["version"]) == ("archive/reading", "01")
    assert ("invocations" in front) == (role == "invoked_by")
    assert ("by" in evidence) == (role == "source_by")
    assert ("verified" in front) == (role == "verified_by")


@pytest.mark.parametrize("fields", [
    {"evidence_excerpt": " "},
    {"evidence_excerpt": "x" * (MAX_EXCERPT + 1)},
    {"evidence_excerpt": "x", "evidence_ref": "doc", "evidence_version": "1"},
    {"evidence_ref": "doc"},
    {"evidence_version": "1"},
    {"evidence_ref": "doc", "evidence_version": " "},
])
def test_invalid_evidence_writes_neither_part(tmp_path: Path, fields: dict) -> None:
    config = _project(tmp_path)
    before = _snapshot(tmp_path, dotfiles=True)
    with pytest.raises(CaptureUsage, match="evidence"):
        correct(config, replace(_explicit(), **fields))
    assert _snapshot(tmp_path, dotfiles=True) == before


def test_retry_preserves_unicode_source_resource(tmp_path: Path) -> None:
    config = _project(tmp_path)
    call = replace(_explicit(), source_resource="log\x85A\u2028B\u2029🧭")
    assert correct(config, call).action == "written"
    assert correct(config, call).action == "present"


ACCOUNT = {}
EXCERPT = {"evidence_excerpt": "10"}
REFERENCE = {"evidence_ref": "log", "evidence_version": "1"}
# For each stored form, enumerate equality and inequality of every applicable field.
ATTEMPTS = [
    ACCOUNT, EXCERPT, {"evidence_excerpt": "10 "},
    *[{"evidence_ref": ref, "evidence_version": version}
      for ref, version in product(("log", "other"), ("1", "2"))],
]


@pytest.mark.parametrize("stored", [ACCOUNT, EXCERPT, REFERENCE])
@pytest.mark.parametrize("origin", ["", "meter"])
def test_retry_partitions(tmp_path: Path, stored: dict, origin: str) -> None:
    config = _project(tmp_path)
    first = _explicit()
    assert correct(config, first).count == 1
    call = replace(first, source_id="second", source_resource="log", source_by=origin, **stored)
    saved = correct(config, call)
    assert (saved.action, saved.count) == ("written", 2)
    path = tmp_path / saved.path
    before = _snapshot(tmp_path, dotfiles=True)
    inode = path.stat().st_ino
    for fields, resource, by in product(ATTEMPTS, ("log", "other"), ("", "meter", "probe")):
        retry = replace(
            first, source_id="second", source_resource=resource, source_by=by, **fields,
            trigger="hook", at="2030-01-01T00:00:00Z", invoked_by="seat:other",
            verified_by="human:other", title="New", description="New", statement="Another reading.",
        )
        if (fields, resource, by) == (stored, "log", origin):
            result = correct(config, retry)
            assert (result.action, result.count, result.path) == ("present", 2, saved.path)
        else:
            with pytest.raises(CaptureConflict, match="second"):
                correct(config, retry)
        assert _snapshot(tmp_path, dotfiles=True) == before
        assert path.stat().st_ino == inode


def test_pre_evidence_layouts_do_not_migrate_on_retry(tmp_path: Path) -> None:
    config = _project(tmp_path)
    call = _explicit()
    root = tmp_path / "episodic"
    legacy = root / f"{call.key}.md"
    legacy.write_text(_legacy_specimen(), encoding="utf-8")
    for layout in ("combined", "occurrence"):
        if layout == "occurrence":
            folder = root / call.key
            folder.mkdir()
            front, body = _document(legacy)
            front["count"] = 1
            front["sources"].pop()
            body = body.replace("[^repeat-correction]", "")
            (folder / f"{call.source_id}.md").write_text(f"---\n{yaml.safe_dump(front)}---\n\n{body}")
            legacy.unlink()
        before = _snapshot(root, dotfiles=True)
        assert correct(config, call).action == "present"
        for fields in (EXCERPT, REFERENCE, {"source_resource": "other"}):
            with pytest.raises(CaptureConflict):
                correct(config, replace(call, **fields))
        assert _snapshot(root, dotfiles=True) == before


def test_replay_and_writable_refusal(tmp_path: Path) -> None:
    config = _project(tmp_path)
    record = {
        **vars(_explicit()), "evidence_excerpt": "low", "invoked_by": "seat:one", "source_by": "gauge",
    }
    replay = tmp_path / "events.jsonl"
    replay.write_text(json.dumps({**record, "trigger": "writable"}) + "\n" + json.dumps(record))
    result = _cli("correct", "--config", str(config), "--replay", str(replay))
    assert result.returncode == 0
    assert result.stdout.startswith("correct: refused\n") and "correct: written" in result.stdout
    assert "seat:one" not in result.stdout and "low" not in result.stdout
    entry = load_correction(tmp_path / "episodic", record["key"])
    assert entry.sources[0].evidence == {"kind": "excerpt", "excerpt": "low", "by": "gauge"}
    assert entry.extras["invocations"][record["source_id"]]["by"] == "seat:one"


def test_failed_publish_leaves_neither_half(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = _project(tmp_path)

    def fail_publish(temp: Path, destination: Path) -> None:
        front, body = _document(temp)
        assert front["sources"][0]["evidence"]["excerpt"] == "low"
        assert _explicit().statement in body
        raise OSError("publish failed")

    monkeypatch.setattr("strata.capture.os.replace", fail_publish)
    before = _snapshot(tmp_path, dotfiles=True)
    with pytest.raises(OSError, match="publish failed"):
        correct(config, replace(_explicit(), evidence_excerpt="low"))
    assert _snapshot(tmp_path, dotfiles=True) == before


def test_replay_uses_physical_lines_and_copies_exact_evidence(tmp_path: Path) -> None:
    config = _project(tmp_path / "live")
    excerpt = "noon\u2028afternoon\u0085evening\u2029night"
    common = {**vars(_explicit()), "key": "gauge", "source_by": "meter"}
    records = [
        {**common, "source_id": "A", "evidence_ref": "archive/gauge", "evidence_version": "01"},
        {**common, "source_id": "B", "evidence_excerpt": excerpt},
    ]
    replay = tmp_path / "events.jsonl"
    for escaped, action in ((False, "written"), (True, "present")):
        replay.write_text("\r\n".join(json.dumps(row, ensure_ascii=escaped) for row in records))
        result = _cli("correct", "--config", str(config), "--replay", str(replay))
        assert result.returncode == 0, result.stderr
        assert result.stdout.count(f"correct: {action}") == 2

    before = _snapshot(config.parent, dotfiles=True)
    out = tmp_path / "copies"
    result = _cli("curate", "--config", str(config), "--out", str(out), "--key", "gauge")
    assert result.returncode == 0, result.stderr
    front, _ = _document(out / "gauge.md")
    a, b, marker = front["sources"]
    assert a["evidence"] == {"kind": "reference", "ref": "archive/gauge", "version": "01", "by": "meter"}
    assert b["evidence"] == {"kind": "excerpt", "excerpt": excerpt, "by": "meter"}
    assert marker == {"id": "gauge", "resource": "episodic/gauge"}
    assert "verified" not in front
    assert _snapshot(config.parent, dotfiles=True) == before
