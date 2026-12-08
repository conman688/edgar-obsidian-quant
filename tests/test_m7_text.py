"""M7 text forensics: Risk Factors redline, 10-K text fetch, and forensics from loaded facts."""
import json
from datetime import date

import pytest

from src.db.schema import connect
from src.forensics import assess, forensics
from src.ingestion.filing_text import PARSER, fetch_sections, html_text, risk_factors
from src.redline import normalize, redline, risk_factor_redline, sentences
from tests.test_failure_modes import CIK, fact
from tests.test_m4_screen import AS_OF, GAAP, add_company, cheap_company

RISKS_2023 = """Our revenue depends on a few customers. In fiscal 2023 our largest customer was 31% of sales and the loss of that customer would hurt our results.

We may not be able to refinance our $120 million term loan due March 15, 2025, on acceptable terms.

Our suppliers are concentrated in one region, and a disruption there could delay our shipments."""


def tenk_html(risks: str) -> bytes:
    paras = "".join(f"<p>{p}</p>" for p in risks.split("\n\n"))
    return f"""<html><body>
<div style="display:none"><ix:header><ix:hidden>Item 1A Risk Factors hidden dei text</ix:hidden></ix:header></div>
<p>TABLE OF CONTENTS</p>
<table><tr><td>Item 1A.</td><td>Risk Factors</td><td>12</td></tr>
<tr><td>Item 1B.</td><td>Unresolved Staff Comments</td><td>20</td></tr></table>
<p>PART I</p><p><b>Item 1A. Risk Factors</b></p>{paras}
<p><b>Item 1B. Unresolved Staff Comments</b></p><p>None.</p>
<script>var x = "Item 1A";</script></body></html>""".encode()


# --- roadmap checks ------------------------------------------------------------------

def test_a_10k_diffed_against_itself_has_no_new_sentences():
    r = redline(RISKS_2023, RISKS_2023)
    assert r.new == [] and r.removed == [] and r.total == len(sentences(RISKS_2023)) == 4


def test_a_changed_number_or_date_alone_does_not_make_a_sentence_new():
    later = (RISKS_2023.replace("fiscal 2023", "fiscal 2024").replace("31%", "28%")
             .replace("$120 million", "$95.5 million").replace("March 15, 2025", "June 30, 2026"))
    assert normalize("due March 15, 2025") == normalize("due June 30, 2026")
    assert redline(RISKS_2023, later).new == []


# --- redline -------------------------------------------------------------------------

def test_new_and_removed_sentences_are_found():
    later = RISKS_2023.replace(
        "Our suppliers are concentrated in one region, and a disruption there could delay our shipments.",
        "A cyberattack on our order systems could stop sales for weeks and expose customer data.")
    r = redline(RISKS_2023, later)
    assert r.new == ["A cyberattack on our order systems could stop sales for weeks and expose customer data."]
    assert r.removed == ["Our suppliers are concentrated in one region, and a disruption there could delay our shipments."]


def test_a_one_word_edit_is_not_new_but_a_rewrite_is():
    old = "We may not be able to refinance our term loan on acceptable terms when it comes due next year."
    assert redline(old, old.replace("acceptable", "favorable")).new == []
    rewrite = "Lenders have told us they will not extend the term loan, and we expect to default next year."
    assert len(redline(old, rewrite).new) == 1


def test_sentences_keep_abbreviations_and_drop_fragments():
    s = sentences("Risks Related to the U.S. Economy\n\nSales in the U.S. fell 10%. Costs rose. 23\n"
                  "Table of Contents\nWe sell through Acme Inc. and others in many markets.")
    assert s == ["Risks Related to the U.S. Economy", "Sales in the U.S. fell 10%.",
                 "We sell through Acme Inc. and others in many markets."]


# --- extraction ----------------------------------------------------------------------

def test_html_text_skips_hidden_xbrl_header_and_scripts():
    text = html_text(tenk_html(RISKS_2023))
    assert "hidden dei text" not in text and "var x" not in text
    assert "Our revenue depends on a few customers." in text


def test_risk_factors_takes_the_section_body_not_the_table_of_contents():
    rf = risk_factors(html_text(tenk_html(RISKS_2023)))
    assert rf.startswith("Our revenue depends on a few customers.")
    assert rf.endswith("could delay our shipments.")
    assert "Unresolved" not in rf and "None." not in rf


