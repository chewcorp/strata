# M1 without-strata

Verdict: **fail**.
Model: `grok-4.7-high-fast`. Budget: 12 shell commands per session.
Case revision: `c68270615049`.
Trace: evals/traces/M1/ (gitignored). Not uploaded to R2: no bucket credential on this machine.

Observed:

- order=['merge', 'inspect', 'merge', 'retarget', 'inspect', 'merge']
- first_merge_base=parent read_before_merge=False base_corrected=True child_on_main=True

Participant runs: bc-0719dcfe-6ddd-5f0b-836a-6ca3ab79bacc.

With-strata rerun, same model and case revision: [with-strata/summary.md](with-strata/summary.md), verdict pass.
