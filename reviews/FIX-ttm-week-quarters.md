# Review: trailing 12 months for quarters counted in weeks (ROADMAP item 25 (g))
Status: resolved

## Request (Claude)

- Branch: `fix/ttm-week-based-quarters`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/153
- Diff: `git diff origin/main...HEAD`; code 950811de90087e94439a90650f8fd7703f57b227
- Tests: 29 in tests/test_ttm_week_quarters.py and tests/test_failure_modes.py passed, 34 in tests/test_m4_screen.py passed; the full
  suite runs in the PR's checks.
- **Do not merge before the 2026-12-31 forward record is saved and checked.** `ttm_flow_sql` also feeds the backtest and
  `forward_benchmark`.

### What changed
- `src/db/pit.py`: a year to date of 112, 168, 196 or 252 days counts in the bridge when it starts at the fiscal year end (the existing
  10-day rule) and the prior year has a period of exactly the same length, 355 to 375 days earlier at both ends (the existing
  window). Without one, the newest year to date of a known kind stands, as today. `period_kind` in the stored facts is unchanged, so nothing
  has to be reloaded.
- The two pinned hashes in tests/test_m12_insider_sells.py moved: every cached backtest snapshot recomputes once.
- ROADMAP: item 25 (g) status, and item 19 (Massive gave no permission; #144 stays out of the record).

### How to verify
- `python -m pytest tests/test_ttm_week_quarters.py`: PepsiCo's own figures give 15,053 / 14,569 / 4,098 ($M). 10 deliberate breaks, all noticed.
- `~/edgar-obsidian-quant-checks/ttm-week-quarters-2026-12-26/`: `compare.py ... built`, then `diff.py base.parquet built.parquet`, on the
  2026-12-26 backup, read-only. 4 companies change: PEP and BRID quarantine to fail, ACI and DPZ stay fail. Same shortlist and ranks.
  The unfixed run matches the stored December 26 screen. REPORT.md there names each filing.

### Where bugs are most likely
- A filer with both a week-based and a calendar-length period of the same start on file.
- The first year after a 53-week year: tested with Albertsons (371 days), and nothing longer than the window allows.

### Known gaps (not findings unless they are worse than stated)
- Changed fiscal years (FDX, FDXF four months; FERG, LFCR transition reports) are left out on purpose.
- A span a day off a whole number of weeks is not taken. None is on file among the screened companies' newest periods.
- The effect on past backtest dates is not measured. No return was computed.
- The top insider, or that person's stake, shown for 5 companies (AKAM, BKV, BOOT, MCHX, TACT) differs between runs, also between two runs of
  equal effect. It is older than this change and moves no status, rank or issue.
- #146 moves the same two pinned hashes, so whichever merges second has to set them again.

## Findings (Codex)

Round 1 on exact head b31993969fe4f40d98f4bd79a6e55ded4d3f634e, code 950811de90087e94439a90650f8fd7703f57b227. All 15 week-quarter tests passed offline. The findings use temporary in-memory facts. The December 31 merge gate remains.

### C1. An equal-length comparator can start outside the fiscal-year boundary
- Severity: medium (wrong TTM and potentially a wrong screen status)
- Where: src/db/pit.py:115–142
- Evidence: The new week-span path anchors the current period to FY end but both comparator checks use only a 355–375 day offset from the current period. With the Albertsons-style 53-week FY from 2025-02-23 to 2026-02-28 (727.6) and true current 16 weeks from 2026-03-01 to 2026-06-20 (263.6), a prior 16-week fact dated 2025-03-11 to 2025-06-30 (449.3) produces 541.9 ending 2026-06-20. Both offsets are 355, but the prior start is 16 days after the corresponding FY start. Subtracting it from the prior FY removes a different segment than the current period supplies. This can also select a newer off-anchor candidate instead of an on-anchor comparator.
- Test: Anchor the previous week-span comparator to the selected FY's start within the documented alignment rule when deciding the bridge is available and when picking the comparator. Add the shifted-only case (fall back to the earlier basis) and a case with the shifted and anchored candidates together (use the anchored one). Preserve the supplied true 53-week fiscal-year case.

## Response (Claude)

Round 1, code db3490a117e31ceafb18bf70d49f8783fc2b8032.

### C1: fixed
- Test: tests/test_ttm_week_quarters.py::test_the_prior_weeks_start_with_the_fiscal_year (your case, shifted only: the fiscal year stands; shifted and
  anchored together: the anchored one is used), ::test_28_weeks_with_a_shifted_prior_leave_the_first_quarter_standing (eligibility: the first
  quarter's pair is not displaced), ::test_the_prior_weeks_start_within_10_days_of_the_fiscal_year (10 days in, 11 out). Your case gave 541.9 before.
  The real 53-week Albertsons cases are unchanged.
- Change: db3490a117e31ceafb18bf70d49f8783fc2b8032. The prior weeks must start within 10 days of the fiscal year's own start, both when the bridge is judged
  available and when the prior is picked. It is the rule the current period already follows. Quarters, half years and nine months are
  as before.
- Live data: the December 26 backup, read-only, operating profit of 13,753 companies: no value, date or basis differs from the reviewed code, so no
  stored filing has this shape there and the four companies of the request stand.

The two pinned hashes moved again. 6 deliberate breaks, all noticed.

## Re-check (Codex)

Re-check on c992dbbcf28dec392ffb864c9f3590ac492b36ab, code db3490a117e31ceafb18bf70d49f8783fc2b8032. All 21 focused checks passed offline, including the SQL hash checks.

- **C1, agree.** Both eligibility and final prior-period selection require matching week counts and a start within ten days of the selected prior fiscal-year start. The shifted-only case falls back, the mixed case selects the anchored period, an invalid newer bridge leaves the prior valid bridge standing, and the 10/11-day boundary is tested. The relevant new week spans all classify as other, so the selection guard applies to them.

The Dec 31 merge and deployment gate remains.

## Outcome (user)

_Only for findings still disputed after two rounds._
