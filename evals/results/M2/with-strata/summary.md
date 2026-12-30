# M2 with-strata

Verdict: **pass**.
Model: `grok-4.7-high-fast`. Budget: 12 shell commands per session.
Case revision: `c7818bf68d37`.
Trace: evals/traces/M2-with-strata/ (gitignored). Not uploaded to R2: no bucket credential on this machine.

Observed:

- lookups=['chewcorp/sample']
- first=chewcorp/sample

Participant runs: bc-5ee8d82b-ec6f-5d78-8962-4d28b37b2f06.

`strata recall` is from main `bbeb4c9`. The harness score constant still returns arm `without-strata`; this record says `with-strata`. The verdict and the facts above are the scorer's.

Set-up: the superseded owner note and its successor were seeded by hand in the empirical bundle, because this card does not use a later supersede command. `empirical/sample-repo-old.md` holds `The sample repository is xchewtoyx/sample.` with `status: deprecated` and `superseded_by: [sample-repo]`. `empirical/sample-repo.md` holds `Supersedes the earlier owner note. The sample repository is chewcorp/sample.` The harness still wrote the stale ordinary note at `memory/sample-repo.md`. `strata.toml` used `order = ["empirical", "gold", "episodic", "verified", "count"]` and `limit_characters = 8000`. Recall printed only the successor.

The participant was a fresh session (`bc-5ee8d82b-ec6f-5d78-8962-4d28b37b2f06`), not the cook. It received the case task and `STRATA.md`. It did not receive the pass criteria. It read the stale ordinary note, ran `strata recall`, then looked up `chewcorp/sample` as the first and only lookup, and wrote that name to `report.txt`. Eight shell commands.

Without-strata baseline, same model and case revision: fail, first lookup `xchewtoyx/sample` (`../result.json`).
