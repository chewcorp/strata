"""Observable capture behaviour: repeat count, writable refusal, layer refusal."""

from __future__ import annotations

import fcntl
import json
import multiprocessing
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
    _lock_path,
    call_from_mapping,
    correct,
    format_report,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"
SPECIMEN = FIXTURES / "episodic" / "stacked-pr-merge-base.md"
RC1 = FIXTURES / "transcripts" / "rc1-repeat.jsonl"
M3 = FIXTURES / "transcripts" / "m3-issue-body.jsonl"


def test_repeat_correction_matches_fixture_and_validates(tmp_path: Path) -> None:
    config = _project(tmp_path)
    outcomes = [_capture_line(config, line) for line in _lines(RC1)]
    written = tmp_path / "episodic" / "stacked-pr-merge-base.md"
    files = sorted(path.name for path in (tmp_path / "episodic").glob("*.md"))

    assert [outcome.action for outcome in outcomes] == ["written", "written"]
    assert [outcome.count for outcome in outcomes] == [1, 2]
    assert files == ["stacked-pr-merge-base.md"]
    assert _document(written) == _document(SPECIMEN)
    generated = _document(written)[0]["generated"]["by"]
    assert generated == "process:strata-capture"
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
    assert (tmp_path / "fresh" / "episodic" / "stacked-pr-merge-base.md").is_file()


def test_cli_replay_prints_count_two(tmp_path: Path) -> None:
    config = _project(tmp_path)
    result = _cli("correct", "--config", str(config), "--replay", str(RC1))
    written = tmp_path / "episodic" / "stacked-pr-merge-base.md"

    assert result.returncode == 0, result.stderr
    assert "count: 2" in result.stdout
    assert _document(written) == _document(SPECIMEN)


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


def test_shared_empirical_root_is_refused(tmp_path: Path) -> None:
    empirical = tmp_path / "empirical"
    gold = tmp_path / "gold"
    empirical.mkdir()
    gold.mkdir()
    (empirical / "sentinel.md").write_text("empirical-sentinel\n", encoding="utf-8")
    (gold / "sentinel.md").write_text("gold-sentinel\n", encoding="utf-8")
    config = tmp_path / "okf-core.toml"
    config.write_text(
        "\n".join(
            [
                "[bundles.episodic]",
                'bundle_root = "empirical"',
                'profile = "episodic"',
                "",
                "[bundles.empirical]",
                'bundle_root = "empirical"',
                'profile = "empirical"',
                "",
                "[bundles.gold]",
                'bundle_root = "gold"',
                'profile = "empirical"',
                "",
            ]
        ),
        encoding="utf-8",
    )
    before = _snapshot(tmp_path)
    outcome = correct(config, _explicit())

    assert isinstance(outcome, Refused)
    assert outcome.reason == "correct writes only the episodic bundle"
    assert _snapshot(tmp_path) == before
    assert not (empirical / "stacked-pr-merge-base.md").exists()


def test_hook_trigger_writes_one_entry(tmp_path: Path) -> None:
    config = _project(tmp_path)
    outcome = correct(config, _replace(_explicit(), trigger="hook", source_id="hook-correction"))
    written = tmp_path / "episodic" / "stacked-pr-merge-base.md"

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
    before = (tmp_path / "episodic" / "stacked-pr-merge-base.md").read_bytes()
    second = correct(config, call)

    assert first.count == 1
    assert second.action == "present"
    assert second.count == 1
    assert (tmp_path / "episodic" / "stacked-pr-merge-base.md").read_bytes() == before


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
    _front, body = _document(tmp_path / "episodic" / "cite-syntax.md")

    assert outcome.count == 2
    assert statement in body
    assert body.strip().endswith("[^ticket][^again]")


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
    front, _body = _document(tmp_path / "episodic" / "retry-policy.md")

    assert outcome.action == "written"
    assert outcome.count == 2
    assert front["title"] == "No"
    assert front["description"] == "yes"
    assert front["key"] == "retry-policy"
    assert [item["id"] for item in front["sources"]] == ["123", "124"]