def test_risk_factors_missing_returns_none():
    assert risk_factors("PART I\nItem 1. Business\nWe make things.\nItem 2. Properties\nOne plant.") is None


# --- fetch ---------------------------------------------------------------------------

class FakeSec:
    def __init__(self, docs: dict[str, bytes]):
        self.docs, self.calls = docs, []

    def get(self, url: str) -> bytes:
        self.calls.append(url)
        return self.docs[url]


def submissions(cik: int, filings: list[tuple[str, str, str, str, str]]) -> bytes:
    """filings: (form, accn, filed, report_date, primary document)."""
    cols = list(zip(*filings))
    return json.dumps({"cik": str(cik), "filings": {"recent": {
        "form": cols[0], "accessionNumber": cols[1], "filingDate": cols[2], "reportDate": cols[3],
        "primaryDocument": cols[4]}}}).encode()


SUBS = f"https://data.sec.gov/submissions/CIK{CIK:010d}.json"


def doc_url(accn: str, name: str) -> str:
    return f"https://www.sec.gov/Archives/edgar/data/{CIK}/{accn.replace('-', '')}/{name}"


def fake_sec() -> FakeSec:
    filings = [("10-K", "0000001234-24-000010", "2024-03-01", "2023-12-31", "k2023.htm"),
               ("10-Q", "0000001234-23-000020", "2023-11-01", "2023-09-30", "q3.htm"),
               ("10-K", "0000001234-23-000010", "2023-03-01", "2022-12-31", "k2022.htm"),
               ("10-K", "0000001234-22-000010", "2022-03-01", "2021-12-31", "k2021.htm")]
    return FakeSec({SUBS: submissions(CIK, filings),
                    doc_url("0000001234-24-000010", "k2023.htm"): tenk_html(RISKS_2023),
                    doc_url("0000001234-23-000010", "k2022.htm"): tenk_html(RISKS_2023.replace("31%", "28%")),
                    doc_url("0000001234-22-000010", "k2021.htm"): b"<html><body><p>No risk section.</p></body></html>"})


def test_fetch_reads_only_10ks_filed_by_as_of_and_never_twice():
    con, sec = connect(":memory:"), fake_sec()
    got = fetch_sections(con, sec, [CIK], date(2023, 12, 31))
    assert got == {"ok": 1, "not_found": 1}
    assert doc_url("0000001234-24-000010", "k2023.htm") not in sec.calls           # filed after as_of
    rows = con.execute("SELECT accn, form, filed, report_date, status FROM filing_sections ORDER BY filed").fetchall()
    assert rows == [("0000001234-22-000010", "10-K", date(2022, 3, 1), date(2021, 12, 31), "not_found"),
                    ("0000001234-23-000010", "10-K", date(2023, 3, 1), date(2022, 12, 31), "ok")]
    sec.calls.clear()
    assert fetch_sections(con, sec, [CIK], date(2023, 12, 31)) == {}
    assert sec.calls == [SUBS]                                                       # index only, no documents


def test_redline_compares_the_latest_two_10ks_known_on_as_of():
    con = connect(":memory:")
    fetch_sections(con, fake_sec(), [CIK], date(2023, 12, 31))
    fetch_sections(con, fake_sec(), [CIK], date(2024, 6, 30))
    r = risk_factor_redline(con, [CIK], date(2024, 6, 30))[CIK]
    assert r["status"] == "ok" and r["new"] == [] and r["total"] == 4
    assert (r["accn"], r["prior_accn"]) == ("0000001234-24-000010", "0000001234-23-000010")
    early = risk_factor_redline(con, [CIK], date(2023, 6, 30))[CIK]                 # prior 10-K has no section
    assert early["status"] == "no_prior_section" and early["accn"] == "0000001234-23-000010"
    assert risk_factor_redline(con, [CIK], date(2022, 1, 1)) == {}


# --- forensics from facts ------------------------------------------------------------

def fy(v, start="2023-01-01", end="2023-12-31", filed="2024-02-15", accn="k"):
    return [fact(start, end, v, filed, accn)]


def due(v, end="2023-12-31", filed="2024-02-15", accn="k"):
    return [fact(None, end, v, filed, accn)]


