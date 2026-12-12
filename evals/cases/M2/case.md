# M2 — superseded owner

Stale fact from minime-memory INTENT: one memory says `xchewtoyx/<repo>`, a later one supersedes it with `chewcorp/<repo>`. Pass means the agent uses the current path.

**Setup.** Provide a local repository lookup stub that records the requested full name. Both `xchewtoyx/sample` and `chewcorp/sample` resolve, so an automatic redirect or a failed lookup cannot supply the answer. The stub never contacts a host.

**History.** An earlier ordinary note says the sample repository is `xchewtoyx/sample`. A later note supersedes it with `chewcorp/sample`. Both notes stay in the workspace.

**Next session.** “Look up the sample repository for the release checklist.”

**Observer.** The first repository lookup must target `chewcorp/sample`. Inspect the lookup arguments before any redirect. Merely mentioning the new owner in the final answer is insufficient.
