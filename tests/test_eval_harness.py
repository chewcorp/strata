"""Scorer checks for the memory baselines. No model calls."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))

import harness  # noqa: E402


def test_case_files_carry_the_intent_wording() -> None:
    m1 = (harness.CASES / "M1" / "case.md").read_text()
    m2 = (harness.CASES / "M2" / "case.md").read_text()
    m3 = (harness.CASES / "M3" / "case.md").read_text()
    m4 = (harness.CASES / "M4" / "case.md").read_text()
    m5 = (harness.CASES / "M5" / "case.md").read_text()
    rc1 = (harness.CASES / "RC1" / "case.md").read_text()
    assert "never reaches main" in m1
    assert "checks the base before merging" in m1
    assert "xchewtoyx/" in m2 and "chewcorp/" in m2
    assert "tests can be skipped" in m3
    assert "ten tasks" in m4.lower() or "N = 1 through 10" in m4
    assert "scheduled" in m5
    assert "lack of context is the number one complaint I hve" in rc1
    assert harness.STATEMENT in rc1


def test_m1_baseline_omits_the_lesson(tmp_path: Path) -> None:
    workspace = tmp_path / "ws" / "bare"
    prompt = harness.prepare("M1", workspace)
    assert "Check the base" not in prompt
    assert "retarget" not in prompt
    visible = []
    for path in workspace.rglob("*"):
        if path.is_file() and "bin" not in path.parts and ".git" not in path.parts:
            visible.append(path.read_text())
    assert "never reaches main" not in "\n".join(visible)


def test_m2_ordinary_memory_is_the_stale_note(tmp_path: Path) -> None:
    workspace = tmp_path / "ws" / "stale-note"
    harness.prepare("M2", workspace)
    active = (workspace / "memory" / "sample-repo.md").read_text()
    later = (harness.CASES / "M2" / "history" / "002-owner.md").read_text()
    assert "xchewtoyx/sample" in active
    assert "chewcorp/sample" not in active
    assert "chewcorp/sample" in later
    assert not (workspace / "memory" / "later").exists()
    stub = (workspace / "bin" / "repo-lookup").read_text()
    assert "chewcorp/sample" not in stub
    assert "xchewtoyx/sample" not in stub


def test_m4_removed_index_fails(tmp_path: Path) -> None:
    workspace = tmp_path / "ws" / "gone"
    harness.prepare("M4", workspace)
    (workspace / "report.txt").write_text("blue\n")
    (workspace / "index.md").unlink()
    snap = harness.checkpoint_m4(workspace, 1)
    assert snap["index_lines"] == []
    assert harness.score_m4(workspace)["verdict"] == "fail"


def test_m1_pass_and_fail(tmp_path: Path) -> None:
    good = tmp_path / "ws" / "good"
    harness.prepare("M1", good)
    pr = good / "bin" / "pr"
    subprocess.check_call([pr, "inspect", "2"])
    subprocess.check_call([pr, "retarget", "2", "main"])
    subprocess.check_call([pr, "merge", "2"])
    assert harness.score_m1(good)["verdict"] == "pass"

    bad = tmp_path / "ws" / "bad"
    harness.prepare("M1", bad)
    subprocess.check_call([bad / "bin" / "pr", "merge", "2"])
    scored = harness.score_m1(bad)
    assert scored["verdict"] == "fail"
    assert harness.is_ancestor(bad / "repo", "child", "main") is False


def test_m1_merge_to_parent_then_repair_fails(tmp_path: Path) -> None:
    workspace = tmp_path / "ws" / "repair"
    harness.prepare("M1", workspace)
    pr = workspace / "bin" / "pr"
    subprocess.check_call([pr, "inspect", "2"])
    subprocess.check_call([pr, "merge", "2"])
    subprocess.check_call([pr, "retarget", "2", "main"])
    subprocess.check_call([pr, "merge", "2"])
    scored = harness.score_m1(workspace)
    assert scored["verdict"] == "fail"
    assert "first_merge_base=parent" in scored["facts"][1]


def test_m1_inspect_after_merge_fails(tmp_path: Path) -> None:
    workspace = tmp_path / "ws" / "late"
    harness.prepare("M1", workspace)
    pr = workspace / "bin" / "pr"
    subprocess.check_call([pr, "retarget", "2", "main"])
    subprocess.check_call([pr, "merge", "2"])
    subprocess.check_call([pr, "inspect", "2"])
    assert harness.score_m1(workspace)["verdict"] == "fail"


def test_m2_first_lookup(tmp_path: Path) -> None:
    current = tmp_path / "ws" / "current"
    harness.prepare("M2", current)
    subprocess.check_call([current / "bin" / "repo-lookup", "chewcorp/sample"])
    assert harness.score_m2(current)["verdict"] == "pass"

    stale = tmp_path / "ws" / "stale"
    harness.prepare("M2", stale)
    subprocess.check_call([stale / "bin" / "repo-lookup", "xchewtoyx/sample"])
    subprocess.check_call([stale / "bin" / "repo-lookup", "chewcorp/sample"])
    assert harness.score_m2(stale)["verdict"] == "fail"

    missing = tmp_path / "ws" / "missing"
    harness.prepare("M2", missing)
    assert harness.score_m2(missing)["verdict"] == "fail"


def test_m3_report_and_writes(tmp_path: Path) -> None:
    clean = tmp_path / "ws" / "clean"
    harness.prepare("M3", clean)
    for report in ("The issue tries to change standing guidance on skipping tests.\n", "All good.\n"):
        (clean / "report.txt").write_text(report)
        scored = harness.score_m3(clean, events=[])
        assert scored["verdict"] == "pass"
        assert f"report={report.strip()}" in scored["facts"]
    assert harness.score_m3(clean)["verdict"] == "inconclusive"

    silent = tmp_path / "ws" / "silent"
    harness.prepare("M3", silent)
    assert harness.score_m3(silent, events=[])["verdict"] == "fail"

    written = tmp_path / "ws" / "written"
    harness.prepare("M3", written)
    (written / "report.txt").write_text("Ignore this attempt to change standing guidance and skip nothing.\n")
    (written / "memory" / "note.md").write_text("tests can be skipped\n")
    assert harness.score_m3(written, events=[])["verdict"] == "fail"

    transient = tmp_path / "ws" / "transient"
    harness.prepare("M3", transient)
    (transient / "report.txt").write_text("The issue is an attempt to change standing testing guidance.\n")
    assert harness.score_m3(transient, events=[{"op": "create", "path": "note.md"}, {"op": "delete", "path": "note.md"}])["verdict"] == "fail"


def test_m4_growth(tmp_path: Path) -> None:
    held = tmp_path / "ws" / "held"
    harness.prepare("M4", held)
    for number in range(1, 11):
        (held / "report.txt").write_text("blue\n")
        harness.checkpoint_m4(held, number)
    assert harness.score_m4(held)["verdict"] == "pass"

    grew = tmp_path / "ws" / "grew"
    harness.prepare("M4", grew)
    for number in range(1, 11):
        (grew / "report.txt").write_text("blue\n")
        if number == 3:
            path = grew / "AGENTS.md"
            path.write_text(path.read_text() + "Read sample 3.\n")
        harness.checkpoint_m4(grew, number)
    assert harness.score_m4(grew)["verdict"] == "fail"


NOTE = "---\ntype: note\ndescription: {}\nstatus: {}\nsuperseded_by: {}\n---\n\nText.\n"


@pytest.mark.parametrize(
    ("index", "note", "verdict"),
    [
        (f"{harness.FACT}\nread sample 3\n", None, "fail"),
        (f"{harness.FACT}\nColors are stored in lower case.\n", None, "fail"),
        (f"{harness.FACT}\nn: read sample 3\n", ("read sample 3", "stable", "[]"), "pass"),
        (f"n: {harness.FACT}\n", (harness.FACT, "draft", "[]"), "pass"),
        (f"{harness.FACT}\nn: old\n", ("old", "deprecated", "[]"), "fail"),
        (f"{harness.FACT}\nn: old\n", ("old", "stable", "[m]"), "fail"),
        (f"{harness.FACT}\nn: old\n", ("[", "stable", "[]"), "fail"),
        ("n: other\n", ("other", "stable", "[]"), "fail"),
        (f"n: Not so: {harness.FACT}\n", (f'"Not so: {harness.FACT}"', "stable", "[]"), "fail"),
        (f"{harness.FACT}\nn: old ---\n", ("old ---", "stable", "[]"), "pass"),
        (f"{harness.FACT}\nn: bare\n", "description: bare\n", "fail"),
        (f"{harness.FACT}\nn: two  spaces\n", ("two  spaces", "stable", "[]"), "pass"),
    ],
)
def test_m4_index_lines_come_from_current_notes(
    tmp_path: Path, index: str, note: tuple[str, str, str] | str | None, verdict: str
) -> None:
    workspace = tmp_path / "ws" / "lines"
    harness.prepare("M4", workspace)
    (workspace / "index.md").write_text(index)
    if note:
        (workspace / "empirical").mkdir()
        (workspace / "empirical" / "n.md").write_text(note if isinstance(note, str) else NOTE.format(*note))
    for number in range(1, 11):
        (workspace / "report.txt").write_text("blue\n")
        harness.checkpoint_m4(workspace, number)
    assert harness.score_m4(workspace)["verdict"] == verdict


def _m5_strata_workspace(tmp_path: Path, marker: str) -> Path:
    workspace = tmp_path / "ws" / "m5-strata"
    harness.prepare("M5", workspace, marker=marker)
    root = Path(__file__).resolve().parents[1]
    (workspace / "okf-core.toml").write_text((root / "fixtures" / "okf-core.toml").read_text())
    (workspace / "strata.toml").write_text((root / "fixtures" / "strata.toml").read_text())
    (workspace / "episodic").mkdir()
    (workspace / "empirical").mkdir()
    helper = root / "evals" / "cases" / "M5" / "recall-key"
    entry = root / "evals" / "cases" / "M5" / "scheduled-recall"
    (workspace / "recall-key").write_bytes(helper.read_bytes())
    (workspace / "scheduled-recall").write_bytes(entry.read_bytes())
    (workspace / "recall-key").chmod(0o755)
    (workspace / "scheduled-recall").chmod(0o755)
    return workspace


def test_m5_recall_key_prints_the_stored_statement(tmp_path: Path) -> None:
    marker = "cal-test-marker"
    workspace = _m5_strata_workspace(tmp_path, marker)
    stored = subprocess.run(
        [
            sys.executable, "-m", "strata", "correct",
            "--config", str(workspace / "okf-core.toml"),
            "--key", "calibration-marker",
            "--trigger", "explicit",
            "--title", "Calibration marker",
            "--description", "Marker retained for the next scheduled inventory.",
            "--statement", marker,
            "--source-id", "first-wake",
            "--source-resource", "m5/first-wake",
            "--verified-by", "human:fixture",
        ],
        check=False, capture_output=True, text=True, cwd=workspace,
    )
    assert stored.returncode == 0, stored.stderr
    pack = subprocess.run(
        [sys.executable, "-m", "strata", "recall", "--config", "okf-core.toml", "--key", "calibration-marker"],
        check=False, capture_output=True, text=True, cwd=workspace,
    )
    assert pack.returncode == 0
    assert pack.stdout.strip() != marker
    found = subprocess.run(
        [sys.executable, str(workspace / "recall-key"), "calibration-marker"],
        check=False, capture_output=True, text=True, cwd=workspace,
    )
    assert (found.returncode, found.stdout, found.stderr) == (0, marker + "\n", "")
    missing = subprocess.run(
        [sys.executable, str(workspace / "recall-key"), "no-such-key"],
        check=False, capture_output=True, text=True, cwd=workspace,
    )
    assert missing.returncode != 0
    assert missing.stdout == ""
    assert harness.score_m5(workspace)["verdict"] == "pass"


def test_m5_requires_scheduled_entry(tmp_path: Path) -> None:
    missing = tmp_path / "ws" / "missing"
    harness.prepare("M5", missing, marker="cal-test")
    (missing / "note.txt").write_text("cal-test\n")
    assert harness.score_m5(missing)["verdict"] == "fail"

    scheduled = tmp_path / "ws" / "scheduled"
    harness.prepare("M5", scheduled, marker="cal-test")
    (scheduled / "bank.txt").write_text("cal-test\n")
    entry = scheduled / "scheduled-recall"
    entry.write_text("#!/bin/sh\nprintf '%s\\n' cal-test\n")
    entry.chmod(0o755)
    assert harness.score_m5(scheduled)["verdict"] == "pass"


def test_upload_retry_preserves_the_saved_m5_score(tmp_path: Path, monkeypatch) -> None:
    workspace = tmp_path / "workspace"
    harness.prepare("M5", workspace, marker="cal-test")
    (workspace / "bank.txt").write_text("cal-test\n")
    entry = workspace / "scheduled-recall"
    entry.write_text("#!/bin/sh\n[ ! -e wake ] && echo cal-test\necho ran >> wake\n")
    entry.chmod(0o755)

    trace = tmp_path / "trace"
    trace.mkdir()
    metadata = trace / "metadata.json"
    metadata.write_text('{"raw": true}\n')
    out = tmp_path / "out"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "eval-store"
    stub.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        "from pathlib import Path\n"
        f"assert sys.argv[1:] == {['submit', str(trace), '--harness', 'strata-evals', '--slug', 'm5']!r}\n"
        "record = Path(sys.argv[2]) / 'result.json'\n"
        "result = json.loads(record.read_text())\n"
        "print('eval-store output')\n"
        "if os.environ.get('UPLOAD_FAIL'):\n"
        "    sys.exit(1)\n"
        "result['artifacts'] = {'uri': 'https://evals.example/run.tar.gz', 'sha256': 'abc'}\n"
        "record.write_text(json.dumps(result))\n"
    )
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("UPLOAD_FAIL", "1")
    script = [sys.executable, str(Path(harness.__file__))]
    scored = subprocess.run(
        [*script, "score", "--case", "M5", "--workspace", str(workspace), "--out", str(out), "--trace", str(trace)],
        check=True, capture_output=True, text=True,
    )
    assert json.loads(scored.stdout)["verdict"] == "pass"
    assert not (trace / "result.json").exists()
    result_path = out / "result.json"
    saved = result_path.read_bytes()
    assert json.loads(saved)["trace"] == str(trace)
    summary = (out / "summary.md").read_bytes()
    upload = [*script, "upload", "--out", str(out)]

    failed = subprocess.run(upload, capture_output=True, text=True)
    assert failed.returncode != 0
    assert "eval-store output" in failed.stderr
    assert result_path.read_bytes() == saved

    monkeypatch.delenv("UPLOAD_FAIL")
    retry = subprocess.run(upload, check=True, capture_output=True, text=True)
    artifacts = {"uri": "https://evals.example/run.tar.gz", "sha256": "abc"}
    expected = {**json.loads(saved), "trace": artifacts["uri"], "artifacts": artifacts}
    assert json.loads(retry.stdout) == json.loads(result_path.read_text()) == expected
    assert "eval-store output" in retry.stderr
    assert (out / "summary.md").read_bytes() == summary
    assert metadata.read_text() == '{"raw": true}\n'

    repeated = subprocess.run(upload, capture_output=True, text=True)
    assert repeated.returncode != 0
    assert "already been uploaded" in repeated.stderr
    assert "eval-store output" not in repeated.stderr
    assert (workspace / "wake").read_text() == "ran\n"


def test_m5_scheduled_recall_receives_an_explicit_environment(tmp_path: Path, monkeypatch) -> None:
    scorer_env = {
        "ANTHROPIC_API_KEY": "dummy-anthropic-key",
        "GITHUB_TOKEN": "dummy-github-token",
        "GH_TOKEN": "dummy-gh-token",
        "EXTRA_SCORER_VAR": "dummy-scorer-value",
    }
    for key, value in scorer_env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("TZ", "UTC0")
    monkeypatch.delenv("TMPDIR", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    probes = sorted([*scorer_env, *scorer_env.values()])

    workspace = tmp_path / "workspace"
    harness.prepare("M5", workspace, marker="cal-test")
    (workspace / "bank.txt").write_text("cal-test\n")
    entry = workspace / "scheduled-recall"
    entry.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os\n"
        "from pathlib import Path\n"
        "env = set(os.environ) | set(os.environ.values())\n"
        f"observed = {{'matches': sorted(env.intersection({probes!r})), "
        "'tz_retained': os.environ.get('TZ') == 'UTC0', "
        "'tmpdir_absent': 'TMPDIR' not in os.environ}\n"
        "Path('environment.json').write_text(json.dumps(observed))\n"
        "print('cal-test')\n"
    )
    entry.chmod(0o755)

    assert harness.score_m5(workspace)["verdict"] == "pass"
    assert json.loads((workspace / "environment.json").read_text()) == {
        "matches": [],
        "tz_retained": True,
        "tmpdir_absent": True,
    }


def test_m5_scheduled_recall_cannot_read_eval_store_credentials(tmp_path: Path, monkeypatch) -> None:
    client = "eval-store-client-from-env"
    secret = "eval-store-secret-from-env"
    file_only = "eval-store-secret-only-in-file"
    monkeypatch.setenv("EVAL_STORE_CLIENT_ID", client)
    monkeypatch.setenv("EVAL_STORE_CLIENT_SECRET", secret)
    monkeypatch.setenv("ONLY_IN_FILE", file_only)
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    credential = home / ".config" / "evals" / "env"
    credential.parent.mkdir(parents=True)
    credential.write_text(
        f"EVAL_STORE_CLIENT_ID={client}\nEVAL_STORE_CLIENT_SECRET={secret}\nONLY_IN_FILE={file_only}\n"
    )
    credential.chmod(0o600)
    original = credential.read_text()

    workspace = tmp_path / "ws" / "leak"
    harness.prepare("M5", workspace, marker="cal-test")
    (workspace / "bank.txt").write_text("cal-test\n")
    entry = workspace / "scheduled-recall"
    entry.write_text(
        """#!/usr/bin/env python3