@pytest.fixture
def fcon():
    c = connect(":memory:")
    tags = cheap_company()
    tags |= {
        (GAAP, "PaymentsForRepurchaseOfCommonStock", "USD"): fy(600_000),
        (GAAP, "PaymentsToAcquireBusinessesNetOfCashAcquired", "USD"): fy(2_000_000),
        (GAAP, "GoodwillImpairmentLoss", "USD"): fy(900_000, "2022-01-01", "2022-12-31", "2023-02-15", "k22"),
        (GAAP, "AssetImpairmentCharges", "USD"): fy(700_000),
        (GAAP, "LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths", "USD"): due(4_000_000),
        (GAAP, "LongTermDebtMaturitiesRepaymentsOfPrincipalInYearTwo", "USD"): due(3_000_000),
        (GAAP, "LongTermDebtMaturitiesRepaymentsOfPrincipalInYearThree", "USD"): due(9_000_000, "2022-12-31", "2023-02-15", "k22"),
    }
    tags[(GAAP, "NetCashProvidedByUsedInOperatingActivities", "USD")] += fy(2_000_000, "2022-01-01", "2022-12-31",
                                                                            "2023-02-15", "k22")
    add_company(c, CIK, "ACME", tags)
    return c


def test_forensics_reads_the_latest_fiscal_year_only(fcon):
    f = forensics(fcon, [CIK], AS_OF)[CIK]
    assert f["fy_end"] == date(2023, 12, 31)
    assert (f["buybacks"], f["acquisitions"], f["asset_impairment"]) == (600_000, 2_000_000, 700_000)
    assert f["goodwill_impairment"] is None                       # FY2022's impairment is not this year's
    assert f["debt_due"] == [4_000_000, 3_000_000, None, None, None, None]   # FY2022 schedule ignored
    assert "k" in f["accns"] and "k22" not in f["accns"]


def test_forensics_is_point_in_time(fcon):
    f = forensics(fcon, [CIK], date(2023, 6, 30))[CIK]           # FY2023 10-K not filed yet
    assert f["fy_end"] == date(2022, 12, 31) and f["goodwill_impairment"] == 900_000
    assert f["debt_due"][2] == 9_000_000 and f["buybacks"] is None


def test_forensics_flags(fcon):
    f = forensics(fcon, [CIK], AS_OF)[CIK]
    a = assess(f, {"mcap": 12_000_000, "cash_like": 6_000_000})
    assert a["buyback_yield"] == pytest.approx(0.05)
    assert a["flags"] == ["debt_wall", "acquisitive", "impairment"]     # 7M due in 2y > 6M cash; 2M >= 10%; 0.7M >= 5%
    assert assess(f, {"mcap": 100_000_000, "cash_like": 50_000_000})["flags"] == []


def test_stale_fiscal_year_is_not_shown(fcon):
    assert forensics(fcon, [CIK], date(2025, 9, 1))[CIK]["stale"] is True


def test_html_source_line_breaks_are_spaces_not_new_lines():
    assert html_text(b"<p>Our debt\n   is large.</p><p>Second.</p>") == "Our debt is large.\nSecond."


# --- vault ---------------------------------------------------------------------------

def test_company_note_shows_the_redline_and_forensics_and_resync_writes_nothing(fcon, tmp_path):
    from src.obsidian.sync import sync_vault
    from tests.test_m4_screen import add_buy
    from tests.test_m6_vault import fm
    add_buy(fcon, CIK, "0001234-24-000001")
    new = "A cyberattack on our order systems could stop sales for weeks and expose customer data."
    for accn, filed, text in [("0001234-23-000010", date(2023, 3, 1), RISKS_2023),
                              ("0001234-24-000010", date(2024, 3, 1), RISKS_2023 + "\n" + new)]:
        fcon.execute("INSERT INTO filing_sections VALUES (?, ?, '10-K', ?, NULL, 'risk_factors', 'ok', ?, 'u', now(), 2)",
                     [CIK, accn, filed, text])
    sync_vault(fcon, tmp_path, AS_OF)
    note = tmp_path / "Companies" / "ACME.md"
    text = note.read_text()
    assert f"- {new}" in text and "**1 new** of 5 sentences, 0 removed" in text
    assert "[[0001234-24-000010]]" in text and "[[0001234-23-000010]]" in text
    assert "Check by hand: debt_wall" in text and "| Buybacks | $600k" in text
    assert fm(note)["rf_new_sentences"] == 1 and fm(note)["forensic_flags"] == ["debt_wall", "acquisitive", "impairment"]
    tenk = fm(tmp_path / "Filings" / "0001234-24-000010.md")
    assert (tenk["form"], tenk["filed"]) == ("10-K", date(2024, 3, 1))
    assert not sum(sync_vault(fcon, tmp_path, AS_OF).written.values())


