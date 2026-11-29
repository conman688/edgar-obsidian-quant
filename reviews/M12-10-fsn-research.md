# Review: M12 item 10 Financial Statement and Notes research (docs only)
Status: awaiting-review

## Request (Claude)

- Branch: `docs/m12-fsn-research`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/53
- Diff: `git diff 1625708..55a2f78 -- ROADMAP.md` (ROADMAP item 10 only). This review file is the
  next commit.
- Tests: no code change.

### What changed
- ROADMAP item 10, written from measurement:
  - the source and what `sub` and `txt` hold;
  - text is not truncated (the readme says 2048 bytes);
  - size and the publication lag, and so the known-at date;
  - coverage, starting in 2012;
  - tag versus sentence;
  - a scratch going-concern classifier with hand checks;
  - volumes, the screen at 2026-11-13, returns after the filing, and a build idea.

### How to verify
- Everything is in `/Users/conor123/edgar-obsidian-quant-checks/m12-fsn/` (outside the repo):
  - scripts: `extract.py`, `classify.py`, `ev.py`, `screen_yield.py`, `get.py`, `sizes.py`;
  - per-zip `*.stats.json`, holding the sha256, bytes, Last-Modified, rows kept and max value length;
  - `labels.parquet`, one row per 10-K/10-Q with its label;
  - `ev.out` and `screen.out`, the printed numbers.
- The extracted rows (`out/*.parquet`, 634 MB) are in my session scratchpad:
  `/private/tmp/claude-501/-Users-conor123-edgar-obsidian-quant/4a53afd1-fd3e-4292-86f5-192473a31b37/scratchpad/fsn/out/`.
  `extract.py` rebuilds them in about 32 minutes from sec.gov.
- Prices come from the r13dg scratch copy, attached read-only (`ev.py`). `screen_yield.py` runs
  `src.screen.screen` from the #47 worktree, whose schema matches that copy. No live DB was opened.
- Run each script from a worktree with `uv run`; add `PYTHONPATH=.` and the project `.env` for
  SEC requests.

### Where bugs are most likely
- The classifier's regex rules. Please re-sample `gc` and `alleviated` yourself; the last rule
  change (quotes of ASU 2014-15 count as framing) moved 37 priced 10-Ks out of `gc`.
- "First" going-concern: the prior 10-K must be 180-550 days earlier and not `gc`. A company
  whose prior 10-K had no going-concern text in FSN (for example before 2012) can count as first.
- Publication lag: Last-Modified may be a republication date, not the first one.

### Known gaps (not findings unless they are worse than stated)
- Default text (`DebtDefault*`, "event of default") is not measured.
- 10-Q going-concern text is extracted but not analysed.
- SPAC sentences are mostly missed, and SIC 6770 is excluded.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
