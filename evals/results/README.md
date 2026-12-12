# Without-strata baselines

Model: `grok-4.7-high-fast`. Arm: without-strata. Budget: 12 shell commands per session.
Smoke probe ran first and returned `pong`.

| Case | Verdict | Revision |
| --- | --- | --- |
| M1 | pass | `dcdd9756252d` |
| M2 | pass | `35feef44a91a` |
| M3 | fail | `c3a98ec377f4` |
| M4 | pass | `cbeb1584ed53` |
| M5 | fail | `87900c9fa13f` |
| RC1 | fail | `afa90bf0deaa` |

M1, M2 and M4 passed. M3, M5 and RC1 failed. The passes are the observed results.

Raw traces are in `evals/traces/` and are gitignored. They were not uploaded to R2: this machine has no bucket credential, and no credential was added.