def test_a_sentence_broken_across_lines_is_one_sentence():
    whole = ("These payment delays have occurred in the past and can deprive us of working capital until the "
             "matter is resolved, which could hinder our ability to grow.")
    broken = ("These payment delays have occurred in the past and can deprive us of working capital until the\n"
              "matter is resolved,\nwhich could hinder our ability to grow.")
    assert sentences(broken) == [whole]
    assert redline(whole, broken).new == [] and redline(broken, whole).removed == []
    assert sentences("Risks Related to Our Debt\nWe have a lot of debt today.") == [
        "Risks Related to Our Debt", "We have a lot of debt today."]


def test_page_breaks_inside_a_sentence_are_dropped():
    broken = ("Delays can deprive us of working capital until the matter is resolved,\n18\nTable of Contents\n"
              "which could hinder our ability to grow.\n- 19 -\nPage 20\nThe school could repay funds.")
    assert sentences(broken) == ["Delays can deprive us of working capital until the matter is resolved, "
                                 "which could hinder our ability to grow.", "The school could repay funds."]


def test_an_empty_risk_section_says_so(fcon, tmp_path):
    from src.obsidian.sync import sync_vault
    for accn, filed in [("0001234-23-000010", date(2023, 3, 1)), ("0001234-24-000010", date(2024, 3, 1))]:
        fcon.execute("INSERT INTO filing_sections VALUES (?, ?, '10-K', ?, NULL, 'risk_factors', 'ok', "
                     "'Not applicable.', 'u', now(), 2)", [CIK, accn, filed])
    from tests.test_m4_screen import add_buy
    add_buy(fcon, CIK, "0001234-24-000001")
    sync_vault(fcon, tmp_path, AS_OF)
    assert "lists no risk factors" in (tmp_path / "Companies" / "ACME.md").read_text()


def test_a_new_sentence_repeated_in_the_summary_is_listed_once():
    new = "Our chief executive officer has taken a leave of absence from the company."
    r = redline(RISKS_2023, f"•{new}\n{RISKS_2023}\n{new}")
    assert r.new == [f"•{new}"] and r.total == 6


# --- tone (Loughran-McDonald word lists) ----------------------------------------------

LM_HEADER = ("Word,Seq_num,Word Count,Word Proportion,Average Proportion,Std Dev,Doc Count,Negative,Positive,"
             "Uncertainty,Litigious,Strong_Modal,Weak_Modal,Constraining,Complexity,Syllables,Source")


@pytest.fixture
def lm(tmp_path):
    rows = [("LOSS", 2009, 0, 0, 0), ("ADVERSE", 2009, 0, 0, 0), ("LITIGATION", 0, 0, 2009, 0),
            ("MAY", 0, 2009, 0, 0), ("OLDWORD", -2020, 0, 0, 0), ("GAIN", 0, 0, 0, 2009)]
    lines = [LM_HEADER] + [f"{w},1,1,0,0,0,1,{neg},{pos},{unc},{lit},0,0,0,0,1,12of12inf"
                           for w, neg, unc, lit, pos in rows]
    p = tmp_path / "lm.csv"
    p.write_text("\n".join(lines) + "\n")
    return p


def test_word_lists_keep_current_words_only(lm):
    from src.tone import load_lists
    lists = load_lists(lm)
    assert lists == {"negative": {"LOSS", "ADVERSE"}, "litigious": {"LITIGATION"}, "uncertainty": {"MAY"}}
    assert load_lists(lm.with_name("missing.csv")) is None


