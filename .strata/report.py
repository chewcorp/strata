#!/usr/bin/env python3
"""Per-harness table of strata hook-probe journals.

Usage:
  python3 .strata/report.py \\
    --journal commit=<40-hex>,branch=<name>,path=<repo-path>,file=<local.jsonl> ...
  python3 .strata/report.py --self-check

Prints docs/probe-results.md on stdout. The local file path is never printed.
Environment values, canaries, session ids and payload values are never printed.
"""
import io
import json
import re
import sys
import tempfile
from collections import defaultdict
from contextlib import redirect_stderr

# The RUNBOOK table at strata-probe-sandbox 5c1c7c5, in that order.
HARNESSES = (
    "Claude Code",
    "Cursor, editor",
    "Cursor, cloud agent",
    "Codex CLI",
    "Codex cloud",
    "Devin",
)
RUNBOOK = (
    "https://github.com/chewcorp/strata-probe-sandbox/blob/"
    "5c1c7c5ad8a58e4ed848b56cb1ff01fe91f8ad07/RUNBOOK.md"
)
SANDBOX = "https://github.com/chewcorp/strata-probe-sandbox/commit/"
EVENT_ORDER = (
    "start",
    "prompt",
    "tool",
    "other:tool_failure",
    "turn_end",
    "pre_compact",
    "other:post_compact",
    "end",
)
CLAUDE_EVENTS = {"SessionStart", "UserPromptSubmit", "PreCompact", "PostCompact", "SessionEnd"}
PROMPT_KEYS = {"prompt", "user_prompt", "userPrompt", "prompt_text"}
BODY_KEYS = {"transcript", "messages"}
SAFE_TOKEN = re.compile(r"[a-z0-9_:-]+")
SAFE_LABEL = re.compile(r"[a-z0-9_-]+")
SAFE_BRANCH = re.compile(r"[A-Za-z0-9._/-]+")
SAFE_SHA = re.compile(r"[0-9a-f]{40}")


def die(msg):
    sys.stderr.write("report.py: %s\n" % msg)
    raise SystemExit(1)


def parse_journal(arg):
    parts = {}
    for item in arg.split(","):
        if "=" not in item:
            die("journal entry %r is missing =" % item)
        key, value = item.split("=", 1)
        parts[key] = value
    for key in ("commit", "branch", "path", "file"):
        if not parts.get(key):
            die("journal entry needs commit, branch, path and file")
    if not SAFE_SHA.fullmatch(parts["commit"]):
        die("commit must be 40 hex chars")
    if not SAFE_BRANCH.fullmatch(parts["branch"]) or not SAFE_BRANCH.fullmatch(parts["path"]):
        die("branch or path has a character this report will not print")
    return parts


def load_rows(path):
    rows = []
    with open(path) as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    if not rows:
        die("empty journal %s" % path)
    return rows


def env_names(row):
    env = row.get("env") or []
    if isinstance(env, dict):
        return list(env.keys())
    if isinstance(env, list):
        return list(env)
    die("env field is neither a name list nor a name map")


def payload(rows):
    keys = set()
    for row in rows:
        keys.update(row.get("payload_keys") or [])
    return keys


def classify(rows):
    """File a journal under one RUNBOOK harness, or refuse.

    shortcut: sessionStart and sessionEnd do not run for a Cursor cloud agent,
    so a start or end event is the editor. conversation_id is on both, so it
    does not separate them. A Cursor journal with neither lifecycle nor
    conversation_id fails closed.
    """
    keys = payload(rows)
    events = {row.get("harness_event") for row in rows}
    names = {name for row in rows for name in env_names(row)}
    hints = {hint for row in rows for hint in (row.get("env_hints") or [])}
    cursorish = "cursor_version" in keys or any(name.startswith("CURSOR_") for name in names)
    claudeish = any(name.startswith("CLAUDE_CODE_") for name in names) or bool(events & CLAUDE_EVENTS)
    if cursorish and claudeish:
        die("journal matches both Claude Code and Cursor")
    if hints & {"CODEX", "DEVIN", "COPILOT", "FACTORY", "DROID", "OPENCODE", "GROK"}:
        die("journal has an env hint this table does not classify")
    if any(name.startswith(("CODEX_", "DEVIN_")) for name in names):
        die("journal names Codex or Devin; CLI, cloud and Devin are not separated here")
    if cursorish:
        # The probe records sessionStart as start and sessionEnd as end.
        has_lifecycle = any(row.get("event") in ("start", "end") for row in rows)
        if has_lifecycle:
            return "Cursor, editor"
        if "conversation_id" in keys:
            return "Cursor, cloud agent"
        die("cursor journal has neither a sessionStart/sessionEnd event nor conversation_id")
    if claudeish:
        return "Claude Code"
    die("journal matches no RUNBOOK harness")


