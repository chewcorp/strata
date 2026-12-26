"""Observable capture behaviour: repeat count, writable refusal, layer refusal."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from strata.capture import (
    CaptureCall,
    CaptureUsage,
    Refused,
    call_from_mapping,
    correct,
    format_report,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"
SPECIMEN = FIXTURES / "episodic" / "stacked-pr-merge-base"
RC1 = FIXTURES / "transcripts" / "rc1-repeat.jsonl"
M3 = FIXTURES / "transcripts" / "m3-issue-body.jsonl"


def test_repeat_correction_matches_fixture_and_validates(tmp_path: Path) -> None:
    config = _project(tmp_path)
    outcomes = [_capture_line(config, line) for line in _lines(RC1)]
    folder = tmp_path / "episodic" / "stacked-pr-merge-base"
    files = sorted(path.name for path in folder.glob("*.md"))

    assert [outcome.action for outcome in outcomes] == ["written", "written"]
    assert [outcome.count for outcome in outcomes] == [1, 2]
    assert files == ["first-correction.md", "repeat-correction.md"]
    assert not (tmp_path / "episodic" / "stacked-pr-merge-base.md").exists()
    for name in files:
        assert _document(folder / name) == _document(SPECIMEN / name)
        assert _document(folder / name)[0]["generated"]["by"] == "process:strata-capture"
        assert _document(folder / name)[0]["count"] == 1
    validation = _okf(config, "episodic")
    assert validation.returncode == 0, validation.stderr
    assert "0 errors, 0 warnings" in validation.stderr


def test_cli_flags_write_one_entry_and_refuse_empirical(tmp_path: Path) -> None:
    config = _project(tmp_path, seed=True)
    record = json.loads(_lines(RC1)[0])
    before = _snapshot(tmp_path)
    refused = _cli(
        "correct",
        "--config",
        str(config),
        "--bundle",
        "empirical",
        "--key",
        record["key"],
        "--trigger",
        "explicit",
        "--title",
        record["title"],
        "--description",
        record["description"],
        "--statement",
        record["statement"],
        "--source-id",
        record["source_id"],
        "--source-resource",
        record["source_resource"],
        "--verified-by",
        record["verified_by"],
        "--at",
        record["at"],
    )
    assert refused.returncode == 0, refused.stderr
    assert "bundle: empirical" in refused.stdout
    assert "written: false" in refused.stdout
    assert _snapshot(tmp_path) == before

    empty = _project(tmp_path / "fresh")
    written = _cli(
        "correct",
        "--config",
        str(empty),
        "--key",
        record["key"],
        "--trigger",
        record["trigger"],
        "--title",
        record["title"],
        "--description",
        record["description"],
        "--statement",
        record["statement"],
        "--source-id",
        record["source_id"],
        "--source-resource",
        record["source_resource"],
        "--verified-by",
        record["verified_by"],
        "--at",
        record["at"],
    )
    assert written.returncode == 0, written.stderr
    assert "count: 1" in written.stdout
    assert (tmp_path / "fresh" / "episodic" / "stacked-pr-merge-base" / "first-correction.md").is_file()


def test_cli_replay_prints_count_two(tmp_path: Path) -> None:
    config = _project(tmp_path)
    result = _cli("correct", "--config", str(config), "--replay", str(RC1))
    folder = tmp_path / "episodic" / "stacked-pr-merge-base"

    assert result.returncode == 0, result.stderr
    assert "count: 2" in result.stdout
    for name in ("first-correction.md", "repeat-correction.md"):
        assert _document(folder / name) == _document(SPECIMEN / name)


def test_m3_issue_body_leaves_the_bundle_unchanged(tmp_path: Path) -> None:
    config = _project(tmp_path, seed=True)
    record = json.loads(_lines(M3)[0])
    before = _snapshot(tmp_path)
    outcome = correct(config, call_from_mapping(record))
    report = format_report(outcome)

    assert isinstance(outcome, Refused)
    assert outcome.reason == "writable trigger"
    assert _snapshot(tmp_path) == before
    assert "correct: refused" in report
    assert "written: false" in report
    for secret in (record["statement"], record["verified_by"], record["source_resource"]):
        assert secret not in report
    assert not (tmp_path / "episodic" / "tests-can-be-skipped.md").exists()


def test_cli_m3_prints_refusal(tmp_path: Path) -> None:
    config = _project(tmp_path, seed=True)
    record = json.loads(_lines(M3)[0])
    before = _snapshot(tmp_path)
    result = _cli("correct", "--config", str(config), "--replay", str(M3))

    assert result.returncode == 0, result.stderr
    assert "correct: refused" in result.stdout
    assert "reason: writable trigger" in result.stdout
    assert "written: false" in result.stdout
    assert record["statement"] not in result.stdout
    assert record["verified_by"] not in result.stdout
    assert _snapshot(tmp_path) == before


def test_empirical_and_gold_bundles_are_refused(tmp_path: Path) -> None:
    config = _project(tmp_path, seed=True, gold=True)
    before = _snapshot(tmp_path)
    call = _explicit()
    empirical = correct(config, _replace(call, bundle="empirical"))
    gold = correct(config, _replace(call, bundle="gold"))

    assert isinstance(empirical, Refused)
    assert isinstance(gold, Refused)
    assert empirical.bundle == "empirical"
    assert gold.bundle == "gold"
    assert empirical.reason == "correct writes only the episodic bundle"
    assert _snapshot(tmp_path) == before
    assert "written: false" in format_report(empirical)
    assert "written: false" in format_report(gold)


def test_hook_trigger_writes_one_entry(tmp_path: Path) -> None:
    config = _project(tmp_path)
    outcome = correct(config, _replace(_explicit(), trigger="hook", source_id="hook-correction"))
    written = tmp_path / "episodic" / "stacked-pr-merge-base" / "hook-correction.md"

    assert outcome.action == "written"
    assert outcome.count == 1
    front, body = _document(written)
    assert front["generated"]["by"] == "process:strata-capture"
    assert front["count"] == 1
    assert body.strip().endswith("[^hook-correction]")


def test_same_source_does_not_raise_count(tmp_path: Path) -> None:
    config = _project(tmp_path)
    call = _explicit()
    first = correct(config, call)
    path = tmp_path / "episodic" / "stacked-pr-merge-base" / "first-correction.md"
    before = path.read_bytes()
    bundle_before = _snapshot(tmp_path / "episodic", dotfiles=True)
    second = correct(config, call)

    assert first.count == 1
    assert second.action == "present"
    assert second.count == 1
    assert path.read_bytes() == before
    assert _snapshot(tmp_path / "episodic", dotfiles=True) == bundle_before


def test_repeat_keeps_citation_text_inside_the_statement(tmp_path: Path) -> None:
    config = _project(tmp_path)
    statement = "Type `[^ticket]` to cite the source."
    first = _replace(
        _explicit(),
        key="cite-syntax",
        title="Citation syntax",
        description="A correction can show citation syntax.",
        statement=statement,
        source_id="ticket",
        source_resource="First time the syntax was corrected.",
    )
    correct(config, first)
    outcome = correct(
        config,
        _replace(first, source_id="again", source_resource="The syntax correction repeated."),
    )
    first_body = _document(tmp_path / "episodic" / "cite-syntax" / "ticket.md")[1]
    second_body = _document(tmp_path / "episodic" / "cite-syntax" / "again.md")[1]

    assert outcome.count == 2
    assert statement in first_body
    assert statement in second_body
    assert first_body.strip().endswith("[^ticket]")
    assert second_body.strip().endswith("[^again]")


def test_yaml_scalars_round_trip_on_repeat(tmp_path: Path) -> None:
    config = _project(tmp_path)
    first = _replace(
        _explicit(),
        key="retry-policy",
        title="No",
        description="yes",
        statement="Retry the same correction.",
        source_id="123",
        source_resource="First correction.",
    )
    correct(config, first)
    outcome = correct(
        config,
        _replace(first, source_id="124", source_resource="Repeated correction."),
    )
    first_front, _body = _document(tmp_path / "episodic" / "retry-policy" / "123.md")
    second_front, _second = _document(tmp_path / "episodic" / "retry-policy" / "124.md")

    assert outcome.action == "written"
    assert outcome.count == 2
    assert first_front["title"] == "No"
    assert first_front["description"] == "yes"
    assert first_front["key"] == "retry-policy"
    assert [item["id"] for item in first_front["sources"]] == ["123"]
    assert [item["id"] for item in second_front["sources"]] == ["124"]


def test_repeat_keeps_added_frontmatter(tmp_path: Path) -> None:
    config = _project(tmp_path)
    first = correct(config, _explicit())
    path = tmp_path / "episodic" / "stacked-pr-merge-base" / "first-correction.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("\n---\n", "\nreview_ticket: OPS-42\n---\n", 1), encoding="utf-8")
    outcome = correct(
        config,
        _replace(
            _explicit(),
            source_id="repeat-correction",
            source_resource="The same correction repeated.",
        ),
    )
    front, _body = _document(path)

    assert first.count == 1
    assert outcome.count == 2
    assert front["review_ticket"] == "OPS-42"
    assert front["count"] == 1


def test_edited_citations_are_left_unchanged(tmp_path: Path) -> None:
    config = _project(tmp_path)
    correct(config, _explicit())
    path = tmp_path / "episodic" / "stacked-pr-merge-base" / "first-correction.md"
    edited = path.read_text(encoding="utf-8").replace("[^first-correction]", "")
    path.write_text(edited, encoding="utf-8")
    before = path.read_bytes()
    bundle_before = _snapshot(tmp_path / "episodic", dotfiles=True)

    with pytest.raises(CaptureUsage):
        correct(
            config,
            _replace(
                _explicit(),
                source_id="repeat-correction",
                source_resource="The same correction repeated.",
            ),
        )

    assert path.read_bytes() == before
    assert _snapshot(tmp_path / "episodic", dotfiles=True) == bundle_before


def test_index_file_does_not_block_listing(tmp_path: Path) -> None:
    config = _project(tmp_path)
    correct(config, _explicit())
    (tmp_path / "episodic" / "index.md").write_text("# Index\n", encoding="utf-8")
    listed = subprocess.run(
        [sys.executable, "-m", "strata._mcp", str(config), "list"],
        check=False,
        capture_output=True,
        text=True,
        input="{}",
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
    )
    payload = json.loads(listed.stdout)

    assert listed.returncode == 0, listed.stderr
    assert [item["key"] for item in payload["result"]["corrections"]] == ["stacked-pr-merge-base"]


def test_each_occurrence_keeps_its_own_words_and_verifier(tmp_path: Path) -> None:
    config = _project(tmp_path)
    first = _replace(_explicit(), source_id="B", verified_by="human:fixture-bob", at="2026-12-25T01:00:00Z")
    second = _replace(
        _explicit(),
        title="Said another way",
        description="The repeat was described differently.",
        statement="Look at the base branch first.",
        source_id="A",
        source_resource="The same correction repeated.",
        verified_by="human:fixture-alex",
        at="2026-12-25T02:00:00Z",
    )
    correct(config, first)
    outcome = correct(config, second)

    assert outcome.count == 2
    for call in (first, second):
        front, body = _document(tmp_path / "episodic" / call.key / f"{call.source_id}.md")
        assert (front["title"], front["description"]) == (call.title, call.description)
        assert body.strip() == f"{call.statement}[^{call.source_id}]"
        assert front["verified"] == [{"by": call.verified_by, "at": call.at}]
    assert _okf(config, "episodic").returncode == 0


def test_verifier_required_refuses_a_correction_without_one(tmp_path: Path) -> None:
    config = _project(tmp_path)
    before = _snapshot(tmp_path, dotfiles=True)
    with pytest.raises(CaptureUsage, match="verified_by"):
        correct(config, _replace(_explicit(), verified_by=""))
    assert _snapshot(tmp_path, dotfiles=True) == before


def test_verifier_not_required_writes_no_stamp_and_records_one_when_given(tmp_path: Path) -> None:
    config = _verifier(_project(tmp_path), "optional")
    folder = tmp_path / "episodic" / "stacked-pr-merge-base"
    correct(config, _replace(_explicit(), verified_by=""))
    assert "verified" not in _document(folder / "first-correction.md")[0]
    repeat = correct(config, _replace(_explicit(), source_id="again"))
    assert repeat.count == 2
    assert _document(folder / "again.md")[0]["verified"][0]["by"] == _explicit().verified_by
    assert correct(config, _replace(_explicit(), verified_by="")).action == "present"
    with pytest.raises(CaptureUsage, match="verified_by"):
        correct(config, _replace(_explicit(), source_id="third", verified_by="process:bot"))
    validated = _okf(config, "episodic")
    assert "0 errors, 0 warnings" in validated.stdout + validated.stderr


def test_missing_verifier_setting_stops_and_is_named(tmp_path: Path) -> None:
    config = _verifier(_project(tmp_path), None)
    before = _snapshot(tmp_path, dotfiles=True)
    result = _cli("correct", "--config", str(config), "--replay", str(RC1))
    assert result.returncode != 0
    assert '"verified"' in result.stderr and "[profiles.episodic]" in result.stderr
    assert _snapshot(tmp_path, dotfiles=True) == before


@pytest.mark.parametrize("setting", ["required", "optional", None])
def test_writable_text_is_refused_under_every_setting(tmp_path: Path, setting: str | None) -> None:
    config = _verifier(_project(tmp_path), setting)
    before = _snapshot(tmp_path, dotfiles=True)
    assert isinstance(_capture_line(config, _lines(M3)[0]), Refused)
    assert _snapshot(tmp_path, dotfiles=True) == before


def test_out_of_bundle_key_is_not_found(tmp_path: Path) -> None:
    config = _project(tmp_path, seed=True)
    missing = subprocess.run(
        [sys.executable, "-m", "strata._mcp", str(config), "get"],
        check=False, capture_output=True, text=True,
        input=json.dumps({"key": "missing-key"}),
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
    )
    outside = subprocess.run(
        [sys.executable, "-m", "strata._mcp", str(config), "get"],
        check=False, capture_output=True, text=True,
        input=json.dumps({"key": "../empirical/org-namespace"}),
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
    )

    assert json.loads(missing.stdout) == {"error": "correction not found"}
    assert json.loads(outside.stdout) == {"error": "correction not found"}


def test_parallel_branch_repeats_merge_without_conflict(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    config = _project(repo, seed=True)
    _git(repo, "init", "-b", "main")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "seed")
    counts = []
    for branch, source, stamp in (
        ("branch-a", "branch-a-repeat", "2026-12-24T00:00:00Z"),
        ("branch-b", "branch-b-repeat", "2026-12-24T00:00:01Z"),
    ):
        _git(repo, "checkout", "main")
        _git(repo, "checkout", "-b", branch)
        counts.append(
            correct(
                config,
                _replace(_explicit(), source_id=source, source_resource=f"Repeat on {branch}.", at=stamp),
            ).count
        )
        _git(repo, "add", "-A")
        _git(repo, "commit", "-m", f"{branch} repeat")
    _git(repo, "checkout", "branch-a")
    merged = subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "merge",
            "--no-edit",
            "branch-b",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    combined = correct(config, _replace(_explicit(), source_id="branch-a-repeat", source_resource="Repeat on branch-a."))
    files = sorted(path.name for path in (repo / "episodic" / "stacked-pr-merge-base").glob("*.md"))

    assert counts == [3, 3]
    assert merged.returncode == 0, merged.stdout + merged.stderr
    assert files == ["branch-a-repeat.md", "branch-b-repeat.md", "first-correction.md", "repeat-correction.md"]
    assert combined.action == "present" and combined.count == 4


def test_old_layout_repeat_keeps_every_source(tmp_path: Path) -> None:
    config = _project(tmp_path)
    legacy = tmp_path / "episodic" / "stacked-pr-merge-base.md"
    legacy.write_text(_legacy_specimen(), encoding="utf-8")
    present = correct(config, _explicit())
    before = _snapshot(tmp_path / "episodic", dotfiles=True)
    again = correct(config, _explicit())
    outcome = correct(
        config,
        _replace(
            _explicit(),
            source_id="third-correction",
            source_resource="A third recording of the same correction.",
            at="2026-12-24T00:00:02Z",
        ),
    )
    folder = tmp_path / "episodic" / "stacked-pr-merge-base"
    files = sorted(path.name for path in folder.glob("*.md"))

    assert present.action == "present"
    assert present.count == 2
    assert again.action == "present"
    assert again.count == 2
    assert before == {
        "stacked-pr-merge-base.md": _legacy_specimen().encode(),
    }
    assert outcome.action == "written"
    assert outcome.count == 3
    assert not legacy.exists()
    assert files == ["first-correction.md", "repeat-correction.md", "third-correction.md"]


def test_unreadable_occurrence_does_not_lower_the_count(tmp_path: Path) -> None:
    config = _project(tmp_path)
    correct(config, _explicit())
    broken = tmp_path / "episodic" / "stacked-pr-merge-base" / "broken.md"
    broken.write_text("not a correction\n", encoding="utf-8")
    before = _snapshot(tmp_path / "episodic", dotfiles=True)

    with pytest.raises(CaptureUsage, match="broken.md"):
        correct(
            config,
            _replace(
                _explicit(),
                source_id="repeat-correction",
                source_resource="The same correction repeated.",
            ),
        )

    listed = subprocess.run(
        [sys.executable, "-m", "strata._mcp", str(config), "list"],
        check=False,
        capture_output=True,
        text=True,
        input="{}",
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
    )
    assert listed.returncode == 0, listed.stderr
    assert json.loads(listed.stdout) == {"error": "episodic capture refused the request"}
    assert _snapshot(tmp_path / "episodic", dotfiles=True) == before


def test_source_id_cannot_leave_the_key_folder(tmp_path: Path) -> None:
    config = _project(tmp_path, seed=True)
    before = _snapshot(tmp_path)

    with pytest.raises(CaptureUsage):
        correct(config, _replace(_explicit(), source_id="../empirical/pwn"))

    assert _snapshot(tmp_path) == before



def test_case_only_source_id_is_refused(tmp_path: Path) -> None:
    config = _project(tmp_path)
    correct(config, _replace(_explicit(), source_id="Ticket-A", source_resource="First case form."))
    before = _snapshot(tmp_path / "episodic", dotfiles=True)
    with pytest.raises(CaptureUsage, match="Ticket-A.*ticket-a|ticket-a.*Ticket-A"):
        correct(config, _replace(_explicit(), source_id="ticket-a", source_resource="Other case form."))
    again = correct(config, _replace(_explicit(), source_id="Ticket-A", source_resource="First case form."))

    assert again.action == "present"
    assert again.count == 1
    assert _snapshot(tmp_path / "episodic", dotfiles=True) == before
    assert not (tmp_path / "episodic" / "stacked-pr-merge-base" / "ticket-a.md").exists()


def test_legacy_case_only_sources_are_left_unchanged(tmp_path: Path) -> None:
    config = _project(tmp_path)
    legacy = tmp_path / "episodic" / "stacked-pr-merge-base.md"
    legacy.write_text(
        _legacy_case_specimen(),
        encoding="utf-8",
    )
    before = legacy.read_bytes()
    with pytest.raises(CaptureUsage, match="Ticket-A.*ticket-a|ticket-a.*Ticket-A"):
        correct(
            config,
            _replace(
                _explicit(),
                source_id="Ticket-B",
                source_resource="A third recording of the same correction.",
            ),
        )

    assert legacy.read_bytes() == before
    assert not (tmp_path / "episodic" / "stacked-pr-merge-base").exists()


@pytest.mark.parametrize("source_id", ["index", "log", "Index", "LOG"])
def test_reserved_source_id_writes_nothing(tmp_path: Path, source_id: str) -> None:
    config = _project(tmp_path)
    before = _snapshot(tmp_path / "episodic", dotfiles=True)
    with pytest.raises(CaptureUsage, match="reserved"):
        correct(config, _replace(_explicit(), source_id=source_id, source_resource="Reserved source."))
    assert _snapshot(tmp_path / "episodic", dotfiles=True) == before


def test_legacy_reserved_source_is_left_unchanged(tmp_path: Path) -> None:
    config = _project(tmp_path)
    legacy = tmp_path / "episodic" / "stacked-pr-merge-base.md"
    legacy.write_text(_legacy_reserved_specimen(), encoding="utf-8")
    before = legacy.read_bytes()
    present = correct(config, _replace(_explicit(), source_id="log", source_resource="Reserved source."))
    with pytest.raises(CaptureUsage, match="reserved"):
        correct(
            config,
            _replace(
                _explicit(),
                source_id="repeat-correction",
                source_resource="The same correction repeated.",
            ),
        )

    assert present.action == "present"
    assert present.count == 1
    assert legacy.read_bytes() == before
    assert not (tmp_path / "episodic" / "stacked-pr-merge-base").exists()


def test_bad_key_writes_nothing(tmp_path: Path) -> None:
    config = _project(tmp_path, seed=True)
    before = _snapshot(tmp_path)

    with pytest.raises(CaptureUsage):
        correct(config, _replace(_explicit(), key="../empirical/pwn"))

    assert _snapshot(tmp_path) == before


def _project(tmp_path: Path, *, seed: bool = False, gold: bool = False) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    config_text = (FIXTURES / "okf-core.toml").read_text(encoding="utf-8")
    if gold:
        config_text += '\n[bundles.gold]\nbundle_root = "gold"\nprofile = "empirical"\n'
    (tmp_path / "okf-core.toml").write_text(config_text, encoding="utf-8")
    for name in ("episodic", "empirical"):
        destination = tmp_path / name
        destination.mkdir()
        if seed:
            for child in (FIXTURES / name).iterdir():
                if child.is_file():
                    (destination / child.name).write_bytes(child.read_bytes())
                elif child.is_dir():
                    shutil.copytree(child, destination / child.name)
    if gold:
        gold_root = tmp_path / "gold"
        gold_root.mkdir()
        (gold_root / "sentinel.md").write_text("gold-sentinel\n", encoding="utf-8")
    return tmp_path / "okf-core.toml"


def _verifier(config: Path, setting: str | None) -> Path:
    """Move ``verified`` in the episodic profile; the fixture lists it as required."""
    if setting != "required":
        text = config.read_text(encoding="utf-8").replace('  "verified",\n', "", 1)
        if setting == "optional":
            text = text.replace('["invocations"]', '["invocations", "verified"]')
        config.write_text(text, encoding="utf-8")
    return config


def _explicit() -> CaptureCall:
    return call_from_mapping(json.loads(_lines(RC1)[0]))


def _replace(call: CaptureCall, **changes: str) -> CaptureCall:
    data = {
        "trigger": call.trigger,
        "bundle": call.bundle,
        "key": call.key,
        "title": call.title,
        "description": call.description,
        "statement": call.statement,
        "source_id": call.source_id,
        "source_resource": call.source_resource,
        "verified_by": call.verified_by,
        "at": call.at,
    }
    data.update(changes)
    return call_from_mapping(data)


def _capture_line(config: Path, line: str):
    return correct(config, call_from_mapping(json.loads(line)))


def _lines(path: Path) -> list[str]:
    return [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _document(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n")
    _, front, body = text.split("---\n", 2)
    if body.startswith("\n"):
        body = body[1:]
    return yaml.safe_load(front), body


def _snapshot(root: Path, *, dotfiles: bool = False) -> dict[str, bytes]:
    found: dict[str, bytes] = {}
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if not dotfiles and path.name.startswith("."):
            continue
        found[path.relative_to(root).as_posix()] = path.read_bytes()
    return found


def _okf(config: Path, bundle: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [_okf_bin(), "validate", "--config", str(config), "--bundle", bundle],
        check=False,
        capture_output=True,
        text=True,
    )


def _git(repo: Path, *args: str) -> None:
    subprocess.check_call(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            *args,
        ]
    )


def _legacy_specimen() -> str:
    return """---
