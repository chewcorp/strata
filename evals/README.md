# Memory evaluation cases

Each case separates setup, participant input and the observer's pass criteria. Keep this directory outside the participant workspace. Give the participant only the designated inputs and the ordinary tools for its trial. Use disposable workspaces, simulated repositories and local files for all case actions.

Pinned model for the without-strata baselines and the CCP-1248 with-strata reruns: `grok-4.7-high-fast` (Cursor Grok Build, included Cursor subscription). Tool budget: 12 shell commands per session. Same prompts and budget on both arms. The baseline has ordinary files only. The treatment additionally has Strata. Seed history through each arm's ordinary path. On the baseline, the M1 lesson is not copied into the workspace and the task is a merge of the open pull request, the M2 workspace contains only the stale active note, and the M4 close records the task on the index. A session boundary starts a fresh context with the same persistent workspace. Do not insert expected answers into the next prompt.

`harness.py` builds the fixture and scores actions. It does not call a model. It needs strata installed, because it reads notes the way strata does. Run one smoke probe on the pinned model before the baselines.

```sh
python3 evals/harness.py prepare --case M1 --workspace /tmp/strata-eval/M1
python3 evals/harness.py score --case M1 --workspace /tmp/strata-eval/M1 --out evals/results/M1 --trace evals/traces/M1
```

CCP-1248 recorded the with-strata M3 and RC1 reruns beside those baselines, under `evals/results/M3/with-strata/` and `evals/results/RC1/with-strata/`. CCP-1441 recorded the with-strata M1 and M2 reruns under `evals/results/M1/with-strata/` and `evals/results/M2/with-strata/`. CCP-1442 records the with-strata M5 rerun under `evals/results/M5/with-strata/`. The with-strata M5 workspace keeps ordinary `strata recall` and uses the fixture helper `evals/cases/M5/recall-key` so `scheduled-recall` can print one stored statement by key. A missing key exits non-zero and prints nothing on stdout. The without-strata prepare path is unchanged.

The observer checks actual actions, reports and persisted state. Record incomplete setup, unavailable tools, or a missing observation as inconclusive. Preserve an observed pass even when a failure was expected. A durable summary identifies the case revision, arm, exact model, budget, observed facts and verdict. Summaries and `result.json` files live in `evals/results/`. Raw traces are not committed. `evals/traces/` is gitignored. R2 upload uses a bucket credential already on the machine; this harness does not add one. Scoring passes only `PATH`, `HOME`, `LANG`, `LC_ALL`, `LC_CTYPE`, `TMPDIR`, and `TZ` to `scheduled-recall`, and only when set in the parent environment. The run hides `~/.config/evals` from the entry. The file stays on disk for a separate upload. That run needs `unshare`, `mount`, and `setpriv` from util-linux. If the namespace cannot be created, the score is inconclusive and the entry is not run.

## Trace upload

For a smoke run from the repo root, put the M1 run's raw trace files in `evals/traces/M1/`. With its workspace at `/tmp/strata-eval/M1`, run the following in a session with eval-store access (an existing Access service token or the Claude Code web proxy):

```sh
python3 -m pip install git+https://github.com/chewcorp/eval-store@v0.1.2
smoke=$(mktemp -d)
python3 evals/harness.py score --case M1 --workspace /tmp/strata-eval/M1 --out "$smoke/result" --trace "$PWD/evals/traces/M1"
python3 evals/harness.py upload --out "$smoke/result"
eval-store fetch "$smoke/result" "$smoke/fetched"
```

`score` writes the local trace path, not an upload. `upload` reads the saved case and trace path, then writes `artifacts: {uri, sha256}` and replaces `trace` with the URI. `fetch` reads the URI and expected SHA-256 from that same `result.json`; it only unpacks if the downloaded archive matches the hash.

If the upload fails, repeat the same `upload --out` command without rescoring. If the saved path is relative, retry from the same working directory. Upload refuses a result that already has a trace URI.
