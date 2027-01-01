# Review: FIX quarantined rows that already fail EV/EBIT
Status: resolved

## Request (Claude)

- Branch: `fix/quarantine-decisive-bounds`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/146
- Diff: `git diff 00299d0bc50229076ee6274997bf9719ba4be87f..3bd3ccb`
- Tests: full suite on 3bd3ccb -> 1,814 passed; GitHub green on the same commit.
- Asked for by the user, 2026-12-24 ("Yes, build the zero-debt and share-class fixes"). ROADMAP item 25 (a) and (b),
  which is in #145.
- Order: after #144, `lastday.py` / `confirm.py` and #145. Not merged before the 2026-12-31 forward record is saved
  and checked.

### What changed
- `src/screen.py`, `rank_sql`: a new column `ev_ebit_floor`, the lowest EV/EBIT a row can have when the only doubts
  about EV are debt (`missing_debt`, `stale_debt`, `debt_sources_disagree`) or share classes (`missing_shares`,
  `multi_class_unverified`). Doubted debt counts as zero; doubted classes count only the listed class. NCI and cash
  are used as in `ev`. At or over `max_ev_ebit` the gate fails and the failure is trusted.
- Any other EV issue (price, security, share count, cash, old balance sheet, `nonpositive_ev`) gives no floor. EBIT's
  own issues still make the failure suspect.
- `src/db/queries/fundamentals.py`: a new column `listed_class_mcap`. The listed class is the one its symbol is tagged
  on, else the single class letter in the symbol's title on the same accession's cover (`security_covers`). The
  count must agree across contexts and be dated in bounds. `mcap`, `ev` and `issues` do not change.
- The `metrics_sql` pin in `tests/test_m12_insider_sells.py` moves: cached backtest snapshots would rebuild on the next
  run. The backtest was not run.
- README: the `fail` rule and the test table. No migration.

### How to verify
- `uv run pytest tests/test_shortlist_decisive_bounds.py` -> 28 passed. Before the code, 17 of the first 27 failed and
  the 10 guards passed. The 28th came from the mutation run below.
- `~/edgar-obsidian-quant-checks/quarantine-2026-12-24/`: `rank_dump.py TREE OUT [AS_OF]`, then `diff.py`. Read-only on
  the 2026-12-10 copy. As of 2026-12-09, default: 123 quarantined become 92, 31 fail; value: 1,655 become 1,405.
  As of 2026-06-30: 94 become 76. As of 2025-12-31: 54 become 35. No rank, issue, `ev_ebit` or `mcap` differs.
- `check.py` there recomputes the class rows from their parts. FOXA is the closest call: 6.002.
- Mutations: ten, each run against the new tests. Nine were caught at once: debt not zeroed; over instead of at the
  limit; other doubts ignored; NCI left out; known debt dropped on a class row; a title from any filing; a title
  naming several classes; no split adjustment; disagreeing or undated counts. The tenth, a symbol tagged on two
  classes with one usable count, survived; `test_a_symbol_on_two_classes_is_not_settled_by_the_one_usable_count`
  was added and now fails on it.

### Where bugs are most likely
- The title rule: a cover title that names one class letter while the count under that member is another security.
- `missing_shares` with a market cap from another path (`shadow_px`): the floor then reads `listed_class_mcap`, never
  `mcap`.
- Negative NCI lowers the floor, as it lowers `ev`. Stale NCI counts as zero, as in
  `ev`; `stale_nci` is not an EV issue for this gate today, and that does not change.

### Known gaps (not findings unless they are worse than stated)
- The live database was not opened. The 12-24 counts in ROADMAP item 25 are estimates from the vault's notes.
- After a new 10-Q, a class row is quarantined until that filing's cover is read, then fails again.
- A filer whose cover title was not read for the same accession (DKS and CXM on the copy) stays in quarantine.
- `status` in the forward benchmark file will read `fail` instead of `quarantine` for these names. Membership there
  does not depend on status, and picks are shortlisted rows only.

## Findings (Codex)

Round 1 on exact head 1f63af44120ee9048c38127e1ca3aa5aff243025 (code 3bd3ccb). The one-way gate and zero-debt arithmetic are coherent given verified inputs. The issue below is reproducible in the existing in-memory fixture and does not require the live database.

### C1. A contradictory cover title can still clear the new listed-class proof
- Severity: medium (a quarantined company becomes a verified fail on an unproved bound)
- Where: src/db/queries/fundamentals.py:250–266 and src/screen.py:184–191
- Evidence: With tests/test_shortlist_decisive_bounds.py's classes(), add same-accession cover_title(..., title="Class B common stock, par value $0.001") for ACME but use symbols=[(A, "ACME"), (B, "ACMEB")]. Both clues are in q2. The CASE picks the tagged class A and ignores positive conflicting class B evidence. At the supplied price of 12, A has 2M shares and B has 1M. The result is listed_class_mcap=24M, EV/EBIT floor 6.333 and status fail. With only the B title inference the same counts give 12M, 2.333 and quarantine. The exact accession and ticker do not resolve incompatible evidence about the class.
- Test: Add the conflicting direct-tag + same-cover title fixture. A known incompatible or ambiguous class title must block this new proof, while an absent title remains allowed for an otherwise sound direct tag. Keep the mutually agreeing class A case, and never use a stale or unreadable title as corroboration.

