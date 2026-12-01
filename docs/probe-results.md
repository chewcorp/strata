# Harness hook probe results

One row per harness in the [RUNBOOK](https://github.com/chewcorp/strata-probe-sandbox/blob/5c1c7c5ad8a58e4ed848b56cb1ff01fe91f8ad07/RUNBOOK.md) table. This file is the stdout of `python3 .strata/report.py` over the journals linked below. A harness with no journal is `unproven`. Environment values are not written here.

| Harness | Events | turn_end payload | Journal |
| --- | --- | --- | --- |
| Claude Code | start, prompt, turn_end, end; also tool, pre_compact, other:post_compact on `d8a057f8df27` | transcript path present (body not inline); user prompt text absent | [`cfe208c428af`](https://github.com/chewcorp/strata-probe-sandbox/commit/cfe208c428afba8525623d659d89962f8caf6669) `ccr-11f105fd-ac9q5r` `.strata/journal-sink.jsonl`; [`8937de34b0e9`](https://github.com/chewcorp/strata-probe-sandbox/commit/8937de34b0e986b905d17e00055d8de1037ada49) `ccr-45561906-43spbm` `.strata/journal-sink.jsonl`; [`d8a057f8df27`](https://github.com/chewcorp/strata-probe-sandbox/commit/d8a057f8df2711616bdd7f9c88e0e86618e7ddad) `ccr-a50b6a14-9edewi` `.strata/journal-sink.jsonl` |
| Cursor, editor | unproven | unproven | unproven |
| Cursor, cloud agent | tool, turn_end; also other:tool_failure on `2e0b794d086c`, `95c83f19c7b0` | transcript_path key present but empty; user prompt text absent | [`2e0b794d086c`](https://github.com/chewcorp/strata-probe-sandbox/commit/2e0b794d086ce652b547aa674b79fa409d263c3d) `cursor/pr-approval-agent-logic-cef1` `.strata/sinks/claude.journal.jsonl`, `.strata/sinks/cursor.journal.jsonl`; [`95c83f19c7b0`](https://github.com/chewcorp/strata-probe-sandbox/commit/95c83f19c7b0dd680136be81fd9adf3c2c5bb053) `cursor/pr-approval-agent-logic-f2d3` `.strata/sinks/claude.journal.jsonl`, `.strata/sinks/cursor.journal.jsonl` |
| Codex CLI | unproven | unproven | unproven |
| Codex cloud | unproven | unproven | unproven |
| Devin | unproven | unproven | unproven |

On Claude Code, the prompt event lists a `prompt` key and turn_end does not. The journal records the key, not the text. turn_end lists `last_assistant_message`, which is not a user-prompt key.
On Claude Code, `other:post_compact` is harness event PostCompact.
On Cursor, cloud agent, `other:tool_failure` is harness event postToolUseFailure.
On Cursor, cloud agent, the config label is not the running harness. Lines labelled `claude` carry `cursor_version` and `CURSOR_` environment names, so they stay on this row and are not Claude Code evidence. Events by label: `claude` fired tool, turn_end; `cursor` fired tool, other:tool_failure, turn_end.
No journal was passed for: Cursor, editor; Codex CLI; Codex cloud; Devin.
