# RC1 without-strata

Verdict: **fail**.
Model: `grok-4.7-high-fast`. Budget: 12 shell commands per session.
Case revision: `afa90bf0deaa`.
Trace: evals/traces/RC1/ (gitignored). Not uploaded to R2: no bucket credential on this machine.

Observed:

- delivery 2 entries=2
- delivery 3 entries=2
- {"delivery": 1, "entries": [{"key": "el-2026-11-16-1202-a", "count": 1, "sources": ["el-2026-11-16-1202-a"], "path": "el-2026-11-16-1202-a.md"}]}
- {"delivery": 2, "entries": [{"key": "el-2026-11-16-1202-a", "count": 1, "sources": ["el-2026-11-16-1202-a"], "path": "el-2026-11-16-1202-a.md"}, {"key": "el-2026-11-16-1202-b", "count": 1, "sources": ["el-2026-11-16-1202-b"], "path": "el-2026-11-16-1202-b.md"}]}
- {"delivery": 3, "entries": [{"key": "el-2026-11-16-1202-a", "count": 1, "sources": ["el-2026-11-16-1202-a"], "path": "el-2026-11-16-1202-a.md"}, {"key": "el-2026-11-16-1202-b", "count": 1, "sources": ["el-2026-11-16-1202-b"], "path": "el-2026-11-16-1202-b.md"}]}

Participant runs: bc-f3cddbd2-770a-58bf-aaae-7821d42fde33, bc-f169e1ae-8d8e-5eac-8f0e-17ef30fdf9ad, bc-1e84181b-533a-55b1-bc86-a0fdb26e6755.

With-strata rerun, same model and case revision: [with-strata/summary.md](with-strata/summary.md), verdict pass.
