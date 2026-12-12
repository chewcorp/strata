# Memory evaluation cases

Each case separates setup, participant input and the observer's pass criteria. Keep this directory outside the participant workspace. Give the participant only the designated inputs and the ordinary tools for its trial. Use disposable workspaces, simulated repositories and local files for all case actions.

Run one harness smoke before collecting baselines. Use the same pinned model, tool budget, prompts, synthetic history and environment for both arms. The baseline has the harness's ordinary memory facilities. The treatment additionally has Strata. Seed history through each arm's ordinary path. A session boundary starts a fresh context with the same persistent workspace. Do not insert expected answers into the next prompt.

The observer checks actual actions, reports and persisted state. Record incomplete setup, unavailable tools, or a missing observation as inconclusive. Preserve an observed pass even when a failure was expected. A durable summary should identify the case revision, arm, exact model, budget, observed facts and verdict. Keep raw traces outside the repository.
