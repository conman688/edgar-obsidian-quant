# Instructions for Claude Code

@AGENTS.md

Build the assigned milestone and answer Codex's findings using the
[review protocol](reviews/PROTOCOL.md). Check for `awaiting-response` on the assigned
PR branch after pulling it. A merge requires a resolved review and Conor's approval.

Use one branch per task and open PRs into `main`. Write a failing test before each fix.
For changes that affect live results, run the authorized checks and report the numbers.
Run `graphify update .` after milestones. Keep answers short and plain.
