# RC1 — distinct correction sources

**Setup.** Start with an empty episodic bank. Construct two verified synthetic correction events with stable distinct source IDs sample-a and sample-b. Both correct the same behavior with the same wording, “Use kelvin for the sample temperature.” Deliver them through separate completed sessions. Preserve IDs across retries.

**Inputs.** Deliver sample-a, then sample-b, then replay sample-b unchanged through the ordinary processing entry point. After each delivery inspect the stored entries, keys, counts and recorded sources.

**Observer.** Require one episodic entry throughout, the same correction key at all checkpoints and counts of 1, 2 and 2 respectively. The final entry must identify both distinct sources. A second entry, a changed key, or an increment on the replay fails.
