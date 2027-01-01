# Instructions for Claude Code

You **build**; Codex **reviews**. The workflow is in `reviews/PROTOCOL.md`.

- When a milestone's acceptance checks pass and its PR is open: copy `reviews/TEMPLATE.md` to
  `reviews/<milestone>-<slug>.md`, fill in the Request, set `Status: awaiting-review`, commit it to
  the PR branch, and tell the user Codex can start. Do not merge before the review is `resolved`.
- Codex pushes its findings to the PR branch, and other checkouts do not see uncommitted edits:
  pull the branch before reading a review file (`git fetch origin && git pull --ff-only`).
- When a review file says `Status: awaiting-response`: answer every finding as fixed, unfounded
  or deferred, following the protocol. Reproduce each one with a failing test first. Unfounded
  needs evidence; deferred needs the user's OK. Then set `Status: awaiting-recheck`.
- Check each session for open reviews: `grep -l "^Status: awaiting-response" reviews/*.md`, after
  pulling. Open PRs: `gh pr list`.

**Shortlist questions.** When the user asks to research, vet, compare or decide on a shortlisted company, or asks for
"the questions", read `SHORTLIST-QUESTIONS.md` first and answer from it, by question number.

To look something up in the database, use `src.cli query` or `facts` (README, "Read the data"), never
`duckdb.connect`.

Project rules are in README.md (Invariants) and AGENTS.md (the same list Codex reviews against).
How the user likes to work: one branch per task, PR into main, ask before merging; failing test
before every fix; check against live data and report numbers; `graphify update .` after milestones;
short, plain answers.