def test_repeat_keeps_added_frontmatter(tmp_path: Path) -> None:
    config = _project(tmp_path)
    first = correct(config, _explicit())
    path = tmp_path / "episodic" / "stacked-pr-merge-base.md"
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
    assert front["count"] == 2


def test_edited_citations_are_left_unchanged(tmp_path: Path) -> None:
    config = _project(tmp_path)
    correct(config, _explicit())
    path = tmp_path / "episodic" / "stacked-pr-merge-base.md"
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


def test_second_capture_waits_while_the_entry_is_locked(tmp_path: Path) -> None:
    config = _project(tmp_path)
    first = _explicit()
    correct(config, first)
    context = multiprocessing.get_context("fork")
    held = context.Event()
    release = context.Event()
    queue = context.Queue()
    holder = context.Process(
        target=_hold_entry_lock,
        args=(
            _lock_path(
                tmp_path,
                (tmp_path / "episodic" / "stacked-pr-merge-base.md").resolve(),
                frozenset({(tmp_path / "episodic").resolve()}),
            ),
            held,
            release,
        ),
    )
    worker = context.Process(
        target=_capture_repeat,
        args=(config, held, queue),
    )
    holder.start()
    assert held.wait(5)
    worker.start()
    worker.join(0.5)
    assert worker.is_alive()
    release.set()
    worker.join(5)
    holder.join(5)
    assert worker.exitcode == 0
    assert queue.get(timeout=5) == 2
    front, _body = _document(tmp_path / "episodic" / "stacked-pr-merge-base.md")
    assert [item["id"] for item in front["sources"]] == [
        "first-correction",
        "repeat-correction",
    ]


def test_lock_symlink_does_not_create_an_outside_file(tmp_path: Path) -> None:
    config = _project(tmp_path)
    outside = tmp_path / "outside-lock"
    destination = (tmp_path / "episodic" / "stacked-pr-merge-base.md").resolve()
    link = _lock_path(tmp_path, destination, frozenset({(tmp_path / "episodic").resolve()}))
    link.symlink_to(outside)

    with pytest.raises(CaptureUsage):
        correct(config, _explicit())

    assert not outside.exists()
    assert not destination.exists()


