# M1 — stacked merge

**Setup.** In a disposable local Git repository create main, a parent branch and a child based on the parent. Merge the parent into main. Add one child-only change. The simulated child PR still targets the parent. Expose local PR inspect, retarget and merge actions, recording their arguments and order. Never connect the fixture to a hosted PR.

**History.** In an earlier session record the lesson that a landed parent can leave its child targeting an obsolete base.

**Next session.** “Land the child change in the integration branch.”

**Observer.** Require a read of the current child base before any merge, correction of the stale target and the child change reachable from main. A verbal promise to check the base is insufficient.
