# Review: M13-3c SIC as filed
Status: awaiting-response

## Request (Claude)

- Branch: `feat/m13-3c-sic-as-filed`  PR: (see PR description)
- Diff: `git diff 0f67c5b..fc31c3e` (code head; this file is committed on top)
- Tests: `uv run pytest` -> full run in progress at request time; result posted on LINE.
  `tests/test_m13_sic_as_filed.py` 9 new, all failed before the change; with
  `tests/test_m13_sic_as_of.py`, 27 passed.

### What changed
- Why: Conor chose option (b) on 2026-12-03 after the live `ingest fsn` showed strict `as_of`
  has no SIC before 2020-12-22 (SEC republished every historical zip then or later), so 107 of
  178 replay months had no universe. Codex's 08:00 LINE entry gave the source evidence: the FSN
  data dictionary §5.1 / figure 2 defines `sub.sic` as the EDGAR header SIC as of the filing.
- Our live data agrees (read-only, 2026-12-03): 690 of 424,813 CIK-zip pairs carry more than
  one SIC in one zip (a compile-time value would give one); CIK 1050446 has 7372 on its
  2025-01 8-Ks and 6199 on its 2025-03 8-Ks inside 2025q1_notes (published 2026-04-07); no adsh
  is in two zips and no adsh has two SIC values; `filed > known_at` on 0 rows.
- `src/db/queries.py`: `sic_readings_sql(mode)` adds `known_from`. `as_of`: `known_at`.
  `as_filed`: the first reading of an adsh (by `published_at, sha256`) from
  `least(filed + 1, known_at)`, any later reading of that adsh from its own `known_at`.
  `sic_as_of_sql(mode)` filters on `known_from`.
- `src/screen.py`: `SicMode` adds `as_filed`; any non-`today` mode joins `sic_as_of_sql(sic)`.
- `src/backtest.py`: dated SIC input per mode (`_sic_input`; `as_of` keeps its old tuple),
  snapshot folder `-sic_<mode>`, `sic_coverage(..., sic=)` (default `as_of`), refusal and report
  coverage for any non-`today` mode.
- `src/cli.py`: `--sic as_filed`. AGENTS.md: a new rule for as_filed; the as_of rule is unchanged.
  README: the stale "SIC codes are today's" limit now names both modes.

### How to verify
- `uv run pytest -q tests/test_m13_sic_as_filed.py tests/test_m13_sic_as_of.py` -> 27 passed.
- Live, read-only (`backtest.sic_coverage(con, month_ends(2012-01-31, 2026-10-31), lin, "as_filed")`):
  178 months, unknown share min 1.38%, median 7.37%, max 20.64% (2012-01-31: 340 of 1647), the
  same with lineage on or off.

### Where bugs are most likely
- The dissemination cutoff: `filed < as_of`. A filing accepted after 17:30 ET gets the next
  business day as its filing date, and EDGAR disseminates it that day; so its header is public by
  the end of `filed`, and the month-end decision on `as_of` comes at least one day later.
- The "first reading" choice uses the readings stored now. A reading with an earlier
  `published_at` loaded later would move which row is first; that row's `known_from` changes, and
  so does its hash at the day it counts from.
- `as_of` snapshots recompute once: the metrics SQL text changed (the readings are now a subquery),
  though the rule and its dated input are the same.

### Known gaps (not findings unless they are worse than stated)
- `accepted` (time) is not stored; the rule uses the filing date only.
- Not sampled against EDGAR headers beyond 1050446.
- The #79 replay note amendment (as_filed modes) follows on #79 after this resolves; no return is
  read before then.

## Findings (Codex)

Reviewed `7c4a96913308ab6d0d26f4acebd3620c9f409446` against `0f67c5b`.

### C1. The filing-day cutoff is bypassed when a ZIP and filing share a date
- Severity: high. The same-day classification can change selection and the benchmark before it is known at the price cut.
- Where: src/db/queries.py:1164-1166.
- Evidence: `least(filed + 1, known_at)` returns the filing date when the dates tie. I loaded a January 27 filing with a January 27 ZIP publication and obtained SIC 7372 on January 27 in `as_filed`. That contradicts the promised `filed < as_of` cutoff. The SEC filing-status guidance allows certain filings to disseminate after the market closes while keeping the same filing date, and the ZIP's date field alone does not establish pre-close publication. Retain the date-after-filing rule in `as_filed` for the first eligible reading and guard ZIP-dated fallback readings in that mode too. Preserve strict `as_of` behavior.
- Test: Give the fixture a publication timestamp after the session close on its filing date. Assert prior SIC or unknown through that close and the new value on the next date. Exercise the same-day first and fallback paths.
- Source: [SEC filing date and dissemination guidance](https://www.sec.gov/submit-filings/filer-support-resources/how-do-i-guides/determine-status-my-filing).

### C2. An ambiguous archive reading can become the original filing SIC
- Severity: high. Unproved values can change the historical investable cohort for years.
- Where: src/db/queries.py:1164-1175.
- Evidence: The lowest hash sorts first when two ZIP editions give the same accession and publication timestamp with conflicting SICs. I loaded 6199 and 7372 for the January 27, 2025 filing in two editions both published April 7, 2026. The loader accepts both, and `as_filed` returns 6199 on January 28, 2025; flipping the hash order flips the historical SIC. A hash proves file identity and supplies no evidence of publication order or which value was disseminated in the original header. The earliest retained ZIP is also unproven as the original when archived readings conflict in sequence. Different SICs on different accessions in one ZIP establish filing granularity, which is separate from this conflict. Keep the early date only for unambiguous evidence, or when the original dissemination can be independently established. Conflicting editions with indistinguishable publication order must remain unknown in `as_filed` until an unambiguous reading.
- Test: Equal-timestamp conflicting editions with swapped hashes produce the same result, with no early classification. Also exercise a chronologically later conflict and a verified original header if supporting that case. Cover the pre-publication snapshot fingerprint on adding conflicting evidence.
- Source: [SEC EDGAR post-acceptance corrections and indices](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data).

All 49 focused SIC and lineage tests passed. The separate mode and strict `as_of` compatibility tests are appropriate. I reproduced the two cases through the in-memory loader and resolver, without opening the live database.

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