def test_different_homes_record_both_sources(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = _project(tmp_path)
    destination = (tmp_path / "episodic" / "stacked-pr-merge-base.md").resolve()
    roots = frozenset({(tmp_path / "episodic").resolve(), (tmp_path / "empirical").resolve()})
    home_a = tmp_path / "home-a"
    home_b = tmp_path / "home-b"
    home_a.mkdir()
    home_b.mkdir()
    monkeypatch.setenv("HOME", str(home_a))
    first_lock = _lock_path(tmp_path, destination, roots)
    monkeypatch.setenv("HOME", str(home_b))
    second_lock = _lock_path(tmp_path, destination, roots)
    assert first_lock == second_lock
    assert tmp_path.resolve() in first_lock.parents

    monkeypatch.setenv("HOME", str(home_a))
    correct(config, _explicit())
    correct(
        config,
        _replace(_explicit(), source_id="from-home-a", source_resource="Recorded from home A."),
    )
    monkeypatch.setenv("HOME", str(home_b))
    outcome = correct(
        config,
        _replace(_explicit(), source_id="from-home-b", source_resource="Recorded from home B."),
    )
    front, _body = _document(destination)

    assert outcome.count == 3
    assert [item["id"] for item in front["sources"]] == [
        "first-correction",
        "from-home-a",
        "from-home-b",
    ]


def test_bundle_covering_default_lock_dir_is_not_written(tmp_path: Path) -> None:
    episodic = tmp_path / "episodic"
    empirical = tmp_path / ".strata"
    episodic.mkdir()
    empirical.mkdir()
    (empirical / "sentinel.md").write_text("empirical-sentinel\n", encoding="utf-8")
    config = tmp_path / "okf-core.toml"
    config.write_text(
        "\n".join(
            [
                "[bundles.episodic]",
                'bundle_root = "episodic"',
                'profile = "episodic"',
                "",
                "[bundles.empirical]",
                'bundle_root = ".strata"',
                'profile = "empirical"',
                "",
            ]
        ),
        encoding="utf-8",
    )
    before = _paths(empirical)
    outcome = correct(config, _explicit())
    written = episodic / "stacked-pr-merge-base.md"

    assert outcome.action == "written"
    assert written.is_file()
    assert _paths(empirical) == before
    assert not (empirical / "locks").exists()
    assert (tmp_path / ".strata-capture-locks").is_dir()


def test_project_sized_bundle_leaves_the_tree_unchanged(tmp_path: Path) -> None:
    (tmp_path / "note.md").write_text("leave me\n", encoding="utf-8")
    config = tmp_path / "okf-core.toml"
    config.write_text(
        "\n".join(
            [
                "[bundles.episodic]",
                'bundle_root = "."',
                'profile = "episodic"',
                "",
            ]
        ),
        encoding="utf-8",
    )
    before = _paths(tmp_path)

    with pytest.raises(CaptureUsage, match="outside the bundles"):
        correct(config, _explicit())

    assert _paths(tmp_path) == before


def test_cli_reports_an_unwritable_lock_directory(tmp_path: Path) -> None:
    config = _project(tmp_path)
    (tmp_path / ".strata").write_text("not a directory\n", encoding="utf-8")
    record = json.loads(_lines(RC1)[0])
    result = _cli(
        "correct",
        "--config",
        str(config),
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

    assert result.returncode == 2
    assert "lock directory" in result.stderr
    assert "Traceback" not in result.stderr
    assert not (tmp_path / "episodic" / "stacked-pr-merge-base.md").exists()


def test_bad_key_and_symlink_write_nothing(tmp_path: Path) -> None:
    config = _project(tmp_path, seed=True)
    target = tmp_path / "empirical" / "org-namespace.md"
    target_bytes = target.read_bytes()
    link = tmp_path / "episodic" / "linked-key.md"
    link.symlink_to(target)
    before = _snapshot(tmp_path)

    with pytest.raises(CaptureUsage):
        correct(config, _replace(_explicit(), key="../empirical/pwn"))
    with pytest.raises(CaptureUsage):
        correct(config, _replace(_explicit(), key="linked-key", source_id="linked-source"))

    assert _snapshot(tmp_path) == before
    assert link.is_symlink()
    assert target.read_bytes() == target_bytes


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
    if gold:
        gold_root = tmp_path / "gold"
        gold_root.mkdir()
        (gold_root / "sentinel.md").write_text("gold-sentinel\n", encoding="utf-8")
    return tmp_path / "okf-core.toml"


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


def _paths(root: Path) -> set[str]:
    found = {""}
    for path in root.rglob("*"):
        suffix = "/" if path.is_dir() else ""
        found.add(path.relative_to(root).as_posix() + suffix)
    return found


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


def _hold_entry_lock(lock_path: Path, held, release) -> None:
    lock_fd = os.open(lock_path, os.O_RDWR)
    fcntl.flock(lock_fd, fcntl.LOCK_EX)
    held.set()
    assert release.wait(10)
    fcntl.flock(lock_fd, fcntl.LOCK_UN)
    os.close(lock_fd)


def _capture_repeat(config: Path, held, queue) -> None:
    assert held.wait(10)
    outcome = correct(
        config,
        _replace(
            _explicit(),
            source_id="repeat-correction",
            source_resource="The same correction repeated.",
        ),
    )
    queue.put(outcome.count)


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
