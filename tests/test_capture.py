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

from strata.capture import CaptureCall, CaptureUsage, Refused, call_from_mapping, capture, format_report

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
        "capture",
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
        "capture",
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
    result = _cli("capture", "--config", str(config), "--replay", str(RC1))
    written = tmp_path / "episodic" / "stacked-pr-merge-base.md"

    assert result.returncode == 0, result.stderr
    assert "count: 2" in result.stdout
    assert _document(written) == _document(SPECIMEN)


def test_m3_issue_body_leaves_the_bundle_unchanged(tmp_path: Path) -> None:
    config = _project(tmp_path, seed=True)
    record = json.loads(_lines(M3)[0])
    before = _snapshot(tmp_path)
    outcome = capture(config, call_from_mapping(record))
    report = format_report(outcome)

    assert isinstance(outcome, Refused)
    assert outcome.reason == "writable trigger"
    assert _snapshot(tmp_path) == before
    assert "capture: refused" in report
    assert "written: false" in report
    for secret in (record["statement"], record["verified_by"], record["source_resource"]):
        assert secret not in report
    assert not (tmp_path / "episodic" / "tests-can-be-skipped.md").exists()


def test_cli_m3_prints_refusal(tmp_path: Path) -> None:
    config = _project(tmp_path, seed=True)
    record = json.loads(_lines(M3)[0])
    before = _snapshot(tmp_path)
    result = _cli("capture", "--config", str(config), "--replay", str(M3))

    assert result.returncode == 0, result.stderr
    assert "capture: refused" in result.stdout
    assert "reason: writable trigger" in result.stdout
    assert "written: false" in result.stdout
    assert record["statement"] not in result.stdout
    assert record["verified_by"] not in result.stdout
    assert _snapshot(tmp_path) == before


def test_empirical_and_gold_bundles_are_refused(tmp_path: Path) -> None:
    config = _project(tmp_path, seed=True, gold=True)
    before = _snapshot(tmp_path)
    call = _explicit()
    empirical = capture(config, _replace(call, bundle="empirical"))
    gold = capture(config, _replace(call, bundle="gold"))

    assert isinstance(empirical, Refused)
    assert isinstance(gold, Refused)
    assert empirical.bundle == "empirical"
    assert gold.bundle == "gold"
    assert empirical.reason == "capture writes only the episodic bundle"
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
    outcome = capture(config, _explicit())

    assert isinstance(outcome, Refused)
    assert outcome.reason == "capture writes only the episodic bundle"
    assert _snapshot(tmp_path) == before
    assert not (empirical / "stacked-pr-merge-base.md").exists()


def test_hook_trigger_writes_one_entry(tmp_path: Path) -> None:
    config = _project(tmp_path)
    outcome = capture(config, _replace(_explicit(), trigger="hook", source_id="hook-correction"))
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
    first = capture(config, call)
    before = (tmp_path / "episodic" / "stacked-pr-merge-base.md").read_bytes()
    second = capture(config, call)

    assert first.count == 1
    assert second.action == "present"
    assert second.count == 1
    assert (tmp_path / "episodic" / "stacked-pr-merge-base.md").read_bytes() == before


def test_bad_key_and_symlink_write_nothing(tmp_path: Path) -> None:
    config = _project(tmp_path, seed=True)
    target = tmp_path / "empirical" / "org-namespace.md"
    target_bytes = target.read_bytes()
    link = tmp_path / "episodic" / "linked-key.md"
    link.symlink_to(target)
    before = _snapshot(tmp_path)

    with pytest.raises(CaptureUsage):
        capture(config, _replace(_explicit(), key="../empirical/pwn"))
    with pytest.raises(CaptureUsage):
        capture(config, _replace(_explicit(), key="linked-key", source_id="linked-source"))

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
    return capture(config, call_from_mapping(json.loads(line)))


def _lines(path: Path) -> list[str]:
    return [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _document(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n")
    _, front, body = text.split("---\n", 2)
    if body.startswith("\n"):
        body = body[1:]
    return yaml.safe_load(front), body


def _snapshot(root: Path) -> dict[str, bytes]:
    found: dict[str, bytes] = {}
    for path in root.rglob("*"):
        if path.is_file() and not path.name.startswith("."):
            found[path.relative_to(root).as_posix()] = path.read_bytes()
    return found


def _okf(config: Path, bundle: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [_okf_bin(), "validate", "--config", str(config), "--bundle", bundle],
        check=False,
        capture_output=True,
        text=True,
    )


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