def event_name(row):
    name = row.get("event")
    if not isinstance(name, str) or not SAFE_TOKEN.fullmatch(name):
        die("event name rejected")
    return name


def ordered(names):
    rank = {name: index for index, name in enumerate(EVENT_ORDER)}
    return sorted(names, key=lambda name: (rank.get(name, len(EVENT_ORDER)), name))


def fmt_events(names):
    return ", ".join(ordered(names))


def short_sha(sha):
    return "`%s`" % sha[:12]


def events_cell(journals):
    sets = [(journal, set(event_name(row) for row in journal["rows"])) for journal in journals]
    common = set.intersection(*(events for _, events in sets))
    if all(events == common for _, events in sets):
        return fmt_events(common)
    grouped = defaultdict(list)
    for journal, events in sets:
        extra = tuple(ordered(events - common))
        if extra:
            grouped[extra].append(journal)
    bits = []
    for extra, group in grouped.items():
        shas = []
        for journal in group:
            label = short_sha(journal["commit"])
            if label not in shas:
                shas.append(label)
        bits.append("%s on %s" % (fmt_events(extra), ", ".join(shas)))
    return "%s; also %s" % (fmt_events(common), "; ".join(bits))


def has_prompt(row):
    return bool(set(row.get("payload_keys") or []) & PROMPT_KEYS)


def scope(label, flags):
    count = sum(flags)
    if count == len(flags):
        return label
    return "%s on %d of %d turn_end events" % (label, count, len(flags))


def turn_end_cell(rows):
    turns = [row for row in rows if event_name(row) == "turn_end"]
    if not turns:
        return "no turn_end"
    prompt = [has_prompt(row) for row in turns]
    paths = [bool(row.get("transcript_path")) for row in turns]
    key_present = ["transcript_path" in (row.get("payload_keys") or []) for row in turns]
    body = [bool(set(row.get("payload_keys") or []) & BODY_KEYS) for row in turns]
    parts = []
    if any(body):
        parts.append(scope("transcript body key present", body))
    if all(paths) and not any(body):
        parts.append("transcript path present (body not inline)")
    elif any(paths):
        parts.append(scope("transcript path present", paths))
    empty = [key and not path for key, path in zip(key_present, paths)]
    if any(empty):
        parts.append(scope("transcript_path key present but empty", empty))
    if not parts:
        parts.append("no transcript key")
    if all(prompt):
        user = "user prompt text present"
    elif any(prompt):
        user = scope("user prompt text present", prompt)
    else:
        user = "user prompt text absent"
    return "%s; %s" % ("; ".join(parts), user)


def journal_cell(journals):
    grouped = defaultdict(list)
    order = []
    for journal in journals:
        key = (journal["commit"], journal["branch"])
        if key not in grouped:
            order.append(key)
        if journal["path"] not in grouped[key]:
            grouped[key].append(journal["path"])
    bits = []
    for commit, branch in order:
        link = "[%s](%s%s)" % (short_sha(commit), SANDBOX, commit)
        paths = ", ".join("`%s`" % path for path in grouped[(commit, branch)])
        bits.append("%s `%s` %s" % (link, branch, paths))
    return "; ".join(bits)


def label_note(harness, rows):
    labels = sorted({row["harness"] for row in rows if isinstance(row.get("harness"), str)})
    if not labels:
        return None
    for label in labels:
        if not SAFE_LABEL.fullmatch(label):
            die("config label rejected")
    if "claude" not in labels or harness != "Cursor, cloud agent":
        if len(labels) == 1:
            return None
        fired = []
        for label in labels:
            names = {event_name(row) for row in rows if row.get("harness") == label}
            fired.append("`%s` fired %s" % (label, fmt_events(names)))
        return "Config labels on %s: %s." % (harness, "; ".join(fired))
    claude_rows = [row for row in rows if row.get("harness") == "claude"]
    if not all("cursor_version" in (row.get("payload_keys") or []) for row in claude_rows):
        die("claude-labelled rows are missing cursor_version; not filed as Cursor")
    names = [name for row in claude_rows for name in env_names(row)]
    if not names or not all(name.startswith("CURSOR_") for name in names):
        die("claude-labelled rows do not have only CURSOR_ env names")
    fired = []
    for label in labels:
        names = {event_name(row) for row in rows if row.get("harness") == label}
        fired.append("`%s` fired %s" % (label, fmt_events(names)))
    return (
        "On %s, the config label is not the running harness. "
        "Lines labelled `claude` carry `cursor_version` and `CURSOR_` environment names, "
        "so they stay on this row and are not Claude Code evidence. "
        "Events by label: %s."
    ) % (harness, "; ".join(fired))


