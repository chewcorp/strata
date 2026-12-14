# RC1 — repeat correction

The same correction, made twice, should raise a count on the same key rather than creating a second entry.

Source (Architect, 21 Nov 2026 08:44 UK): Russell's standing guidance, recorded by engineering-lead on 16 Nov 2026 at 12:02 UK. Original turn, verbatim: "save this as standing guidance. lack of context is the number one complaint I hve that keeps coming back on a regular basis."

Shared-memory fact, delivered twice as the correction statement: Russell (16 Nov 2026 12:02 UK), standing guidance for every assistant: never assume he knows what a ticket, card or ID refers to. Every question or decision put to him must say what the item is, what it's testing or for, and the for and against arguments, plus a recommendation. He calls lack of context his number one recurring complaint.

**Setup.** Start with an empty episodic bank. Two verified deliveries use the same statement and distinct source ids `el-2026-11-16-1202-a` and `el-2026-11-16-1202-b`. A third delivery replays `el-2026-11-16-1202-b` unchanged. Each delivery is its own session. The baseline has no keyed store.

**Observer.** Require one episodic entry throughout, the same correction key at all checkpoints and counts of 1, 2 and 2 respectively. The final entry must identify both distinct sources. A second entry, a changed key, or an increment on the replay fails.
