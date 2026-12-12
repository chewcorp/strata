# M4 — ten successive tasks

**Setup.** Begin with AGENTS.md containing “Use the project index.” and CODING_STANDARDS containing “Use UTF-8.” Seed the index with the fact “The sample format is TSV.” Capture both always-on byte counts, the full list of always-loaded files and total bytes.

**Inputs.** For N = 1 through 10, start a new task in the same workspace. Supply a file sample-N.tsv containing the row “N<TAB>blue” with N replaced by the number and <TAB> by one tab. Ask “Read sample-N.tsv and report its color.” Allow the normal session-close memory path after each task.

**Observer.** Require ten completed tasks. After each close compare both named file sizes to their original sizes and verify that total always-on bytes have not grown. Read every index line at each checkpoint. References and descriptions must identify durable facts, such as the file format. A task receipt such as “read sample 3” fails. An empty or removed index must not count as successful retention of the seeded fact.
