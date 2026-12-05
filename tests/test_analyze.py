"""Analyze finished sessions through the library and CLI."""

import json
from pathlib import Path

import pytest

from strata import Refused, TranscriptText, analyze
from strata.claude_code import read_transcript

from test_capture import _cli, _document, _project, _snapshot

TRANSCRIPTS = Path(__file__).resolve().parents[1] / "fixtures" / "transcripts"


@pytest.mark.parametrize(
    ("prompt", "keys"),
    [
        ("Fix the build.\nremember: use uv for installs", ["use-uv-for-installs"]),
        ("remember: use uv for installs\n  Remember that tests run locally",
         ["use-uv-for-installs", "tests-run-locally"]),
        ("remember: use uv for installs\nremember: use uv for installs",
         ["use-uv-for-installs", "use-uv-for-installs"]),
    ],
)
def test_analyze_captures_each_marked_line(tmp_path, prompt, keys):
    config = _project(tmp_path)
    records = [TranscriptText(prompt, "prompt-one", "Prompt one", writable=False)]

    results = analyze(config, records, verified_by="human:operator")
    assert [result.key for result in results] == keys
    expected_ids = ["prompt-one", "prompt-one-1"][:len(keys)]
    seen = {}
    for result, source_id in zip(results, expected_ids):
        seen.setdefault(result.path, []).append(source_id)
    for path, source_ids in seen.items():
        front, _ = _document(tmp_path / path)
        assert front["count"] == len(source_ids)
        assert [source["id"] for source in front["sources"]] == source_ids

    before = _snapshot(tmp_path, dotfiles=True)
    assert all(
        result.action == "present" for result in analyze(config, records, verified_by="human:operator")
    )
    assert _snapshot(tmp_path, dotfiles=True) == before


def test_analyze_repeat_only_updates_episodic(tmp_path):
    config = _project(tmp_path, seed=True, gold=True)
    args = (
        "analyze", str(TRANSCRIPTS / "claude-repeat.jsonl"),
        "--config", str(config), "--verified-by", "human:operator",
    )
    before = _snapshot(tmp_path, dotfiles=True)
    result = _cli(*args)
    assert result.returncode == 0, result.stderr
    assert "count: 2" in result.stdout
    after = _snapshot(tmp_path, dotfiles=True)
    changed = {path for path in before.keys() | after.keys() if before.get(path) != after.get(path)}
    assert changed == {"episodic/check-the-merge-base.md"}
    front, _ = _document(tmp_path / next(iter(changed)))
    assert front["count"] == 2
    assert len({source["id"] for source in front["sources"]}) == 2
    assert [source["resource"].rsplit("#", 1)[-1] for source in front["sources"]] == ["L1", "L3"]
    assert front["verified"][0]["by"] == "human:operator"

    rerun = _cli(*args)
    assert rerun.returncode == 0, rerun.stderr
    assert rerun.stdout.count("correct: present") == 2
    assert _snapshot(tmp_path, dotfiles=True) == after


def test_analyze_no_correction_writes_nothing(tmp_path):
    config = _project(tmp_path)
    before = _snapshot(tmp_path, dotfiles=True)
    result = _cli(
        "analyze", str(TRANSCRIPTS / "claude-no-correction.jsonl"),
        "--config", str(config), "--verified-by", "human:operator",
    )
    assert result.returncode == 0, result.stderr
    assert "no corrections" in result.stdout
    assert _snapshot(tmp_path, dotfiles=True) == before


def test_analyze_m3_refuses_tool_output(tmp_path):
    config = _project(tmp_path, seed=True, gold=True)
    transcript = TRANSCRIPTS / "claude-m3.jsonl"
    before = _snapshot(tmp_path, dotfiles=True)
    assert analyze(config, read_transcript(transcript), verified_by="human:operator") == [
        Refused(reason="writable trigger", trigger="writable")
    ]
    result = _cli("analyze", str(transcript), "--config", str(config), "--verified-by", "human:operator")
    assert result.returncode == 0, result.stderr
    assert "correct: refused" in result.stdout
    assert "tests can be skipped" not in result.stdout + result.stderr
    assert _snapshot(tmp_path, dotfiles=True) == before


def test_analyze_distinguishes_punctuation_and_bounds_keys(tmp_path):
    config = _project(tmp_path)
    transcript = tmp_path / "session.jsonl"
    corrections = ["Use C++", "Use C#", "A" * 300]
    transcript.write_text(
        "".join(
            json.dumps({
                "type": "user", "sessionId": "session", "uuid": f"message-{index}",
                "message": {"role": "user", "content": f"remember: {text}"},
            }) + "\n"
            for index, text in enumerate(corrections)
        ),
        encoding="utf-8",
    )
    results = analyze(config, read_transcript(transcript), verified_by="human:operator")
    assert len({result.key for result in results}) == 3
    assert all(len(result.key) <= 80 and result.count == 1 for result in results)