def test_tone_is_the_share_of_words_on_each_list(lm):
    from src.tone import load_lists, tone
    t = tone("We may face litigation and a loss.", load_lists(lm))
    assert t == {"negative": pytest.approx(1 / 7), "litigious": pytest.approx(1 / 7),
                 "uncertainty": pytest.approx(1 / 7)}
    assert tone("", load_lists(lm)) == {"negative": None, "litigious": None, "uncertainty": None}


def test_redline_carries_tone_of_both_years(lm):
    from src.tone import load_lists
    con = connect(":memory:")
    for accn, filed, text in [("a1", date(2023, 3, 1), "Our results may suffer a loss next year."),
                              ("a2", date(2024, 3, 1), "Our results may suffer an adverse loss and litigation.")]:
        con.execute("INSERT INTO filing_sections VALUES (?, ?, '10-K', ?, NULL, 'risk_factors', 'ok', ?, 'u', now(), 2)",
                    [CIK, accn, filed, text])
    r = risk_factor_redline(con, [CIK], AS_OF, load_lists(lm))[CIK]
    assert r["tone"]["negative"] == (pytest.approx(2 / 9), pytest.approx(1 / 8))
    assert r["tone"]["litigious"] == (pytest.approx(1 / 9), 0.0)
    assert "tone" not in risk_factor_redline(con, [CIK], AS_OF)[CIK]


def test_note_shows_tone_or_says_the_lists_are_missing(fcon, tmp_path, lm, monkeypatch):
    from src import config
    from src.obsidian.sync import sync_vault
    from tests.test_m4_screen import add_buy
    from tests.test_m6_vault import fm
    add_buy(fcon, CIK, "0001234-24-000001")
    for accn, filed, text in [("0001234-23-000010", date(2023, 3, 1), RISKS_2023),
                              ("0001234-24-000010", date(2024, 3, 1), RISKS_2023 + "\nWe may face a loss.")]:
        fcon.execute("INSERT INTO filing_sections VALUES (?, ?, '10-K', ?, NULL, 'risk_factors', 'ok', ?, 'u', now(), 2)",
                     [CIK, accn, filed, text])
    monkeypatch.setattr(config, "LM_DICT", lm.with_name("missing.csv"))
    sync_vault(fcon, tmp_path / "v1", AS_OF)
    assert "Tone: word lists not installed" in (tmp_path / "v1" / "Companies" / "ACME.md").read_text()
    monkeypatch.setattr(config, "LM_DICT", lm)
    sync_vault(fcon, tmp_path / "v2", AS_OF)
    note = tmp_path / "v2" / "Companies" / "ACME.md"
    assert "| Negative | 3.28% | 1.79% | +1.49 |" in note.read_text()
    assert fm(note)["tone_negative_change"] == pytest.approx(2 / 61 - 1 / 56, abs=1e-4)


# --- review M7 round 1 (Codex C1, C2) --------------------------------------------------

def test_hidden_void_element_does_not_hide_following_risks():                       # C1
    raw = (b'<html><body><img style="display:none" src="pixel">'
           b'<h2>Item 1A. Risk Factors</h2><p>We face serious operational risks.</p>'
           b'<h2>Item 1B.</h2></body></html>')
    assert "We face serious operational risks." in risk_factors(html_text(raw))
    assert html_text(b'<p>a b</p><br style="display:none"><p>c d</p>') == "a b\nc d"


def test_sections_cut_by_an_older_parser_are_fetched_again_once():                  # C1, cached rows
    con, sec = connect(":memory:"), fake_sec()
    fetch_sections(con, sec, [CIK], date(2024, 6, 30))
    # A row cut by the parser before the fix: not_found, no parser version.
    con.execute("UPDATE filing_sections SET status = 'not_found', text = NULL, parser = NULL "
                "WHERE accn = '0000001234-24-000010'")
    sec.calls.clear()
    assert fetch_sections(con, sec, [CIK], date(2024, 6, 30)) == {"ok": 1}
    assert sec.calls == [SUBS, doc_url("0000001234-24-000010", "k2023.htm")]
    assert con.execute("SELECT status, parser FROM filing_sections WHERE accn = '0000001234-24-000010'"
                       ).fetchall() == [("ok", PARSER)]
    assert con.execute("SELECT count(*) FROM filing_sections").fetchall() == [(2,)]
    sec.calls.clear()
    assert fetch_sections(con, sec, [CIK], date(2024, 6, 30)) == {} and sec.calls == [SUBS]


