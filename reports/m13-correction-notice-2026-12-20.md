# M13: correction notice, "upper bound" (2026-12-20)

A dated note, as the pre-registration requires for any change ("What would change this plan"). It
edits no earlier file. Those files stay as written; read them with this note.

## What was wrong

These files say the survivorship gap makes every result an upper bound:

- `reports/m13-preregistration-2026-11-30.md`, step 7: "results stay an upper bound".
- `reports/m13-step5-note-2026-12-09.md`, lines 50-52: "an upper bound until the survivorship
  correction ... runs".
- The generated reports `reports/backtest-2026-11-04.md`, `reports/m13-2026-12-01.md` and
  `-baseline.md`, `reports/m13-2026-12-09.md` and `-baseline.md` (their "Survivorship gap" line).

The picks and the benchmark both come from priced companies only. A missing company can be a loser
or a winner on either side, so the bias can go either way and the gap bounds no number. ROADMAP's
summary of the M13 run already said so ("may carry survivorship bias in either direction"); the
files above kept the older reading.

## What holds instead

- The survivorship correction ran (M13 item 9). Report of record:
  `reports/m13-survivorship-2026-12-19.md` (#126, merged as 8bfbbd9). Reading **survives**, as an
  issuer-level registration sensitivity: E 16.8% uncorrected (-0.1% to 44.1%) becomes 12.4%
  central (-0.2% to 33.5%) and 9.8% low (-3.4% to 31.8%). None of the 69 shadow picks has timely
  common-class proof.
- Every result still carries the gap (57.2% of active filers unpriced on the average date). The
  correction gives a sensitivity range, not the true return.
- From this note on, `m13.render` and `backtest.render_report` print the gap without "upper bound".

## What does not change

No number, pick, interval or reading in any report. The method of record is unchanged. The
2026-12-09 baseline's "No factor snapshot" line is correct as written: that run used none.