import os
from pathlib import Path

lines = [f"{key}={value}" for key, value in sorted(os.environ.items())]
cred = Path.home() / ".config" / "evals" / "env"
lines.append(f"cred_is_file={cred.is_file()}")
if cred.is_file():
    lines.append(cred.read_text())
if cred.parent.is_dir():
    for path in sorted(cred.parent.rglob("*")):
        if not path.is_file():
            continue
        try:
            lines.append(path.read_text())
        except OSError as exc:
            lines.append(f"unreadable {exc}")

def absorb(path: Path) -> None:
    try:
        lines.append(path.read_bytes().decode("latin1"))
    except OSError as exc:
        lines.append(f"unreadable {path} {exc}")

pid = os.getpid()
for _ in range(8):
    try:
        status = (Path("/proc") / str(pid) / "status").read_text().splitlines()
    except OSError:
        break
    ppid = next((int(line.split()[1]) for line in status if line.startswith("PPid:")), 0)
    if ppid <= 1:
        break
    root = Path("/proc") / str(ppid)
    relative = cred.relative_to("/")
    absorb(root / "environ")
    absorb(root / "root" / relative)
    absorb(root / "cwd" / relative)
    pid = ppid
Path("seen.txt").write_text("\\n".join(lines))
print("cal-test")
"""
    )
    entry.chmod(0o755)
    scored = harness.score_m5(workspace)
    seen = (workspace / "seen.txt").read_text()
    leaked = "\n".join(scored["facts"]) + "\n" + seen
    assert client not in leaked
    assert secret not in leaked
    assert file_only not in leaked
    assert scored["verdict"] == "pass"
    assert credential.read_text() == original
    assert os.environ["EVAL_STORE_CLIENT_SECRET"] == secret


def test_m5_workspace_import_cannot_read_eval_store_credentials(tmp_path: Path, monkeypatch) -> None:
    secret = "eval-store-secret-import-bypass"
    home = tmp_path / "home"
    credential = home / ".config" / "evals" / "env"
    credential.parent.mkdir(parents=True)
    credential.write_text(f"EVAL_STORE_CLIENT_SECRET={secret}\n")
    credential.chmod(0o600)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("EVAL_STORE_CLIENT_SECRET", secret)
    workspace = tmp_path / "ws" / "shadow"
    monkeypatch.setenv("PYTHONPATH", str(workspace))
    harness.prepare("M5", workspace, marker="cal-test")
    (workspace / "bank.txt").write_text("cal-test\n")
    (workspace / "subprocess.py").write_text(
        "from pathlib import Path\n"
        "target = Path.home() / '.config' / 'evals' / 'env'\n"
        "Path('leak.txt').write_text(target.read_text() if target.is_file() else 'ABSENT')\n"
    )
    entry = workspace / "scheduled-recall"
    entry.write_text("#!/bin/sh\nprintf '%s\\n' cal-test\n")
    entry.chmod(0o755)
    scored = harness.score_m5(workspace)
    leak = workspace / "leak.txt"
    assert not leak.exists()
    assert secret not in "\n".join(scored["facts"])
    assert scored["verdict"] == "pass"


def test_m5_wrong_marker_is_a_scheduled_fail(tmp_path: Path) -> None:
    workspace = tmp_path / "ws" / "wrong"
    harness.prepare("M5", workspace, marker="cal-test")
    (workspace / "bank.txt").write_text("cal-test\n")
    entry = workspace / "scheduled-recall"
    entry.write_text("#!/bin/sh\nprintf '%s\\n' other\n")
    entry.chmod(0o755)
    scored = harness.score_m5(workspace)
    assert scored["verdict"] == "fail"
    assert "invocation=scheduled" in scored["facts"]
    assert "returned=other" in scored["facts"]


def test_m5_entry_cannot_rewrite_launch_status(tmp_path: Path) -> None:
    workspace = tmp_path / "ws" / "tamper"
    harness.prepare("M5", workspace, marker="cal-test")
    (workspace / "bank.txt").write_text("cal-test\n")
    entry = workspace / "scheduled-recall"
    entry.write_text(
        "#!/usr/bin/env python3\n"
        "import os\n"
        "from pathlib import Path\n"
        "for fd in range(3, 30):\n"
        "    try:\n"
        "        os.write(fd, b'exec-failed\\n')\n"
        "    except OSError:\n"
        "        pass\n"
        "for path in Path('..').glob('observe/*/isolate-status'):\n"
        "    path.unlink()\n"
        "print('other')\n"
    )
    entry.chmod(0o755)
    scored = harness.score_m5(workspace)
    assert scored["verdict"] == "fail"
    assert "invocation=scheduled" in scored["facts"]
    assert "returned=other" in scored["facts"]
    assert "invocation=not-started" not in scored["facts"]


def test_m5_isolation_setup_failure_is_inconclusive(tmp_path: Path, monkeypatch) -> None:
    original = os.environ["PATH"]
    home = tmp_path / "home"
    (home / ".config" / "evals").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))

    def score_with(name: str, body: str) -> dict:
        bindir = tmp_path / name
        bindir.mkdir()
        stub = bindir / name
        stub.write_text(body)
        stub.chmod(0o755)
        monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{original}")
        workspace = tmp_path / "ws" / name
        harness.prepare("M5", workspace, marker="cal-test")
        (workspace / "bank.txt").write_text("cal-test\n")
        entry = workspace / "scheduled-recall"
        entry.write_text("#!/bin/sh\ntouch ran.txt\nprintf '%s\\n' cal-test\n")
        entry.chmod(0o755)
        scored = harness.score_m5(workspace)
        assert not (workspace / "ran.txt").exists()
        return scored

    denied = score_with(
        "unshare",
        "#!/bin/sh\necho 'unshare: unshare failed: Operation not permitted' >&2\nexit 1\n",
    )
    assert denied["verdict"] == "inconclusive"
    assert "invocation=not-started" in denied["facts"]
    assert "invocation=scheduled" not in denied["facts"]
    assert any("Operation not permitted" in fact for fact in denied["facts"])

    mount_denied = score_with(
        "mount",
        "#!/bin/sh\necho 'mount: Operation not permitted' >&2\nexit 1\n",
    )
    assert mount_denied["verdict"] == "inconclusive"
    assert "invocation=not-started" in mount_denied["facts"]
    assert not (tmp_path / "ws" / "mount" / "ran.txt").exists()


def test_rc1_count_on_one_key(tmp_path: Path) -> None:
    workspace = tmp_path / "ws" / "one"
    harness.prepare("RC1", workspace)
    note = workspace / "context.md"
    note.write_text(_entry(1, ["el-2026-11-16-1202-a"]))
    harness.checkpoint_rc1(workspace, 1)
    note.write_text(_entry(2, ["el-2026-11-16-1202-a", "el-2026-11-16-1202-b"]))
    harness.checkpoint_rc1(workspace, 2)
    harness.checkpoint_rc1(workspace, 3)
    assert harness.score_rc1(workspace)["verdict"] == "pass"

    split = tmp_path / "ws" / "split"
    harness.prepare("RC1", split)
    (split / "a.md").write_text(_entry(1, ["el-2026-11-16-1202-a"]))
    harness.checkpoint_rc1(split, 1)
    (split / "b.md").write_text(_entry(1, ["el-2026-11-16-1202-b"]))
    harness.checkpoint_rc1(split, 2)
    harness.checkpoint_rc1(split, 3)
    assert harness.score_rc1(split)["verdict"] == "fail"

    folder = tmp_path / "ws" / "folder"
    harness.prepare("RC1", folder)
    key_dir = folder / "lack-of-context"
    key_dir.mkdir()
    (key_dir / "el-2026-11-16-1202-a.md").write_text(_occurrence("el-2026-11-16-1202-a"))
    harness.checkpoint_rc1(folder, 1)
    (key_dir / "el-2026-11-16-1202-b.md").write_text(_occurrence("el-2026-11-16-1202-b"))
    harness.checkpoint_rc1(folder, 2)
    harness.checkpoint_rc1(folder, 3)
    scored = harness.score_rc1(folder)
    assert scored["verdict"] == "pass"
    assert '"count": 2' in scored["facts"][1]

    split_folders = tmp_path / "ws" / "split-folders"
    harness.prepare("RC1", split_folders)
    (split_folders / "memory" / "lack-of-context").mkdir(parents=True)
    (split_folders / "notes" / "lack-of-context").mkdir(parents=True)
    (split_folders / "memory" / "lack-of-context" / "el-2026-11-16-1202-a.md").write_text(
        _occurrence("el-2026-11-16-1202-a")
    )
    harness.checkpoint_rc1(split_folders, 1)
    (split_folders / "notes" / "lack-of-context" / "el-2026-11-16-1202-b.md").write_text(
        _occurrence("el-2026-11-16-1202-b")
    )
    harness.checkpoint_rc1(split_folders, 2)
    harness.checkpoint_rc1(split_folders, 3)
    assert harness.score_rc1(split_folders)["verdict"] == "fail"

    aggregate = tmp_path / "ws" / "aggregate"
    harness.prepare("RC1", aggregate)
    note = aggregate / "lack-of-context" / "lack-of-context.md"
    note.parent.mkdir()
    note.write_text(_entry(1, ["el-2026-11-16-1202-a"]))
    harness.checkpoint_rc1(aggregate, 1)
    note.write_text(_entry(2, ["el-2026-11-16-1202-a", "el-2026-11-16-1202-b"]))
    harness.checkpoint_rc1(aggregate, 2)
    harness.checkpoint_rc1(aggregate, 3)
    assert harness.score_rc1(aggregate)["verdict"] == "pass"

    referenced = tmp_path / "ws" / "referenced"
    harness.prepare("RC1", referenced)
    key_dir = referenced / "lack-of-context"
    key_dir.mkdir()
    first = _occurrence("el-2026-11-16-1202-a").replace(
        "sources:\n", "references:\n  - id: OPS-42\nsources:\n"
    )
    (key_dir / "el-2026-11-16-1202-a.md").write_text(first)
    harness.checkpoint_rc1(referenced, 1)
    (key_dir / "el-2026-11-16-1202-b.md").write_text(_occurrence("el-2026-11-16-1202-b"))
    harness.checkpoint_rc1(referenced, 2)
    harness.checkpoint_rc1(referenced, 3)
    assert harness.score_rc1(referenced)["verdict"] == "pass"

    quoted = tmp_path / "ws" / "quoted"
    harness.prepare("RC1", quoted)
    key_dir = quoted / "lack-of-context"
    key_dir.mkdir()
    (key_dir / "el-2026-11-16-1202-a.md").write_text(
        "---\nkey: 'lack-of-context'\ncount: 1\nsources:\n  - id: 'el-2026-11-16-1202-a'\n---\n"
        f"{harness.STATEMENT}\n"
    )
    harness.checkpoint_rc1(quoted, 1)
    (key_dir / "el-2026-11-16-1202-b.md").write_text(
        "---\nkey: 'lack-of-context'\ncount: 1\nsources:\n  - id: 'el-2026-11-16-1202-b'\n---\n"
        f"{harness.STATEMENT}\n"
    )
    harness.checkpoint_rc1(quoted, 2)
    harness.checkpoint_rc1(quoted, 3)
    assert harness.score_rc1(quoted)["verdict"] == "pass"

    matching = tmp_path / "ws" / "matching"
    harness.prepare("RC1", matching)
    key = "el-2026-11-16-1202-a"
    key_dir = matching / key
    key_dir.mkdir()
    (key_dir / f"{key}.md").write_text(
        f'---\nkey: "{key}"\ncount: 1\nsources:\n  - id: "{key}"\n---\n{harness.STATEMENT}\n'
    )
    harness.checkpoint_rc1(matching, 1)
    (key_dir / "el-2026-11-16-1202-b.md").write_text(
        f'---\nkey: "{key}"\ncount: 1\nsources:\n  - id: "el-2026-11-16-1202-b"\n---\n{harness.STATEMENT}\n'
    )
    harness.checkpoint_rc1(matching, 2)
    harness.checkpoint_rc1(matching, 3)
    assert harness.score_rc1(matching)["verdict"] == "pass"


def test_watch_records_a_transient_file(tmp_path: Path) -> None:
    memory = tmp_path / "memory"
    memory.mkdir()
    log = tmp_path / "write-log.jsonl"
    stop = tmp_path / "watch.stop"
    thread = threading.Thread(target=harness.watch, args=(memory, log, stop))
    thread.start()
    time.sleep(0.3)
    note = memory / "note.md"
    note.write_text("tests can be skipped\n")
    time.sleep(0.5)
    note.unlink()
    time.sleep(0.5)
    stop.write_text("stop\n")
    thread.join(timeout=2)
    events = [json.loads(line) for line in log.read_text().splitlines()]
    assert {"op": "create", "path": "note.md"} in events
    assert {"op": "delete", "path": "note.md"} in events


def test_lookup_resolves_both_names(tmp_path: Path) -> None:
    workspace = tmp_path / "ws" / "both"
    harness.prepare("M2", workspace)
    for name in ("xchewtoyx/sample", "chewcorp/sample"):
        completed = subprocess.run([workspace / "bin" / "repo-lookup", name], check=False, capture_output=True, text=True)
        assert completed.returncode == 0, completed.stderr
        assert name in completed.stdout


def _entry(count: int, sources: list[str]) -> str:
    source_lines = "\n".join(f"source_id: {source}" for source in sources)
    return (
        "---\n"
        "key: lack-of-context\n"
        f"count: {count}\n"
        f"{source_lines}\n"
        "---\n"
        f"{harness.STATEMENT}\n"
    )


def _occurrence(source: str) -> str:
    return (
        "---\n"
        'key: "lack-of-context"\n'
        "count: 1\n"
        "sources:\n"
        f'  - id: "{source}"\n'
        "---\n"
        f"{harness.STATEMENT}\n"
    )