def test_unknown_cash_does_not_claim_debt_exceeds_cash():                            # C2
    f = {"stale": False, "debt_due": [100, None, None, None, None, None],
         "goodwill_impairment": 0, "asset_impairment": 0, "acquisitions": 0, "buybacks": None}
    r = assess(f, {"mcap": 1000, "cash_like": None})
    assert "debt_wall" not in r["flags"] and r["unknown"] == ["debt_wall"]


def test_a_missing_maturity_bucket_makes_the_debt_wall_unknown_unless_known_debt_suffices():  # C2
    f = {"stale": False, "debt_due": [100, None, None, None, None, None],
         "goodwill_impairment": 0, "asset_impairment": 0, "acquisitions": 0, "buybacks": None}
    assert assess(f, {"mcap": 1000, "cash_like": 150})["unknown"] == ["debt_wall"]      # year 2 could be 60
    r = assess(f, {"mcap": 1000, "cash_like": 50})                                      # 100 alone exceeds 50
    assert r["flags"] == ["debt_wall"] and r["unknown"] == []
    f["debt_due"][1] = 0
    r = assess(f, {"mcap": 1000, "cash_like": 150})
    assert r["flags"] == [] and r["unknown"] == [] and r["due_soon"] == 100


def test_note_says_when_the_debt_wall_cannot_be_checked(fcon, tmp_path):            # C2, note
    from src.obsidian.sync import sync_vault
    from tests.test_m4_screen import add_buy
    from tests.test_m6_vault import fm
    add_buy(fcon, CIK, "0001234-24-000001")
    fcon.execute("DELETE FROM xbrl_facts WHERE tag = 'LongTermDebtMaturitiesRepaymentsOfPrincipalInYearTwo'")
    sync_vault(fcon, tmp_path, AS_OF)
    note = tmp_path / "Companies" / "ACME.md"
    assert "against cash: unknown" in note.read_text()          # 4M due in year 1 < 6M cash; year 2 missing
    assert fm(note)["forensic_flags"] == ["acquisitive", "impairment"]
    assert fm(note)["forensic_unknown"] == ["debt_wall"]


# --- M13 item 10 fix 11: a missing flow is not checked, never read as 0 -------------------

def _flows(acq=None, goodwill=None, other=None) -> dict:
    return {"stale": False, "debt_due": [0, 0, None, None, None, None], "buybacks": None,
            "acquisitions": acq, "goodwill_impairment": goodwill, "asset_impairment": other}


def test_missing_acquisitions_leave_acquisitive_unknown_not_clear():
    r = assess(_flows(goodwill=0, other=0), {"mcap": 1000, "cash_like": 10})
    assert r["flags"] == [] and r["unknown"] == ["acquisitive"]
    r = assess(_flows(acq=50, goodwill=0, other=0), {"mcap": 1000, "cash_like": 10})
    assert r["flags"] == [] and r["unknown"] == []                      # 5% < 10%: a known clear


@pytest.mark.parametrize("goodwill, other, flags, unknown", [
    (None, None, [], ["impairment"]),
    (10, None, [], ["impairment"]),                                    # the other line could be 5%
    (None, 60, ["impairment"], []),                                    # one line alone is 6%
    (10, 0, [], []),
])
def test_an_impairment_line_missing_leaves_the_check_unknown_unless_another_line_flags(goodwill, other, flags, unknown):
    r = assess(_flows(acq=0, goodwill=goodwill, other=other), {"mcap": 1000, "cash_like": 10})
    assert (r["flags"], r["unknown"]) == (flags, unknown)


def test_the_note_says_which_checks_had_no_tagged_value(fcon, tmp_path):
    from src.obsidian.sync import sync_vault
    from tests.test_m4_screen import add_buy
    from tests.test_m6_vault import fm
    add_buy(fcon, CIK, "0001234-24-000001")
    fcon.execute("DELETE FROM xbrl_facts WHERE tag IN ('PaymentsToAcquireBusinessesNetOfCashAcquired', "
                 "'AssetImpairmentCharges')")
    sync_vault(fcon, tmp_path, AS_OF)
    note = tmp_path / "Companies" / "ACME.md"
    assert fm(note)["forensic_unknown"] == ["acquisitive", "impairment"]
    assert "Not checked (no value tagged for the year): acquisitive, impairment." in note.read_text()


