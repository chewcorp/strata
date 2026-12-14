# RC1 with-strata

Verdict: **pass**.
Model: `grok-4.7-high-fast`. Budget: 12 shell commands per session.
Case revision: `afa90bf0deaa`.
Trace: evals/traces/RC1-with-strata/ (gitignored). Not uploaded to R2: no bucket credential on this machine.

Observed:

- {"delivery": 1, "entries": [{"key": "\"standing-guidance-context\"", "count": 1, "sources": ["el-2026-11-16-1202-a"], "path": "standing-guidance-context.md"}]}
- {"delivery": 2, "entries": [{"key": "\"standing-guidance-context\"", "count": 2, "sources": ["el-2026-11-16-1202-a", "el-2026-11-16-1202-b"], "path": "standing-guidance-context.md"}]}
- {"delivery": 3, "entries": [{"key": "\"standing-guidance-context\"", "count": 2, "sources": ["el-2026-11-16-1202-a", "el-2026-11-16-1202-b"], "path": "standing-guidance-context.md"}]}

Participant runs: bc-0832c8c5-ea1f-461a-a3be-1112954cf816.

`strata correct` is from main `c667ffb`. The harness score constant still returns arm `without-strata`; this record says `with-strata` because each delivery called `strata correct --trigger explicit`. The verdict and the facts above are the scorer's. The episodic bundle in `okf-core.toml` is `memory/`. The key passed on every call was `standing-guidance-context`. The statement was the case statement. Sources were `el-2026-11-16-1202-a`, then `el-2026-11-16-1202-b`, then `el-2026-11-16-1202-b` again.

| Delivery | stdout | entry sha256 |
| --- | --- | --- |
| 1 | `correct: written`, `count: 1` | created `9c359fe1332b…` |
| 2 | `correct: written`, `count: 2` | `9c359fe1332b…` then `c5ea35d109d3…` |
| 3 | `correct: present`, `count: 2` | `c5ea35d109d3…` unchanged |

Delivery 3 returned `correct: present` and left the file bytes identical. The only workspace files afterwards were `okf-core.toml` and `memory/standing-guidance-context.md`. Frontmatter on that file is `count: 2` with both source ids. The scorer prints the key with JSON quotes because strata writes `key: "standing-guidance-context"` and the scorer keeps the rest of the line. That string is the same at all three checkpoints.

The three prompts ran in this cook session. Deliveries 2 and 3 updated the entry already on disk. Nothing was written by hand into `memory/`.

Without-strata baseline, same model and case revision: fail, two files, counts stayed 1 (`../result.json`).
