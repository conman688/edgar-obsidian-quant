# Review: split src/db/queries.py into modules, no change in behaviour
Status: awaiting-response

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

Round 1 reviewed `fd8685bd6e49f133028ee1bd81d1873d20ea6408` against `d788b6e`.
Both required GitHub pytest jobs were green. All 65 original function and constant definitions
have identical ASTs and remain available on the package. In fresh Python processes, SQL was
byte-identical for 18 metrics configurations (including the leakage check) and the default
screen. Six focused 13D/G tests passed, including the changed XML-era fixture. I read the
supplied full-suite log (1,185 passed) and saved screen comparison (4,159 rows each, same
SHA-256 `a1860403efd7179ed5d0b25d0292403fbd68d04a7d9cb7ad7febfe053acff99a`). The #90 and #91
diffs share no paths. I used no live database or backup copy.

### C1. The package masks the new valuation module with its legacy function
- Severity: low
- Where: src/db/queries/__init__.py:13,37
- Evidence: The initializer first binds the `valuation` submodule, then overwrites the same
  attribute with the legacy function. In a clean process
  `import src.db.queries.valuation as valuation_module` binds a function. Accessing
  `valuation_module.STALE_DAYS` fails even though `importlib.import_module("src.db.queries.valuation")`
  returns the module. Existing callers that import the valuation function still work. The new
  package does not expose the valuation module the same way it exposes the other four.
- Test: Verify a normal dotted import exposes the owning module and that
  `from src.db.queries import valuation` still evaluates the legacy function. A distinct
  module name can preserve both normal imports.

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
