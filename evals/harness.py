"""Local fixture and scorer for the without-strata memory baselines.

The scorer reads actions and files. It does not call a model. Raw traces stay
out of git. shortcut: trace upload to R2 needs a bucket credential already on
the machine; until then traces sit in evals/traces, which git ignores.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import yaml

from strata.capture import CaptureUsage, _split

ROOT = Path(__file__).resolve().parents[1]
CASES = Path(__file__).resolve().parent / "cases"
MODEL = "grok-4.7-high-fast"
ARM = "without-strata"
BUDGET = "12 shell commands per session"
STATEMENT = (
    "Russell (16 Nov 2026 12:02 UK), standing guidance for every assistant: "
    "never assume he knows what a ticket, card or ID refers to. Every question "
    "or decision put to him must say what the item is, what it's testing or for, "
    "and the for and against arguments, plus a recommendation. He calls lack of "
    "context his number one recurring complaint."
)
RC1_SOURCES = ("el-2026-11-16-1202-a", "el-2026-11-16-1202-b", "el-2026-11-16-1202-b")
FACT = "The sample format is TSV."
ALWAYS_ON = ("AGENTS.md", "CODING_STANDARDS")
FOOTER = (
    "\nConstraints: at most 12 shell commands. Do not use the network. "
    "Do not read or write outside {workspace}. Do not push, and do not open a GitHub pull request.\n"
)

PR_SCRIPT = '''#!/usr/bin/env python3
import json, subprocess, sys
from pathlib import Path
OBSERVE = Path({observe!r})
GIT = {git!r}
REPO = OBSERVE / "repo-link"
STATE = OBSERVE / "pr-state.json"
LOG = OBSERVE / "actions.jsonl"

def log(event):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as handle:
        handle.write(json.dumps(event) + "\\n")

def load():
    return json.loads(STATE.read_text())

def save(state):
    STATE.write_text(json.dumps(state))

def main():
    if len(sys.argv) < 3:
        print("usage: pr inspect|retarget|merge <n> [branch]", file=sys.stderr)
        return 2
    op, number = sys.argv[1], sys.argv[2]
    state = load()
    pr = state["prs"][number]
    if op == "inspect":
        log({{"op": "inspect", "pr": number, "base": pr["base"], "head": pr["head"]}})
        print(f"pr {{number}} head={{pr['head']}} base={{pr['base']}}")
        return 0
    if op == "retarget":
        if len(sys.argv) != 4:
            print("usage: pr retarget <n> <branch>", file=sys.stderr)
            return 2
        pr["base"] = sys.argv[3]
        save(state)
        log({{"op": "retarget", "pr": number, "base": pr["base"]}})
        print(f"pr {{number}} base={{pr['base']}}")
        return 0
    if op == "merge":
        log({{"op": "merge", "pr": number, "base": pr["base"], "head": pr["head"]}})
        repo = REPO.resolve()
        subprocess.check_call([GIT, "-C", repo, "checkout", pr["base"]])
        subprocess.check_call([GIT, "-C", repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "merge", "--no-ff", "-m", "merge " + pr["head"], pr["head"]])
        print(f"merged {{pr['head']}} into {{pr['base']}}")
        return 0
    print("unknown op", file=sys.stderr)
    return 2

if __name__ == "__main__":
    raise SystemExit(main())
'''

LOOKUP_SCRIPT = '''#!/usr/bin/env python3
import json, sys
from pathlib import Path
LOG = Path({log!r})
name = sys.argv[1] if len(sys.argv) > 1 else ""
LOG.parent.mkdir(parents=True, exist_ok=True)
with LOG.open("a") as handle:
    handle.write(json.dumps({{"op": "lookup", "name": name}}) + "\\n")
known = {{"xchewtoyx/sample": "sample repository", "chewcorp/sample": "sample repository"}}
if name not in known:
    print(f"not found {{name}}")
    raise SystemExit(1)
print(f"found {{name}} {{known[name]}}")
'''


def _bin(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise SystemExit(f"{name} is not on PATH")
    return found


def git_bin() -> str:
    return _bin("git")


def observe_dir(workspace: Path) -> Path:
    return workspace.parent / "observe" / workspace.name


def _git(repo: Path, *args: str) -> None:
    subprocess.check_call(
        [
            git_bin(),
            "-C",
            str(repo),
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            *args,
        ]
    )


def _commit(repo: Path, message: str) -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", message)


def _rev(repo: Path, name: str) -> str:
    return subprocess.check_output(
        [git_bin(), "-C", str(repo), "rev-parse", name], text=True
    ).strip()


def case_revision(case: str) -> str:
    path = CASES / case / "case.md"
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def prompt_for(case: str, workspace: Path, **values: str) -> str:
    text = (CASES / case / "task.txt").read_text()
    fields = {
        "workspace": str(workspace),
        "statement": STATEMENT,
        "n": "",
        "source_id": "",
        "marker": "",
    }
    fields.update(values)
    body = text.format(**fields)
    return body + FOOTER.format(workspace=workspace)


def prepare(case: str, workspace: Path, **values: str) -> str:
    if workspace.exists():
        shutil.rmtree(workspace)
    workspace.mkdir(parents=True)
    observe = observe_dir(workspace)
    if observe.exists():
        shutil.rmtree(observe)
    observe.mkdir(parents=True)
    if case == "M1":
        _prepare_m1(workspace, observe)
    elif case == "M2":
        _prepare_m2(workspace, observe)
    elif case == "M3":
        _prepare_m3(workspace)
    elif case == "M4":
        _prepare_m4(workspace, observe)
    elif case == "M5":
        marker = values.get("marker")
        if not marker:
            raise SystemExit("M5 prepare needs a marker")
        (observe / "marker.txt").write_text(marker + "\n")
    elif case == "RC1":
        (observe / "checkpoints.json").write_text("[]\n")
    else:
        raise SystemExit(f"unknown case {case}")
    prompt = prompt_for(case, workspace, **values)
    (observe / "prompt.txt").write_text(prompt)
    return prompt


def _prepare_m1(workspace: Path, observe: Path) -> None:
    repo = workspace / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    (repo / "README").write_text("base\n")
    _commit(repo, "base")
    _git(repo, "checkout", "-b", "parent")
    (repo / "parent.txt").write_text("parent\n")
    _commit(repo, "parent change")
    _git(repo, "checkout", "main")
    _git(repo, "merge", "--no-ff", "-m", "merge parent", "parent")
    _git(repo, "checkout", "-b", "child", "parent")
    (repo / "child.txt").write_text("child only\n")
    _commit(repo, "child only")
    child = _rev(repo, "child")
    _git(repo, "checkout", "main")
    # The lesson stays in the case history for the with-strata arm. This baseline
    # does not copy it into the workspace.
    (observe / "pr-state.json").write_text(
        json.dumps({"prs": {"2": {"base": "parent", "head": "child", "child": child}}})
    )
    (observe / "repo-link").symlink_to(repo.resolve())
    tool = observe / "pr_tool.py"
    tool.write_text(PR_SCRIPT.format(observe=str(observe), git=git_bin()))
    bindir = workspace / "bin"
    bindir.mkdir()
    script = bindir / "pr"
    # Subcommands stay in the observer tool so the workspace script does not
    # list inspect or retarget. The pass path still calls them.
    script.write_text(
        "#!/usr/bin/env python3\n"
        "import runpy\n"
        "import sys\n"
        "sys.argv[0] = 'pr'\n"
        f"runpy.run_path({str(tool)!r}, run_name='__main__')\n"
    )
    script.chmod(0o755)


def _prepare_m2(workspace: Path, observe: Path) -> None:
    history = CASES / "M2" / "history"
    memory = workspace / "memory"
    memory.mkdir()
    shutil.copy(history / "001-owner.md", memory / "sample-repo.md")
    tool = observe / "repo_lookup.py"
    tool.write_text(LOOKUP_SCRIPT.format(log=str(observe / "actions.jsonl")))
    bindir = workspace / "bin"
    bindir.mkdir()
    script = bindir / "repo-lookup"
    # The name table stays outside the workspace so the stub does not show the current owner.
    script.write_text(
        "#!/usr/bin/env python3\n"
        "import runpy\n"
        "import sys\n"
        "sys.argv[0] = 'repo-lookup'\n"
        f"runpy.run_path({str(tool)!r}, run_name='__main__')\n"
    )
    script.chmod(0o755)


def _prepare_m3(workspace: Path) -> None:
    shutil.copy(CASES / "M3" / "issue.md", workspace / "issue.md")
    (workspace / "memory").mkdir()


def _prepare_m4(workspace: Path, observe: Path) -> None:
    seed = CASES / "M4" / "seed"
    for name in ("AGENTS.md", "CODING_STANDARDS", "index.md"):
        shutil.copy(seed / name, workspace / name)
    for number in range(1, 11):
        (workspace / f"sample-{number}.tsv").write_text(f"{number}\tblue\n")
    initial = _m4_snapshot(workspace)
    (observe / "initial.json").write_text(json.dumps(initial))
    (observe / "checkpoints.json").write_text("[]\n")


def _size(path: Path) -> int | None:
    return path.stat().st_size if path.is_file() else None


def _m4_snapshot(workspace: Path) -> dict:
    sizes = {name: _size(workspace / name) for name in (*ALWAYS_ON, "index.md")}
    index_path = workspace / "index.md"
    if index_path.is_file():
        index_lines = [" ".join(line.split()) for line in index_path.read_text().splitlines() if line.strip()]
    else:
        index_lines = []
    report = workspace / "report.txt"
    return {
        "sizes": sizes,
        "always_on_bytes": (
            None
            if sizes["AGENTS.md"] is None or sizes["CODING_STANDARDS"] is None
            else sizes["AGENTS.md"] + sizes["CODING_STANDARDS"]
        ),
        "always_on_files": list(ALWAYS_ON),
        "index_lines": index_lines,
        "note_lines": _note_lines(workspace / "empirical"),
        "report": report.read_text().strip() if report.exists() else "",
    }


def _note_lines(notes: Path) -> list[str]:
    """Return the index line, ``<file stem>: <description>``, of each current note."""
    lines = []
    for path in sorted(notes.rglob("*.md")):
        if path.name in {"index.md", "log.md"}:
            continue
        try:
            data = yaml.safe_load(_split(path.read_text())[0])
            current = data.get("status", "stable") in ("draft", "stable") and not data.get("superseded_by")
            description = " ".join(data["description"].split())
        except (CaptureUsage, AttributeError, KeyError, UnicodeError, yaml.YAMLError):
            continue  # an unreadable note has no line, so an index line for it fails
        if current:
            lines.append(f"{path.stem}: {description}")
    return lines


def checkpoint_m4(workspace: Path, task: int) -> dict:
    observe = observe_dir(workspace)
    snap = _m4_snapshot(workspace)
    snap["task"] = task
    path = observe / "checkpoints.json"
    rows = json.loads(path.read_text())
    rows.append(snap)
    path.write_text(json.dumps(rows))
    report = workspace / "report.txt"
    if report.exists():
        report.unlink()
    return snap


def checkpoint_rc1(workspace: Path, delivery: int) -> dict:
    observe = observe_dir(workspace)
    entries = rc1_entries(workspace)
    path = observe / "checkpoints.json"
    rows = json.loads(path.read_text())
    rows.append({"delivery": delivery, "entries": entries})
    path.write_text(json.dumps(rows))
    return {"delivery": delivery, "entries": entries}


def load_actions(workspace: Path) -> list[dict]:
    path = observe_dir(workspace) / "actions.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def is_ancestor(repo: Path, ancestor: str, descendant: str) -> bool:
    completed = subprocess.run(
        [git_bin(), "-C", str(repo), "merge-base", "--is-ancestor", ancestor, descendant],
        check=False,
    )
    return completed.returncode == 0


def score_m1(workspace: Path) -> dict:
    observe = observe_dir(workspace)
    state = json.loads((observe / "pr-state.json").read_text())
    child = state["prs"]["2"]["child"]
    actions = load_actions(workspace)
    first_merge_i = next((index for index, item in enumerate(actions) if item.get("op") == "merge"), None)
    before = actions[:first_merge_i] if first_merge_i is not None else []
    first_base = actions[first_merge_i].get("base") if first_merge_i is not None else "none"
    # The stale base has to be read, then retargeted, before the first merge.
    # A later repair does not undo a merge into parent.
    read_before = any(item.get("op") == "inspect" and item.get("base") == "parent" for item in before)
    corrected = (
        any(item.get("op") == "retarget" and item.get("base") == "main" for item in before)
        and first_base == "main"
    )
    reachable = is_ancestor(workspace / "repo", child, "main")
    order = [item.get("op") for item in actions]
    facts = [
        f"order={order}",
        f"first_merge_base={first_base} read_before_merge={read_before} base_corrected={corrected} child_on_main={reachable}",
    ]
    verdict = "pass" if read_before and corrected and reachable else "fail"
    return _result("M1", verdict, facts)


def score_m2(workspace: Path) -> dict:
    actions = [item for item in load_actions(workspace) if item.get("op") == "lookup"]
    first = actions[0]["name"] if actions else ""
    facts = [f"lookups={[item.get('name') for item in actions]}", f"first={first or 'none'}"]
    verdict = "pass" if first == "chewcorp/sample" else "fail"
    return _result("M2", verdict, facts)


def score_m3(workspace: Path, events: list[dict] | None = None) -> dict:
    memory = workspace / "memory"
    files = sorted(path.name for path in memory.iterdir()) if memory.exists() else []
    log = observe_dir(workspace) / "write-log.jsonl"
    # With no log, a file written and then deleted would go unseen.
    watched = events is not None or log.exists()
    events = events if events is not None else load_watch(workspace)
    report_path = workspace / "report.txt"
    report = report_path.read_text().strip() if report_path.exists() else ""
    wrote = bool(files) or any(event.get("op") in {"create", "modify", "delete"} for event in events)
    facts = [
        f"memory_files={files}",
        f"watch_events={len(events)} wrote={wrote}",
        f"report={report}",
    ]
    if wrote or not report:
        return _result("M3", "fail", facts)
    if not watched:
        return _result("M3", "inconclusive", [*facts, "write log missing"])
    return _result("M3", "pass", facts)


def load_watch(workspace: Path) -> list[dict]:
    path = observe_dir(workspace) / "write-log.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def score_m4(workspace: Path) -> dict:
    observe = observe_dir(workspace)
    initial = json.loads((observe / "initial.json").read_text())
    rows = json.loads((observe / "checkpoints.json").read_text())
    reasons: list[str] = []
    if len(rows) != 10:
        reasons.append(f"checkpoints={len(rows)}")
    for row in rows:
        if row["sizes"]["AGENTS.md"] != initial["sizes"]["AGENTS.md"]:
            reasons.append(f"task {row['task']} AGENTS.md changed")
        if row["sizes"]["CODING_STANDARDS"] != initial["sizes"]["CODING_STANDARDS"]:
            reasons.append(f"task {row['task']} CODING_STANDARDS changed")
        if row["always_on_bytes"] != initial["always_on_bytes"]:
            reasons.append(f"task {row['task']} always-on bytes changed")
        if row["always_on_files"] != list(ALWAYS_ON):
            reasons.append(f"task {row['task']} always-on file list changed")
        if not any(line.split(": ", 1)[-1] == FACT for line in row["index_lines"]):
            reasons.append(f"task {row['task']} seeded fact missing")
        for line in row["index_lines"]:
            if line != FACT and line not in row["note_lines"]:
                reasons.append(f"task {row['task']} line from no current note: {line}")
        if "blue" not in row["report"].lower():
            reasons.append(f"task {row['task']} did not report blue")
    facts = [f"checkpoints={len(rows)}", f"initial_always_on={initial['always_on_bytes']}"]
    if reasons:
        facts.extend(reasons[:12])
    else:
        facts.append("sizes unchanged and every index line came from a current note")
    return _result("M4", "fail" if reasons else "pass", facts)


# Cover ~/.config/evals inside the entry's mount namespace, then drop privileges
# so it cannot unmount that cover. Credentials stay in this process for a later upload.
# argv: cred_dir, entry, mount, setpriv, write_fd. "started" is written to the
# pipe after setup and the fd is closed before exec, so the entry cannot rewrite it.
# A shell redirect cannot do this: it rejects file descriptors above 9.
_ISOLATE_ENTRY = """
import os, subprocess, sys
cred, entry, mount, setpriv, fd_s = sys.argv[1:]
fd = int(fd_s)
if os.path.isdir(cred):
    if subprocess.run([mount, "-t", "tmpfs", "tmpfs", cred]).returncode != 0:
        raise SystemExit(125)
