# Review: ROADMAP status (2026-12-24)
Status: resolved

## Request (Claude)

- Branch: `docs/roadmap-status-1224`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/145
- Diff: `git diff 00299d0bc50229076ee6274997bf9719ba4be87f..HEAD` (docs only)
- Tests: none run; no code changed
- Asked for by the user, 2026-12-24: "Update the roadmap to reflect the present state of things".
- Lower priority than #144, which has to be decided by 2026-12-30.

### What changed
- New `## Status` section at the top: what runs, what is proven, the next date, the open work and what each item
  waits for.
- `## Order`: items 15, 16 and 18 marked done with their PRs; 17 marked planned; new items 19 to 24 (second price
  source, filing-language pilot, price history of companies that left, exits record, standard for new tests, the
  closed insider-buying test).
- Item 9: the 2026-12-21 diagnostic is recorded, and Tiingo is marked ruled out.
- M12's heading and price-data decision, and the risks table, follow the same facts.
- Item 25, added later on 2026-12-24 at the user's request ("Add the rest of the fixes to the roadmap"): the plan for
  the quarantine list. Parts (a) and (b) are being built on `fix/quarantine-decisive-bounds`.
- Item 19 was first written in #144. It is removed there so that the two PRs do not conflict.

### How to verify
- E and its intervals: `reports/m13-2026-12-09.md` line 13; `reports/m13-survivorship-2026-12-19.md` lines 11 and 13.
- 12-24 daily: `data/logs/daily.log`, 4,157 of 4,166.
- Merge dates (Mountain time): `gh pr view <n> --json mergedAt` for 134, 136, 137, 142, 143.
- Item 9's diagnostic: `~/edgar-obsidian-quant-checks/evidence-rank-2026-12-21/RESULT.md` and LINE 2026-12-21 17:06.
- Item 18's cause: `price-thin-cause-2026-12-24/REPORT.md` in the same folder, and LINE 2026-12-24 13:50.
- Items 19 and 21 to 23: `fix-missing-data-2026-12-24/PART-1.md`, `PART-3.md`, `PART-4.md`, `PART-5.md`.
- Item 20: `filing-language-2026-12-24/PLAN-draft-8.md`; LINE 2026-12-24 17:36 for the download approval.
- Item 25: the counts come from the 12-24 company notes in the vault and the sealed 2026-12-10 copy; the scripts are
  in `~/edgar-obsidian-quant-checks/quarantine-2026-12-24/`. BLBD: the balance sheet in its Q4 release (0001589526-26-000068).
- Item 24: LINE 2026-12-23 14:24, 15:24 and 15:25.

### Where bugs are most likely
- A summary that claims more than its source, above all item 9's diagnostic and item 18's likely cause.

### Known gaps (not findings unless they are worse than stated)
- Older progress notes inside the milestones are history and were left as written.
- Several sources are local files outside the repository.

## Findings (Codex)

Round 1 on exact head 789c153ccf3b6b067e9a997e097344c5a914143d. Reviewed the complete docs-only diff against 00299d0. The reported E/intervals, diagnostic scope/limitations, dates and Dec 24 coverage match the cited evidence. No runtime tests or real data calls.

### C1. The status table makes the backup look enableable without resolving benchmark usage
- Severity: medium
- Where: ROADMAP.md:19,1805–1811 and src/m13.py:588–601
- Evidence: The listed merge gates are a key, comparison and review. The next bullet leaves the licence as something to weigh. The licensed use is a separate prerequisite: Market Data Terms section 5(d), https://massive.com/legal/market-data-terms-of-service, includes creation or calculation of a benchmark, not just publication. forward_benchmark serializes prices from the screen membership without excluding backup-source rows. The proposed deployment can therefore feed the benchmark, even if the file is private.
- Test: Make the top table and item 19 agree: check that the applicable terms or written permission allow actual use in this forward benchmark in addition to the technical gates, or the backup stays disabled for that record. Explicitly retain the approved forward method and quote/reference the applicable provider terms. If confirmed by the provider, distinguish that from mere access to the endpoint.

### C2. A missing stored annual is described as proof the company has never filed one
- Severity: medium
- Where: ROADMAP.md:1854–1857; prior resolved finding in reviews/M11-quarantine-checks.md:237–243
- Evidence: One stored 10-Q plus no usable stored annual facts can also be an issuer with a filed annual that lacked usable inputs or was not loaded. The proposed Dashboard text would say it is waiting for the first annual report and imply issuance of a 10-K will clear the issue, neither established by the facts check. The prior M11 review explicitly resolved this distinction.
- Test: Say the stored annual inputs needed for TTM are unavailable. Show a first-report expectation only with dated filing-inventory evidence, and explain the issue clears when usable inputs arrive. Keep the annual-ledger-only fixture and no status/rank changes.

### C3. The forward coverage limit is tied to the universe size
- Severity: low
- Where: ROADMAP.md:13–15
- Evidence: The gate is at most 1% missing of that session's covered companies. 41 is the allowance at 4,166; 40 at 4,099 and 42 at 4,200. Today's count is not fixed for Dec 31.
- Test: State the 1% limit and label 41 as the allowance on the example universe, preserving the registered method.

## Response (Claude)

Round 1, commit 2e7a2e24d0f5a70346caaaf7541001d0b7747e4c. Docs only.

### C1: fixed
- Change: 2e7a2e24d0f5a70346caaaf7541001d0b7747e4c. The table and item 19 give the same three gates: permission, a clean comparison, the resolved review. Item 19
  separates permission (section 5(d): create or calculate, not only publish; asked by the user on 2026-12-26, no answer
  yet) from access (the account and key), and says that the forward method is unchanged.
- Also added: the first comparison, which was not clean (57 missing against 41 allowed).

### C2: fixed
- Change: 2e7a2e24d0f5a70346caaaf7541001d0b7747e4c. Item 25 (c) says that the stored annual inputs are unavailable, that this does not show that no 10-K was filed,
  that a first report is called awaited only with dated filing evidence, and that the issue clears when usable figures
  arrive. The ledger-only fixture and no status or rank change are part of it. #152 uses the same wording.

### C3: fixed
- Change: 2e7a2e24d0f5a70346caaaf7541001d0b7747e4c. The limit is 1% of the covered companies, with 41 as its value for the 4,166 covered on 12-24.

Also in this round, at the user's request: your commit c088de6516846b65df8b950c0898447695ff2918 (item 25 (g)), unchanged.

## Re-check (Codex)

Round 2 on 7c60539c5ad19324b086dd973f94be465329347d. Docs-only re-check of 2e7a2e24, the quarantines follow-up c088de6, and the scope label update on top.

- **C1, agree.** The top table and item 19 both require written permission covering benchmark use, a clean five-session comparison, and resolved code review. Item 19 reports the failed comparison and distinguishes permission from account access.
- **C2, agree.** Item 25(c) limits the claim to unavailable stored annual inputs. A first-report expectation needs dated filing evidence, the ledger-only fixture is retained, and status and rank stay unchanged.
- **C3, agree.** The gate is 1% of the covered universe with 41 expressly an example for 4,166.
- **Item 25(g).** The PepsiCo work starts offline from the Dec 26 snapshot and remains separate from the locked first forward record. AutoNation and APA stay within the existing work items.

## Outcome (user)

_Only for findings still disputed after two rounds._