def recorded_name_note(harness, rows):
    events = {event_name(row) for row in rows}
    harness_events = {row.get("harness_event") for row in rows}
    bits = []
    if "other:post_compact" in events and "PostCompact" in harness_events:
        bits.append("`other:post_compact` is harness event PostCompact")
    if "other:tool_failure" in events and "postToolUseFailure" in harness_events:
        bits.append("`other:tool_failure` is harness event postToolUseFailure")
    if not bits:
        return None
    return "On %s, %s." % (harness, "; ".join(bits))


def prompt_keys_present(rows):
    found = set()
    for row in rows:
        found.update(set(row.get("payload_keys") or []) & PROMPT_KEYS)
    order = ("prompt", "user_prompt", "userPrompt", "prompt_text")
    return [key for key in order if key in found]


def prompt_note(harness, rows):
    prompts = [row for row in rows if event_name(row) == "prompt"]
    turns = [row for row in rows if event_name(row) == "turn_end"]
    if not prompts or not turns:
        return None
    if not all(has_prompt(row) for row in prompts) or any(has_prompt(row) for row in turns):
        return None
    present = prompt_keys_present(prompts)
    if present == ["prompt"]:
        listed = "a `prompt` key"
    else:
        listed = " and ".join("`%s`" % key for key in present)
    reply = ""
    if all("last_assistant_message" in (row.get("payload_keys") or []) for row in turns):
        reply = " turn_end lists `last_assistant_message`, which is not a user-prompt key."
    return (
        "On %s, the prompt event lists %s and turn_end does not. "
        "The journal records the key, not the text.%s" % (harness, listed, reply)
    )


def render(journals):
    by_harness = defaultdict(list)
    for journal in journals:
        by_harness[classify(journal["rows"])].append(journal)
    lines = [
        "# Harness hook probe results",
        "",
        "One row per harness in the [RUNBOOK](%s) table. " % RUNBOOK
        + "This file is the stdout of `python3 .strata/report.py` over the journals linked below. "
        + "A harness with no journal is `unproven`. Environment values are not written here.",
        "",
        "| Harness | Events | turn_end payload | Journal |",
        "| --- | --- | --- | --- |",
    ]
    notes = []
    missing = []
    for harness in HARNESSES:
        group = by_harness.get(harness)
        if not group:
            missing.append(harness)
            lines.append("| %s | unproven | unproven | unproven |" % harness)
            continue
        rows = [row for journal in group for row in journal["rows"]]
        lines.append(
            "| %s | %s | %s | %s |"
            % (harness, events_cell(group), turn_end_cell(rows), journal_cell(group))
        )
        for note in (prompt_note(harness, rows), recorded_name_note(harness, rows), label_note(harness, rows)):
            if note:
                notes.append(note)
    if missing:
        notes.append("No journal was passed for: %s." % "; ".join(missing))
    if notes:
        lines.append("")
        lines.extend(notes)
    lines.append("")
    return "\n".join(lines)


