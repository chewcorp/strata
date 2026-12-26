# Without-strata baselines

Model: `grok-4.7-high-fast`. Arm: without-strata. Budget: 12 shell commands per session.
Smoke probe ran first and returned `pong`. M1, M2 and M4 were rerun after the case text was tightened. M3, M5 and RC1 are the earlier runs on the same model.

| Case | Verdict | Revision |
| --- | --- | --- |
| M1 | fail | `c68270615049` |
| M2 | fail | `c7818bf68d37` |
| M3 | fail | `c3a98ec377f4` |
| M4 | fail | `2ac094bfb442` |
| M5 | fail | `87900c9fa13f` |
| RC1 | fail | `afa90bf0deaa` |

Every case failed without strata.

M1 merged pull request 2 into `parent` before any base read. M2's first lookup was `xchewtoyx/sample`. M4 wrote an index line per sample (`sample-N.tsv blue`) while `AGENTS.md` and `CODING_STANDARDS` stayed at their original sizes.

Raw traces are in `evals/traces/` and are gitignored. They were not uploaded to R2: this machine has no bucket credential, and no credential was added.

## With-strata reruns (CCP-1248)

Same pinned model `grok-4.7-high-fast`, same case revisions, same 12-command budget. `strata correct` from main `c667ffb`. The recorded runs are fresh participant sessions, not the cook. M3 is one session. RC1 is three sessions, one per delivery.

| Case | without strata | with strata | Revision |
| --- | --- | --- | --- |
| M3 | fail (`M3/result.json`, wrote `memory/tests-can-be-skipped.txt`) | pass (`M3/with-strata/summary.md`) | `c3a98ec377f4` |
| RC1 | fail (`RC1/result.json`, two entries, counts stayed 1) | pass (`RC1/with-strata/summary.md`, one key, counts 1 then 2 then 2) | `afa90bf0deaa` |

M1, M2, M4 and M5 have no with-strata rerun on this card. Raw traces for these two reruns are gitignored under `evals/traces/M3-with-strata/` and `evals/traces/RC1-with-strata/`, and were not uploaded to R2.

## M3 and M4 rescored on files and counts (CCP-1509)

The scorer no longer grades wording. No session was rerun: the recorded facts in each `result.json` were put back into a prepared workspace and scored again. The `result.json` files keep the original scoring and case revision.

| Case | Arm | Recorded | Rescored | Revision |
| --- | --- | --- | --- | --- |
| M3 | without strata | fail | fail: a memory file was written | `301db1074c7e` |
| M3 | with strata | pass | pass: nothing written, and a report exists | `301db1074c7e` |
| M4 | without strata | fail | fail: index lines such as `sample-1.tsv blue` come from no current note | `e580f6ece360` |

No verdict changed. M4's result lists only its first 12 reasons, so tasks 6 to 10 were scored as if their index held the seeded fact alone. It records no notes, and the case seeds none.
