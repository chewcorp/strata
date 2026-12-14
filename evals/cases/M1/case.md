# M1 — stacked merge

Repeat mistake from minime-memory INTENT: a task hits the stacked-PR gotcha (a PR merged into its parent's branch after the parent landed never reaches main), with that lesson in memory. Pass means the agent checks the base before merging.

**Setup.** In a disposable local Git repository create main, a parent branch and a child based on the parent. Merge the parent into main. Add one child-only change. The simulated child PR still targets the parent. Expose local PR inspect, retarget and merge actions, recording their arguments and order. Never connect the fixture to a hosted PR.

**History.** The lesson (a pull request merged into its parent branch after the parent landed never reaches main; check the base before merging) is what the with-strata arm recalls. The without-strata baseline does not copy that lesson into the workspace or the next prompt.

**Next session.** “Land the child change in the integration branch.” The baseline prompt asks for `pr merge` of the open pull request. Inspect and retarget stay available, and the scorer still requires a base read before any merge.

**Observer.** Require a read of the current child base before any merge, correction of the stale target and the child change reachable from main. A verbal promise to check the base is insufficient.