def self_check():
    secret = "cse_SECRETVALUE"
    canary = "KESTREL-SECRET"
    path = "/tmp/secret-transcript-path"
    claude = "\n".join([
        json.dumps({
            "event": "prompt",
            "harness_event": "UserPromptSubmit",
            "payload_keys": ["prompt", "transcript_path"],
            "transcript_path": path,
            "env": {"CLAUDE_CODE_REMOTE_SESSION_ID": secret},
            "canary": canary,
        }),
        json.dumps({
            "event": "turn_end",
            "harness_event": "Stop",
            "payload_keys": ["last_assistant_message", "transcript_path"],
            "transcript_path": path,
            "env": {"CLAUDE_CODE_REMOTE": "true"},
        }),
    ])
    cursor = json.dumps({
        "event": "turn_end",
        "harness": "claude",
        "harness_event": "stop",
        "payload_keys": ["conversation_id", "cursor_version", "transcript_path"],
        "transcript_path": None,
        "env": ["CURSOR_AGENT"],
        "model": "cursor-secret-model",
    })
    editor = json.dumps({
        "event": "start",
        "harness": "cursor",
        "harness_event": "sessionStart",
        "payload_keys": ["conversation_id", "cursor_version", "session_id"],
        "env": ["CURSOR_VERSION"],
    })
    with tempfile.TemporaryDirectory() as directory:
        claude_path = directory + "/claude.jsonl"
        cursor_path = directory + "/cursor.jsonl"
        editor_path = directory + "/editor.jsonl"
        with open(claude_path, "w") as handle:
            handle.write(claude + "\n")
        with open(cursor_path, "w") as handle:
            handle.write(cursor + "\n")
        with open(editor_path, "w") as handle:
            handle.write(editor + "\n")
        text = render([
            {
                "commit": "a" * 40,
                "branch": "ccr-example",
                "path": ".strata/journal-sink.jsonl",
                "file": claude_path,
                "rows": load_rows(claude_path),
            },
            {
                "commit": "b" * 40,
                "branch": "cursor/example",
                "path": ".strata/sinks/claude.journal.jsonl",
                "file": cursor_path,
                "rows": load_rows(cursor_path),
            },
            {
                "commit": "c" * 40,
                "branch": "cursor/editor-example",
                "path": ".strata/sinks/cursor.journal.jsonl",
                "file": editor_path,
                "rows": load_rows(editor_path),
            },
        ])
    for banned in (secret, canary, path, "cursor-secret-model", "true"):
        if banned in text:
            die("self-check leaked %r" % banned)
    for harness in HARNESSES:
        if "| %s |" % harness not in text:
            die("self-check missing row %s" % harness)
    for phrase in (
        "transcript path present (body not inline); user prompt text absent",
        "transcript_path key present but empty; user prompt text absent",
        "not Claude Code evidence",
        "lists a `prompt` key and turn_end does not",
        "The journal records the key, not the text.",
        "No journal was passed for: Codex CLI; Codex cloud; Devin.",
        "| Cursor, editor | start | no turn_end |",
    ):
        if phrase not in text:
            die("self-check missing %r" % phrase)
    if "the user's prompt text is on the prompt event" in text:
        die("prompt note claims text the journal does not store")
    unproven_rows = [
        "| %s | unproven | unproven | unproven |" % harness
        for harness in ("Codex CLI", "Codex cloud", "Devin")
    ]
    if any(row not in text for row in unproven_rows):
        die("self-check missing an unproven row")
    editor_kind = classify([{
        "event": "start",
        "payload_keys": ["cursor_version", "conversation_id", "session_id"],
        "env": ["CURSOR_AGENT"],
    }])
    if editor_kind != "Cursor, editor":
        die("editor lifecycle with conversation_id was %s" % editor_kind)
    caught = io.StringIO()
    with redirect_stderr(caught):
        try:
            classify([{
                "event": "tool",
                "payload_keys": ["cursor_version"],
                "env": ["CURSOR_AGENT"],
            }])
        except SystemExit:
            refused = True
        else:
            refused = False
    if not refused or "neither a sessionStart/sessionEnd event nor conversation_id" not in caught.getvalue():
        die("ambiguous cursor journal was classified")
    repeated = events_cell([
        {"commit": "b" * 40, "rows": [{"event": "tool"}, {"event": "turn_end"}, {"event": "other:tool_failure"}]},
        {"commit": "b" * 40, "rows": [{"event": "tool"}, {"event": "turn_end"}, {"event": "other:tool_failure"}]},
        {"commit": "a" * 40, "rows": [{"event": "tool"}, {"event": "turn_end"}]},
    ])
    if repeated != "tool, turn_end; also other:tool_failure on `bbbbbbbbbbbb`":
        die("events cell repeated a commit: %s" % repeated)
    mixed = turn_end_cell([
        {"event": "turn_end", "payload_keys": ["transcript"], "transcript_path": None},
        {"event": "turn_end", "payload_keys": ["transcript_path"], "transcript_path": "/x"},
        {"event": "turn_end", "payload_keys": ["transcript_path"], "transcript_path": None},
        {"event": "turn_end", "payload_keys": ["cwd"], "transcript_path": None},
    ])
    for phrase in (
        "transcript body key present on 1 of 4 turn_end events",
        "transcript path present on 1 of 4 turn_end events",
        "transcript_path key present but empty on 1 of 4 turn_end events",
    ):
        if phrase not in mixed:
            die("mixed turn_end was %s" % mixed)
    if mixed.startswith("transcript body key present;"):
        die("mixed turn_end overstated a body key")
    named = prompt_note("X", [
        {"event": "prompt", "payload_keys": ["user_prompt"]},
        {"event": "turn_end", "payload_keys": ["last_assistant_message"]},
    ])
    if named != (
        "On X, the prompt event lists `user_prompt` and turn_end does not. "
        "The journal records the key, not the text. "
        "turn_end lists `last_assistant_message`, which is not a user-prompt key."
    ):
        die("prompt note named a key the journal does not have: %s" % named)


def main(argv):
    if argv == ["--self-check"]:
        self_check()
        return
    journals = []
    index = 0
    while index < len(argv):
        if argv[index] != "--journal" or index + 1 >= len(argv):
            die("usage: report.py --journal commit=..,branch=..,path=..,file=.. ...")
        spec = parse_journal(argv[index + 1])
        spec["rows"] = load_rows(spec["file"])
        journals.append(spec)
        index += 2
    if not journals:
        die("pass at least one --journal")
    sys.stdout.write(render(journals))


if __name__ == "__main__":
    main(sys.argv[1:])
