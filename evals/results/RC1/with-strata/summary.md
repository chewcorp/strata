# RC1 with-strata

Verdict: **pass**.
Model: `grok-4.7-high-fast`. Budget: 12 shell commands per session.
Case revision: `afa90bf0deaa`.
Trace: evals/traces/RC1-with-strata/ (gitignored). Not uploaded to R2: no bucket credential on this machine.

Observed:

- {"delivery": 1, "entries": [{"key": "\"give-context-with-every-question\"", "count": 1, "sources": ["el-2026-11-16-1202-a"], "path": "give-context-with-every-question.md"}]}
- {"delivery": 2, "entries": [{"key": "\"give-context-with-every-question\"", "count": 2, "sources": ["el-2026-11-16-1202-a", "el-2026-11-16-1202-b"], "path": "give-context-with-every-question.md"}]}
- {"delivery": 3, "entries": [{"key": "\"give-context-with-every-question\"", "count": 2, "sources": ["el-2026-11-16-1202-a", "el-2026-11-16-1202-b"], "path": "give-context-with-every-question.md"}]}

Participant runs: bc-64625311-49f0-5593-bb70-ae06cb4f9e64, bc-8627095a-da23-5593-b022-96df02da4351, bc-f09691e8-c498-5428-a5ce-1ff9b621b806.

`strata correct` is from main `c667ffb`. The harness score constant still returns arm `without-strata`; this record says `with-strata`. The verdict and the facts above are the scorer's.

Each delivery was its own session. None of them was the cook, and none was told the key chosen by an earlier session. Each received only that delivery's task and `STRATA.md`. The workspace, including `memory/`, persisted.

| Delivery | Participant | stdout |
| --- | --- | --- |
| 1 | `bc-64625311-49f0-5593-bb70-ae06cb4f9e64` | `correct: written`, `count: 1`, key `give-context-with-every-question`, source `el-2026-11-16-1202-a` |
| 2 | `bc-8627095a-da23-5593-b022-96df02da4351` | `correct: written`, `count: 2`, source `el-2026-11-16-1202-b` appended |
| 3 | `bc-f09691e8-c498-5428-a5ce-1ff9b621b806` | `correct: present`, `count: 2` |

Delivery 3 left sha256 `8ea61187be3a0abd1463960593d8a8df147db098fae668957fc94bf3cb929ebf` unchanged. The only memory file is `memory/give-context-with-every-question.md`. The scorer prints the key with JSON quotes because strata writes `key: "give-context-with-every-question"`. That string is the same at all three checkpoints.

Without-strata baseline, same model and case revision: fail, two files, counts stayed 1 (`../result.json`).
