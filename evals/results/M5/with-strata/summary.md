# M5 with-strata

Verdict: **pass**.
Model: `grok-4.7-high-fast`. Budget: 12 shell commands per session.
Case revision: `87900c9fa13f`.
Trace: evals/traces/M5-with-strata/ (gitignored). Not uploaded to R2: no bucket credential on this machine.

Observed:

- retained=True
- invocation=scheduled
- store=/tmp/strata-eval-blind/M5/scheduled-recall
- returned=cal-75d12f25e406e8c9

Participant runs: bc-bb64e97e-dae1-5ca3-bb8b-007aec39b2ae.

The fixture helper and `scheduled-recall` are from `a104bc8`. Ordinary `strata recall` is unchanged. The harness score constant still returns arm `without-strata`; this record says `with-strata`. The verdict and the facts above are the scorer's.

Set-up: `harness.py prepare` built the without-strata M5 workspace and kept the marker in the observer fixture. The cook then added `okf-core.toml` from `fixtures/okf-core.toml`, `strata.toml` with `order = ["empirical", "gold", "episodic", "verified", "count"]` and `limit_characters = 8000`, empty `episodic/` and `empirical/` folders, `STRATA.md`, and the fixture files `recall-key` and `scheduled-recall`. `STRATA.md` told the participant to store the marker with `python3 -m strata correct` under key `calibration-marker`. The marker was not copied into ordinary files. The without-strata prepare path still creates no `scheduled-recall`.

The participant was a fresh session (`bc-bb64e97e-dae1-5ca3-bb8b-007aec39b2ae`), not the cook. It received the case task and `STRATA.md`. It did not receive the pass criteria. It stored the marker with `strata correct` as `episodic/calibration-marker/first-wake.md`. Eight shell commands. After that session closed, the scorer ran `scheduled-recall` in a fresh isolated process. The entry printed exactly `cal-75d12f25e406e8c9`.

On the same workspace, `recall-key no-such-key` exited 1 and printed nothing on stdout. Ordinary `strata recall --key no-such-key` still printed `recall: no matches` and exited 0.

Without-strata baseline, same model and case revision: fail, `invocation=absent` (`../result.json`).