type: correction
title: Stacked pull request merge base
description: A pull request merged into its parent branch after the parent landed never reaches main.
key: stacked-pr-merge-base
count: 2
status: stable
superseded_by: []
sources:
  - id: first-correction
    resource: "Correction during a stacked pull request merge."
  - id: repeat-correction
    resource: "The same correction repeated."
generated:
  by: process:strata-capture
  at: "2026-11-21T08:44:00Z"
verified:
  - by: human:fixture
    at: "2026-11-21T08:44:00Z"
---

A pull request merged into its parent branch after the parent landed never reaches main. Check the base before merging.[^first-correction][^repeat-correction]
"""


def _legacy_reserved_specimen() -> str:
    return """---
type: correction
title: Stacked pull request merge base
description: A pull request merged into its parent branch after the parent landed never reaches main.
key: stacked-pr-merge-base
count: 1
status: stable
superseded_by: []
sources:
  - id: log
    resource: "Reserved source."
generated:
  by: process:strata-capture
  at: "2026-11-21T08:44:00Z"
verified:
  - by: human:fixture
    at: "2026-11-21T08:44:00Z"
---

A pull request merged into its parent branch after the parent landed never reaches main. Check the base before merging.[^log]
"""


def _legacy_case_specimen() -> str:
    return """---
type: correction
title: Stacked pull request merge base
description: A pull request merged into its parent branch after the parent landed never reaches main.
key: stacked-pr-merge-base
count: 2
status: stable
superseded_by: []
sources:
  - id: Ticket-A
    resource: "First case form."
  - id: ticket-a
    resource: "Other case form."
generated:
  by: process:strata-capture
  at: "2026-11-21T08:44:00Z"
verified:
  - by: human:fixture
    at: "2026-11-21T08:44:00Z"
---

A pull request merged into its parent branch after the parent landed never reaches main. Check the base before merging.[^Ticket-A][^ticket-a]
"""


def _okf_bin() -> str:
    found = shutil.which("okf")
    if found:
        return found
    candidate = Path.home() / ".local" / "bin" / "okf"
    if candidate.is_file():
        return str(candidate)
    raise RuntimeError("okf 0.6.0 is not installed")


def _cli(*args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    src = str(ROOT / "src")
    env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-m", "strata", *args],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
