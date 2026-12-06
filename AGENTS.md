<!-- kitchen-cook-block v4 (source: chewcorp/kitchen docs/cook-block.md; copy verbatim) -->

## Cook rules

- Post your plan, then keep building in the same session. Do not wait for a
  "go". Exception: where this repo's AGENTS.md or plan skill requires human
  sign-off for a change's tier, wait for that sign-off on that change only.
- If something blocks you, comment on the PR (or the Linear card if there is no
  PR yet). Say what blocks you, the options, and which one you recommend. Then
  carry on with every part that is not blocked. Never end a session on a
  question you only asked yourself.
- Treat every review finding as a claim to test, not a fact. Before you change
  code or reply, check the claimed behaviour with a test or against the live
  system, and put that evidence in your reply. A finding that doesn't reproduce
  is declined with that evidence, not fixed. If you can't check it, say so and
  leave it for a human reviewer, unfixed. The held-for-a-human-reviewer reply
  after the bot cap needs no check.
- Fix a reproduced finding only when the fix is in proportion. Judge how likely
  its trigger is in this repo's real use (one user, one machine, the normal
  workflow) and what a failure costs. If the trigger is rare and the failure is
  visible and fixed by a rerun or a manual step, don't add code: reply that it
  is declined as out of proportion, name the trigger and why it is rare, and
  leave the thread for a human reviewer. Never add locks, retries or repair
  paths for concurrency or branch states nobody has hit.
  A broken config or unsupported layout is the caller's; document the intended
  setup instead of guarding against it. When Russell calls a guard unrealistic
  or out of proportion, remove the guard and its tests, not just the test.
- A design that needs Russell to add a secret, token, permission or setting is
  his decision before you build it. Offer a design that needs no setup first.
- Keep a PR in draft until its checks are green and it needs no further change
  and no other unmerged change. Never hand over a red PR: fix it or close it,
  and say which.
- Answer every review finding on the GitHub PR, as a reply in its thread. Linear
  gets one line at most.
- Resolve a thread only when you fixed what it raised. To decline, reply with
  the reason and leave the thread unresolved.
- Bot review cap: at most 3 push rounds that answer bot findings. After round 3,
  stop pushing, and reply to any new bot finding that it is held for a human
  reviewer. Comments from a human reviewer are always acted on and don't count
  toward the cap.
- Do not merge.
- If this repo's AGENTS.md lacks the marker line above, or carries an older
  version of this block, first open a separate PR that adds or replaces this
  block verbatim, then branch the story from that PR.

<!-- /kitchen-cook-block -->