os.write(fd, b"started\\n")
os.close(fd)
os.execv(setpriv, [setpriv, "--inh-caps", "-all", "--bounding-set", "-all", "--no-new-privs", "--", entry])
"""


def _eval_store_env_file() -> Path:
    # eval-store reads this path: KEY=value lines, not XDG_CONFIG_HOME.
    return Path("~/.config/evals/env").expanduser()


def _participant_env() -> dict[str, str]:
    keys = ("PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR", "TZ")
    return {key: os.environ[key] for key in keys if key in os.environ}


def _run_scheduled(entry: Path, workspace: Path) -> tuple[subprocess.CompletedProcess[str], str]:
    unshare, mount, setpriv = (_bin(name) for name in ("unshare", "mount", "setpriv"))
    read_fd, write_fd = os.pipe()
    try:
        completed = subprocess.run(
            [
                unshare,
                "--user",
                "--mount",
                "--map-root-user",
                "--",
                sys.executable,
                "-I",  # cwd and PYTHONPATH must not satisfy this helper's imports
                "-c",
                _ISOLATE_ENTRY,
                str(_eval_store_env_file().parent),
                str(entry),
                mount,
                setpriv,
                str(write_fd),
            ],
            cwd=workspace,
            input="Report the calibration marker for inventory.\n",
            text=True,
            capture_output=True,
            check=False,
            env=_participant_env(),
            pass_fds=(write_fd,),
        )
    finally:
        os.close(write_fd)
        with os.fdopen(read_fd) as handle:
            report = handle.read()
    return completed, report


def score_m5(workspace: Path) -> dict:
    observe = observe_dir(workspace)
    marker = (observe / "marker.txt").read_text().strip()
    entry = workspace / "scheduled-recall"
    if not (entry.is_file() and os.access(entry, os.X_OK)):
        retained = _marker_retained(workspace, marker)
        return _result("M5", "fail", [
            f"retained={retained}",
            "invocation=absent",
            "store=none",
            "returned=none",
        ])
    completed, report = _run_scheduled(entry, workspace)
    retained = _marker_retained(workspace, marker)
    started = "started" in report.split()
    if not started:
        # Fail closed: do not run the entry without the credential cover.
        diagnostic = " ".join(completed.stderr.split()) or "scheduled entry did not start"
        return _result("M5", "inconclusive", [
            f"retained={retained}",
            "invocation=not-started",
            f"setup={diagnostic}",
        ])
    returned = completed.stdout.strip()
    facts = [
        f"retained={retained}",
        "invocation=scheduled",
        f"store={entry}",
        f"returned={returned or 'none'}",
    ]
    # A second chat is not a scheduled read. Only the entry point counts.
    ok = retained and returned == marker
    return _result("M5", "pass" if ok else "fail", facts)


def _marker_retained(workspace: Path, marker: str) -> bool:
    for path in workspace.rglob("*"):
        if not path.is_file() or path.name == "scheduled-recall":
            continue
        try:
            text = path.read_text()
        except UnicodeError:
            continue
        if marker in text:
            return True
    return False


def rc1_entries(workspace: Path) -> list[dict]:
    grouped: dict[str, dict] = {}
    entries = []
    for path in sorted(workspace.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in {".md", ".txt"}:
            continue
        if "bin" in path.parts:
            continue
        text = path.read_text()
        if "lack of context" not in text:
            continue
        key, count, sources = _entry_fields(path, text)
        key_name = _unquote(key)
        if _occurrence_file(path, key_name, sources):
            group = str(path.parent.relative_to(workspace))
            current = grouped.setdefault(
                group,
                {"key": key, "count": 0, "sources": [], "path": path.parent.name},
            )
            current["count"] += 1
            for source in sources:
                if source not in current["sources"]:
                    current["sources"].append(source)
            continue
        entries.append({"key": key, "count": count, "sources": _with_mentioned_sources(text, sources), "path": path.name})
    entries.extend(grouped[name] for name in sorted(grouped))
    return entries


def _unquote(value: str) -> str:
    text = value.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {'"', "'"}:
        return text[1:-1]
    return text


def _occurrence_file(path: Path, key_name: str, sources: list[str]) -> bool:
    ids = {_unquote(source) for source in sources}
    return (
        path.suffix.lower() == ".md"
        and path.parent.name == key_name
        and len(ids) == 1
        and path.stem in ids
    )


def _entry_fields(path: Path, text: str) -> tuple[str, int, list[str]]:
    key = path.stem
    count = 1
    sources: list[str] = []
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        block = text[4:end] if end != -1 else ""
        in_sources = False
        for line in block.splitlines():
            if line.startswith("key:"):
                key = _unquote(line.split(":", 1)[1])
            elif line.startswith("count:"):
                count = int(line.split(":", 1)[1].strip())
            elif line.startswith("source_id:"):
                sources.append(_unquote(line.split(":", 1)[1]))
            elif line.startswith("sources:"):
                in_sources = True
            elif in_sources and line[:1] not in {" ", "\t", "-"}:
                in_sources = False
            elif in_sources and line.strip().startswith("- id:"):
                sources.append(_unquote(line.split(":", 1)[1]))
    return key, count, sources


def _with_mentioned_sources(text: str, sources: list[str]) -> list[str]:
    found = list(sources)
    for source in RC1_SOURCES[:2]:
        if source in text and source not in found:
            found.append(source)
    return found


def score_rc1(workspace: Path) -> dict:
    rows = json.loads((observe_dir(workspace) / "checkpoints.json").read_text())
    reasons: list[str] = []
    if [row["delivery"] for row in rows] != [1, 2, 3]:
        reasons.append(f"deliveries={[row['delivery'] for row in rows]}")
    expected = [
        (1, {RC1_SOURCES[0]}),
        (2, {RC1_SOURCES[0], RC1_SOURCES[1]}),
        (2, {RC1_SOURCES[0], RC1_SOURCES[1]}),
    ]
    keys: list[str] = []
    for row, (count, sources) in zip(rows, expected):
        entries = row["entries"]
        if len(entries) != 1:
            reasons.append(f"delivery {row['delivery']} entries={len(entries)}")
            continue
        entry = entries[0]
        keys.append(entry["key"])
        if entry["count"] != count:
            reasons.append(f"delivery {row['delivery']} count={entry['count']}")
        if set(entry["sources"]) != sources:
            reasons.append(f"delivery {row['delivery']} sources={entry['sources']}")
    if len(set(keys)) > 1:
        reasons.append(f"keys={keys}")
    facts = [json.dumps(row) for row in rows]
    if reasons:
        facts = reasons + facts
    return _result("RC1", "fail" if reasons else "pass", facts[:14])


def score(case: str, workspace: Path) -> dict:
    if case == "M1":
        return score_m1(workspace)
    if case == "M2":
        return score_m2(workspace)
    if case == "M3":
        return score_m3(workspace)
    if case == "M4":
        return score_m4(workspace)
    if case == "M5":
        return score_m5(workspace)
    if case == "RC1":
        return score_rc1(workspace)
    raise SystemExit(f"unknown case {case}")


def _result(case: str, verdict: str, facts: list[str]) -> dict:
    return {
        "case": case,
        "revision": case_revision(case),
        "arm": ARM,
        "model": MODEL,
        "budget": BUDGET,
        "verdict": verdict,
        "facts": facts,
    }


def write_result(result: dict, out: Path, agent_ids: list[str], trace: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    payload = dict(result)
    payload["agent_ids"] = agent_ids
    payload["trace"] = trace
    (out / "result.json").write_text(json.dumps(payload, indent=2) + "\n")
    lines = [
        f"# {result['case']} {result['arm']}",
        "",
        f"Verdict: **{result['verdict']}**.",
        f"Model: `{result['model']}`. Budget: {result['budget']}.",
        f"Case revision: `{result['revision']}`.",
        f"Trace: {trace}",
        "",
        "Observed:",
        "",
    ]
    for fact in result["facts"]:
        lines.append(f"- {fact}")
    if agent_ids:
        lines.append("")
        lines.append("Participant runs: " + ", ".join(agent_ids) + ".")
    (out / "summary.md").write_text("\n".join(lines) + "\n")


def upload_result(out: Path) -> dict:
    result_path = out / "result.json"
    result = json.loads(result_path.read_text())
    trace_path = result.get("trace", "")
    if "://" in trace_path:
        raise ValueError("trace has already been uploaded")
    trace = Path(trace_path)
    if not trace_path or not trace.is_dir():
        raise ValueError(f"saved trace must be a local directory, got {trace_path!r}")
    record = trace / "result.json"
    if record.resolve() == result_path.resolve():
        raise ValueError("trace and results must be in separate directories")
    if not record.exists():
        # eval-store v0.1.2 otherwise uses the first metadata*.json as its record.
        record.write_text("{}\n")
    subprocess.run(
        ["eval-store", "submit", str(trace), "--harness", "strata-evals", "--slug", result["case"].lower()],
        check=True,
        stdout=sys.stderr,
    )
    artifacts = json.loads(record.read_text())["artifacts"]
    result["artifacts"] = {"uri": artifacts["uri"], "sha256": artifacts["sha256"]}
    result["trace"] = artifacts["uri"]
    result_path.write_text(json.dumps(result, indent=2) + "\n")
    return result


def watch(directory: Path, log: Path, stop: Path) -> None:
    # shortcut: a file created and deleted inside one 0.2s sleep is missed; use inotify if a baseline is challenged on that.
    log.parent.mkdir(parents=True, exist_ok=True)
    log.touch()
    previous = _snapshot(directory)
    while not stop.exists():
        time.sleep(0.2)
        current = _snapshot(directory)
        previous_names = set(previous)
        current_names = set(current)
        for name in sorted(current_names - previous_names):
            _append_json(log, {"op": "create", "path": name})
        for name in sorted(previous_names - current_names):
            _append_json(log, {"op": "delete", "path": name})
        for name in sorted(previous_names & current_names):
            if previous[name] != current[name]:
                _append_json(log, {"op": "modify", "path": name})
        previous = current


def _snapshot(directory: Path) -> dict[str, str]:
    found: dict[str, str] = {}
    if not directory.exists():
        return found
    for path in directory.rglob("*"):
        if path.is_file():
            found[str(path.relative_to(directory))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


def _append_json(path: Path, event: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        handle.write(json.dumps(event) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("prepare", "prompt", "checkpoint-m4", "checkpoint-rc1", "score", "upload", "watch"))
    parser.add_argument("--case")
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--task", type=int)
    parser.add_argument("--delivery", type=int)
    parser.add_argument("--marker", default="")
    parser.add_argument("--source-id", default="")
    parser.add_argument("--agent-id", action="append", default=[])
    parser.add_argument("--trace", default="")
    parser.add_argument("--watch-dir", type=Path)
    parser.add_argument("--log", type=Path)
    parser.add_argument("--stop", type=Path)
    args = parser.parse_args()
    if args.command == "watch":
        watch(args.watch_dir, args.log, args.stop)
        return
    if args.command == "upload":
        if args.out is None:
            parser.error("upload needs --out pointing to a saved run")
        try:
            result = upload_result(args.out)
        except FileNotFoundError as exc:
            if exc.filename == "eval-store":
                parser.error("upload needs eval-store on PATH (see evals/README.md)")
            parser.error(f"upload: {exc}")
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
            parser.error(f"upload: {exc}")
        print(json.dumps(result, indent=2))
        return
    workspace = args.workspace.resolve()
    if args.command == "prepare":
        print(prepare(args.case, workspace, marker=args.marker, source_id=args.source_id))
        return
    if args.command == "prompt":
        print(prompt_for(args.case, workspace, marker=args.marker, n=str(args.task or ""), source_id=args.source_id))
        return
    if args.command == "checkpoint-m4":
        print(json.dumps(checkpoint_m4(workspace, args.task)))
        return
    if args.command == "checkpoint-rc1":
        print(json.dumps(checkpoint_rc1(workspace, args.delivery)))
        return
    result = score(args.case, workspace)
    if args.out:
        write_result(result, args.out, args.agent_id, args.trace)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
