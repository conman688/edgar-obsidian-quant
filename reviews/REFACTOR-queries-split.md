# Review: split src/db/queries.py into modules, no change in behaviour
Status: awaiting-review

## Request (Claude)

- Branch: `refactor/queries-split`  PR: (see PR description)
- Diff: `git diff d788b6e..<head>` (a move: view with `git diff -M` / `--color-moved`).
- Tests: full suite 1185 passed (edgar-obsidian-quant-checks/queries_split_full.out).

### What changed
- `src/db/queries.py` (1,230 lines) becomes a package `src/db/queries/` of five modules, cut at
  section boundaries, bodies moved verbatim:
  `valuation` (share trend, constants, `latest_periodic_sql`, `valuation_sql`), `insiders` (buys,
  sells, flow, holdings), `events` (8-K items, late filings, offerings), `holders` (short interest,
  13F, 13D/13G, Form 144), `filings` (going concern, SIC as of / as filed). No module imports
  another; each imports only what it uses.
- `__init__` re-exports every top-level name of each module, private ones included, so all 24
  importers are unchanged.
- `tests/test_m12_13dg.py`: its two monkeypatches of `XML_13G_FROM` now patch `queries.holders`,
  the module whose `stakes_sql` reads it (patching the package would not reach it).

### How it was checked
- Both metrics SQL pins unchanged (byte-identical SQL text: cached snapshots survive).
- Scratch screen on the 2026-12-02 backup (read-only, as of 2026-11-27) with main d788b6e and with
  this branch: 4,159 rows each, the same sha256 a1860403...; script and output
  edgar-obsidian-quant-checks/queries_split_screen.py / .out.

### Where I could be wrong
- A monkeypatch of another module constant through the package would silently stop working;
  the only ones in the suite were the two above (grep for setattr on queries).

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