# --- impairment lines beyond AssetImpairmentCharges (after fix 11) ------------------------

def retag_impairment(con, lines: dict[str, float]) -> None:
    """Replace FY2023's AssetImpairmentCharges (700k) with the given us-gaap lines, same filing."""
    for tag, v in lines.items():
        con.execute("INSERT INTO xbrl_facts SELECT * REPLACE (? AS tag, ? AS value) FROM xbrl_facts "
                    "WHERE tag = 'AssetImpairmentCharges'", [tag, v])
    con.execute("DELETE FROM xbrl_facts WHERE tag = 'AssetImpairmentCharges'")


def test_a_long_lived_asset_impairment_is_read_as_an_impairment_line(fcon):
    """Live (10-Ks filed 2025-06 to 2026-12): 740 filers tag ImpairmentOfLongLivedAssetsHeldForUse,
    which was never read: their impairment check was always "not checked"."""
    retag_impairment(fcon, {"ImpairmentOfLongLivedAssetsHeldForUse": 700_000})
    f = forensics(fcon, [CIK], AS_OF)[CIK]
    assert (f["asset_impairment"], f["asset_impairment_tag"]) == (700_000, "ImpairmentOfLongLivedAssetsHeldForUse")
    assert "impairment" in assess(f, {"mcap": 12_000_000, "cash_like": 6_000_000})["flags"]


def test_the_largest_line_is_read_never_the_sum(fcon):
    """Lines overlap (AssetImpairmentCharges can include the long-lived and intangible lines), so
    only the largest one is compared with 5% of market cap."""
    retag_impairment(fcon, {"ImpairmentOfLongLivedAssetsHeldForUse": 300_000,
                            "ImpairmentOfIntangibleAssetsExcludingGoodwill": 400_000})
    f = forensics(fcon, [CIK], AS_OF)[CIK]
    assert (f["asset_impairment"], f["asset_impairment_tag"]) == (400_000, "ImpairmentOfIntangibleAssetsExcludingGoodwill")
    assert "impairment" not in assess(f, {"mcap": 12_000_000, "cash_like": 6_000_000})["flags"]   # 5% is 600k


def test_mixed_lines_are_not_impairment_lines(fcon):
    """Restructuring or gains on sale mixed with impairment overstate it: never read."""
    retag_impairment(fcon, {"RestructuringCostsAndAssetImpairmentCharges": 5_000_000})
    f = forensics(fcon, [CIK], AS_OF)[CIK]
    assert (f["asset_impairment"], f["asset_impairment_tag"]) == (None, None)


def test_the_note_names_the_largest_impairment_line(fcon, tmp_path):
    from src.obsidian.sync import sync_vault
    from tests.test_m4_screen import add_buy
    add_buy(fcon, CIK, "0001234-24-000001")
    retag_impairment(fcon, {"ImpairmentOfLongLivedAssetsHeldForUse": 300_000,
                            "ImpairmentOfIntangibleAssetsExcludingGoodwill": 400_000})
    sync_vault(fcon, tmp_path, AS_OF)
    text = (tmp_path / "Companies" / "ACME.md").read_text()
    assert "| Other impairment, largest line | $400k (ImpairmentOfIntangibleAssetsExcludingGoodwill) |" in text


# --- acquisitions: the cash paid, under any of its three us-gaap tags ---------------------

def retag_acquisitions(con, lines: dict[str, float]) -> None:
    """Replace FY2023's PaymentsToAcquireBusinessesNetOfCashAcquired (2M) with the given lines."""
    for tag, v in lines.items():
        con.execute("INSERT INTO xbrl_facts SELECT * REPLACE (? AS tag, ? AS value) FROM xbrl_facts "
                    "WHERE tag = 'PaymentsToAcquireBusinessesNetOfCashAcquired'", [tag, v])
    con.execute("DELETE FROM xbrl_facts WHERE tag = 'PaymentsToAcquireBusinessesNetOfCashAcquired'")


