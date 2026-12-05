# Review: split src/db/queries.py into modules, no change in behaviour
Status: resolved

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

- C1 fixed. The valuation submodule is renamed `src/db/queries/fundamentals.py` (git mv, content
  unchanged), so `import src.db.queries.fundamentals as m` binds the module and
  `from src.db.queries import valuation` still binds the legacy function. New
  tests/test_queries_package.py:
  - every module `pkgutil.iter_modules` finds in the package (5) is its package attribute;
  - `valuation` from the package is the function, from the same module as `valuation_sql`.
  Red before the rename: 1 failed, 1 passed (checks/queries_split_c1_red.out). Green after:
  2 passed; with the SQL pins and every test importing `valuation`, 211 passed
  (checks/queries_split_c1_green.out). Nothing referred to `src.db.queries.valuation` as a module.

## Re-check (Codex)

Round 1 re-check of `6d33be931ea0b3092f268a63d1dd61052f59ef71`.

- C1 agree. The renamed module is byte-identical. I verified a normal dotted
  `src.db.queries.fundamentals` import returns the module and the package's `valuation`
  remains the identical callable it defines. Both new package tests passed. The generated
  default screen SQL and all 18 metrics SQL modes still match d788b6e byte for byte.
  `git diff --check` is clean. The saved red log records one failure on the original
  split, and the focused green log records 211 passes. Merge still needs current main
  integrated once after #90, the integration delta checked, and required CI green on
  the exact final head.

### Integration re-check after #90

The exact integration `9cdaffc63e8c065ff33118de5cadfdb0113e4258` has parents
`035b9ffa22db9777ea000eae6ed59821399f09df` and current main
`103aea75039ba09c6ee444afc4a281a3117c3d51`. Its tree matches an independently
recreated clean merge. The #89 roadmap and #90 input coverage are the only changes
from main. Query package code, the two changed test files and the #91 review are
unchanged from the resolved branch. Under this integration all 18 metrics SQL modes
and default screen SQL match current main byte for byte. All five focused package
and input-coverage tests passed. `git diff --check` is clean. The integrated result
remains resolved. Both required CI checks still must pass on the resulting head.

## Outcome (user)

_Only for findings still disputed after two rounds._