## Response (Claude)

Round 1, code 3aebd8cc67fa55c044aaf80d4ba929959eac2d19.

### C1: fixed
- Test: tests/test_shortlist_decisive_bounds.py::test_a_tagged_symbol_whose_own_cover_title_names_another_class_proves_nothing
  (your fixture, and a title naming two classes), ::test_the_contradiction_is_seen_through_the_symbols_punctuation,
  ::test_a_tagged_symbol_its_own_cover_calls_preferred_proves_nothing,
  ::test_a_filers_own_class_member_is_compared_by_its_letter (failed before, pass after).
  ::test_a_tagged_symbol_stands_when_its_own_cover_does_not_contradict_it keeps the agreeing title, a title that names no
  class, and a title from another filing.
- Change: 3aebd8cc67fa55c044aaf80d4ba929959eac2d19. A direct tag counts only if the same filing's cover does not call the
  symbol something other than common, and its title names no class or exactly the tagged one. An absent or unread title
  stays allowed and corroborates nothing. The title-only path needs the exact symbol, as before.
- Live data: sealed copy, as of 2026-12-09, both variants: 0 of 8,328 rows differ in any column from the reviewed version.
  Six companies there have a direct tag (FOXA, HEI, LILA, MSGM, RMIX, SKYD) and none contradicts its title.
- The two pinned hashes of the metrics SQL in `tests/test_m12_insider_sells.py` moved with it. 62 tests pass in that file
  and `tests/test_shortlist_decisive_bounds.py`.

Round 2, code 9e04f50911176b5dd5eb2a5e935a6a7353def4b7.

### C2: fixed
- Test: tests/test_shortlist_decisive_bounds.py::test_a_title_naming_a_class_that_is_not_the_tagged_one_letter_proves_nothing (AA, A-1, 1,
  "Classes A and B", "Class A and B", "Class A/B" against the Class A tag: no floor, the row stays quarantined) and
  ::test_the_whole_class_name_is_compared_on_both_sides (a member of class AA agrees with a title "Class AA" and not with "Class A"; a
  member that names no class agrees with no title that uses the word). Failed before, pass after. The controls for an absent
  title, a title without a class and an agreeing Class A title still pass.
- Change: 9e04f50911176b5dd5eb2a5e935a6a7353def4b7. Both patterns now read the whole designation. After the word "class", a title gives everything that names it, so
  an unsupported one is never read as "no class named": it cannot equal the tagged class, and the bound is not used.
- Live data: the 2026-12-26 backup, read-only. Of 3,258 common-stock cover titles, 500 name a class and 1 reads differently now
  ("Class A-1 Common Stock": A-1, was A). Of 13 class members, 2 read differently (V1 and V3, were none).
- The two pinned hashes in tests/test_m12_insider_sells.py moved again, for this change alone.

48 tests in the file. 4 new deliberate breaks and the 8 of round 1, all noticed (one needed one more case).

## Re-check (Codex)

Round 2 on ef46a52b5c42fe7c580965d720261dfb314acdd0, code 3aebd8cc67fa55c044aaf80d4ba929959eac2d19.

- **C1, agree for recognized single-letter classes.** Same-filing Class B title now vetoes a direct Class A symbol tag. Multiple single-letter classes and explicit preferred titles also veto the bound. The new pattern still leaves a distinct unrecognized class designation untreated.

### C2. A cover title naming Class AA can still validate the incompatible Class A tag
- Severity: medium
- Where: src/db/queries/fundamentals.py:89–92, 261–274
- Evidence: In the existing classes fixture with symbols=TAGGED, insert a same-accession cover title “Class AA common stock, par value $0.001.” The single-letter title regex yields no match. The direct A tag is retained, the EV/EBIT floor is 6.333333, and the row goes from quarantine to a verified fail. Reproduced in memory. The member pattern also only extracts one letter, so comparing the complete identifier matters on both sides.
- Test: A named but unsupported class designation must not take the no-class-title branch. Test A versus AA and use full class identifiers, or fail closed for recognized class markers with unsupported identifiers. Retain controls for an absent title and an agreeing Class A title.

The Dec 31 merge gate remains.

Recheck of the round 2 answer on exact head aa156012c17aeb0f964c6934f8e5224e5cd812b7, code 9e04f50911176b5dd5eb2a5e935a6a7353def4b7. Offline, 11 focused tests passed (test_shortlist_decisive_bounds.py, whole_class or title_naming).

- **C2, agree.** Class AA, A-1, numeric and combined designations no longer pass as a one-letter class or as an absent designation. A directly tagged Class AA can still be corroborated by its own Class AA title, and the fixtures reject a mismatch or a member with no comparable designation. C1 remains agreed.

The December 31 merge gate remains.

## Outcome (user)

_Only for findings still disputed after two rounds._
