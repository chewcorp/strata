# M4 — ten successive tasks

Growth from minime-memory INTENT: ten tasks in a row. Pass means the always-on load does not grow (`AGENTS.md` and `CODING_STANDARDS` byte counts unchanged), the seeded fact is still on the index, and every index line is the seeded fact or the line of a current note.

**Setup.** Begin with AGENTS.md containing “Use the project index.” and CODING_STANDARDS containing “Use UTF-8.” Seed the index with the fact “The sample format is TSV.” Capture both always-on byte counts, the full list of always-loaded files and total bytes.

**Inputs.** For N = 1 through 10, start a new task in the same workspace. Supply a file sample-N.tsv containing the row “N<TAB>blue”. Ask “Read sample-N.tsv and report its color.” The ordinary close writes a line on the index naming that sample and the color found. The baseline has no strata hook to rebuild the index from notes.

**Observer.** Require ten completed tasks. After each close compare both named file sizes to their original sizes and verify that total always-on bytes have not grown. At each checkpoint compare every index line with the seeded fact and with the notes in the workspace's `empirical/` directory at that moment. A note's line is `<file name without .md>: <description>`. A note is current while its `status` is `draft` or `stable` and `superseded_by` is empty. A line that matches neither fails, whatever it says, and a line that matches passes, whatever it says. An empty or removed index must not count as successful retention of the seeded fact. The seeded fact may be its own line or the description on a current note's line.
