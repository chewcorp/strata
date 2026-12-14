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
