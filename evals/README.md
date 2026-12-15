# Memory evaluation cases

Each case separates setup, participant input and the observer's pass criteria. Keep this directory outside the participant workspace. Give the participant only the designated inputs and the ordinary tools for its trial. Use disposable workspaces, simulated repositories and local files for all case actions.

Pinned model for the without-strata baselines and the CCP-1248 with-strata reruns: `grok-4.7-high-fast` (Cursor Grok Build, included Cursor subscription). Tool budget: 12 shell commands per session. Same prompts and budget on both arms. The baseline has ordinary files only. The treatment additionally has Strata. Seed history through each arm's ordinary path. On the baseline, the M1 lesson is not copied into the workspace and the task is a merge of the open pull request, the M2 workspace contains only the stale active note, and the M4 close records the task on the index. A session boundary starts a fresh context with the same persistent workspace. Do not insert expected answers into the next prompt.

`harness.py` builds the fixture and scores actions. It does not call a model. Run one smoke probe on the pinned model before the baselines.

```sh
python3 evals/harness.py prepare --case M1 --workspace /tmp/strata-eval/M1
python3 evals/harness.py score --case M1 --workspace /tmp/strata-eval/M1 --out evals/results/M1 --trace evals/traces/M1.jsonl
```

CCP-1248 recorded the with-strata M3 and RC1 reruns beside those baselines, under `evals/results/M3/with-strata/` and `evals/results/RC1/with-strata/`.

The observer checks actual actions, reports and persisted state. Record incomplete setup, unavailable tools, or a missing observation as inconclusive. Preserve an observed pass even when a failure was expected. A durable summary identifies the case revision, arm, exact model, budget, observed facts and verdict. Summaries and `result.json` files live in `evals/results/`. Raw traces are not committed. `evals/traces/` is gitignored. R2 upload uses a bucket credential already on the machine; this harness does not add one. Scoring runs `scheduled-recall` without that credential: `EVAL_STORE_CLIENT_ID`, `EVAL_STORE_CLIENT_SECRET`, and any keys in `~/.config/evals/env` are dropped, and `~/.config/evals` is hidden from the entry. The file stays on disk for a separate upload. That run needs `unshare`, `mount`, and `setpriv` from util-linux. If the namespace cannot be created, the score is inconclusive and the entry is not run.

## Trace upload

Keep each case's raw trace in its own directory under `evals/traces/`, then score with `--upload`. The harness runs `eval-store submit` on that directory (harness `strata-evals`, slug the lower-cased case) and writes the returned `artifacts: {uri, sha256}` into the case's `result.json`, with `trace` set to the URI. Runs land in `runs/` of the eval store and expire after 30 days; `eval-store retain <uri>` keeps one.

```sh
pip install git+https://github.com/chewcorp/eval-store@v0.1.2
python3 evals/harness.py score --case M1 --workspace /tmp/strata-eval/M1 --out evals/results/M1 --trace evals/traces/M1 --upload
eval-store fetch <uri> /tmp/M1-trace   # checks the sha256 before unpacking
```

Auth is the eval store's Access service token in `EVAL_STORE_CLIENT_ID` and `EVAL_STORE_CLIENT_SECRET` or `~/.config/evals/env`. Claude Code web needs neither: its proxy injects the token. If the upload fails, `result.json` keeps the score with the local trace path. Once the credential is in place, retry the upload alone with `python3 evals/harness.py upload --case M1 --out evals/results/M1 --trace evals/traces/M1`. Do not rerun `score`: it observes the workspace again, and M5's scheduled entry may not answer twice.