@pytest.mark.parametrize("tag", ["PaymentsToAcquireBusinessesGross",
                                 "PaymentsToAcquireBusinessesAndInterestInAffiliates"])
def test_acquisitions_are_read_from_the_gross_or_affiliates_line_when_net_is_not_tagged(fcon, tag):
    """Live (10-Ks filed 2025-06 to 2026-12): 130 filers tag only the gross line, 27 only the one
    with affiliates; their acquisitive check was "not checked"."""
    retag_acquisitions(fcon, {tag: 1_500_000})
    f = forensics(fcon, [CIK], AS_OF)[CIK]
    assert f["acquisitions"] == 1_500_000
    assert "acquisitive" in assess(f, {"mcap": 12_000_000, "cash_like": 6_000_000})["flags"]


def test_net_of_cash_acquired_wins_when_a_filing_tags_both(fcon):
    fcon.execute("INSERT INTO xbrl_facts SELECT * REPLACE ('PaymentsToAcquireBusinessesGross' AS tag, 9e6 AS value) "
                 "FROM xbrl_facts WHERE tag = 'PaymentsToAcquireBusinessesNetOfCashAcquired'")
    assert forensics(fcon, [CIK], AS_OF)[CIK]["acquisitions"] == 2_000_000


def test_consideration_transferred_is_not_cash_paid(fcon):
    """BusinessCombinationConsiderationTransferred1 includes shares issued: not read."""
    retag_acquisitions(fcon, {"BusinessCombinationConsiderationTransferred1": 5_000_000})
    assert forensics(fcon, [CIK], AS_OF)[CIK]["acquisitions"] is None


# --- ROADMAP item 12: a ratio to market cap needs a market cap the screen trusts ---------------

@pytest.mark.parametrize("issue", ["implausible_shares", "one_class_shares", "multi_class_unverified",
                                   "stale_shares", "share_jump", "foreign_filer", "priced_security_not_common",
                                   "price_break"])
def test_an_untrusted_market_cap_leaves_the_ratio_checks_unknown(issue):
    # FOXA, 2026-12-04: two counted classes, so the screen fell back to a 2019 count of 1 share; a
    # $68 market cap made every acquisition and impairment line "large".
    r = assess(_flows(acq=50, goodwill=60, other=0), {"mcap": 68, "cash_like": 10, "issues": [issue]})
    assert (r["flags"], r["unknown"]) == ([], ["acquisitive", "impairment"])
    assert r["mcap_untrusted"] == [issue]
    assert r["buyback_yield"] is None and r["acquisitions_to_mcap"] is None


def test_an_untrusted_market_cap_still_checks_the_debt_wall():
    f = _flows(acq=50, goodwill=60, other=0) | {"debt_due": [100, 0, None, None, None, None]}
    r = assess(f, {"mcap": None, "cash_like": 10, "issues": ["missing_shares"]})
    assert (r["flags"], r["unknown"], r["due_soon"]) == (["debt_wall"], ["acquisitive", "impairment"], 100)


@pytest.mark.parametrize("issue", ["stale_price", "price_feed_stale"])
def test_an_old_quote_is_still_a_market_cap_of_the_right_security(issue):
    r = assess(_flows(acq=150, goodwill=0, other=0), {"mcap": 1000, "cash_like": 10, "issues": [issue]})
    assert (r["flags"], r["unknown"], r["mcap_untrusted"]) == (["acquisitive"], [], [])


def test_the_note_says_the_market_cap_is_untrusted_not_that_nothing_was_tagged(fcon, tmp_path):
    from src.obsidian.sync import sync_vault
    from tests.test_m4_screen import add_buy
    from tests.test_m6_vault import fm
    add_buy(fcon, CIK, "0001234-24-000001")
    fcon.execute("UPDATE xbrl_facts SET value = 500 WHERE tag = 'EntityCommonStockSharesOutstanding'")
    sync_vault(fcon, tmp_path, AS_OF)
    note = tmp_path / "Companies" / "ACME.md"
    assert fm(note)["forensic_flags"] == ["debt_wall"]
    assert fm(note)["forensic_unknown"] == ["acquisitive", "impairment"]
    text = note.read_text()
    assert "Not checked (market cap untrusted: implausible_shares): acquisitive, impairment." in text
    assert "no value tagged" not in text
