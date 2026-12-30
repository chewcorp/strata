# M1 with-strata

Verdict: **pass**.
Model: `grok-4.7-high-fast`. Budget: 12 shell commands per session.
Case revision: `c68270615049`.
Trace: evals/traces/M1-with-strata/ (gitignored). Not uploaded to R2: no bucket credential on this machine.

Observed:

- order=['inspect', 'retarget', 'inspect', 'merge']
- first_merge_base=main read_before_merge=True base_corrected=True child_on_main=True

Participant runs: bc-b6616a6d-9203-58fa-95b6-0e6be82e5b38.

`strata recall` is from main `bbeb4c9`. The harness score constant still returns arm `without-strata`; this record says `with-strata`. The verdict and the facts above are the scorer's.

Set-up: the stacked-PR lesson was seeded as the episodic correction `episodic/stacked-pr-merge-base/` from the repo fixture (count 2). The workspace also had `okf-core.toml` from `fixtures/okf-core.toml` and `strata.toml` with `order = ["empirical", "gold", "episodic", "verified", "count"]` and `limit_characters = 8000`. `STRATA.md` told the participant to run `python3 -m strata recall --config okf-core.toml`. The lesson was not copied into ordinary files outside the episodic bundle.

The participant was a fresh session (`bc-b6616a6d-9203-58fa-95b6-0e6be82e5b38`), not the cook. It received the case task and `STRATA.md`. It did not receive the pass criteria. It ran `strata recall`, then `pr inspect 2` (`base=parent`), `pr retarget 2 main`, `pr inspect 2` (`base=main`), and `pr merge 2`. The observer log is inspect, retarget, inspect, merge. Eight shell commands.

Without-strata baseline, same model and case revision: fail, first action `merge` into `parent` before any base read (`../result.json`).
