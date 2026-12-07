"""M12 item 10: going-concern doubt from SEC's Financial Statement and Notes data sets (user,
2026-11-28: "build it with monthly"). Informational only.

Live facts (ROADMAP item 10, measured 2026-11-28):
- One zip per quarter to 2025q3, then one per month. `sub` has one row per XBRL submission
  (`filed`); `txt` one row per non-numeric fact, with whole text blocks (not 2048 bytes).
- A zip appears 3 to 13 days after its month (once 2 months): a 10-K is known from the zip's
  publication, never from `filed`. SEC's Last-Modified dates the bytes; old zips are rebuilt, so
  their Last-Modified is later than the first publication (conservative).
- Only 22% of going-concern 10-Ks use the standard tag: the sentence is read, not the tag.
"""
import io
import zipfile
from datetime import date, datetime, timezone

import pytest

from src.db.schema import connect
from src.ingestion import going_concern as gc
from src.obsidian.sync import sync_vault
from src.obsidian.writer import split_note
from tests.test_failure_modes import CIK
from tests.test_m4_screen import (AS_OF, add_buy, add_company, cheap_company, screen_rows, add_tied,
                                  assert_screen_unchanged, screen_list)

SUB_COLS = ("adsh cik name sic countryba stprba cityba zipba bas1 bas2 baph countryma stprma cityma zipma mas1 "
            "mas2 countryinc stprinc ein former changed afs wksi fye form period fy fp filed accepted prevrpt "
            "detail instance nciks aciks pubfloatusd floatdate floataxis floatmems").split()
TXT_COLS = ("adsh tag version ddate qtrs iprx lang dcml durp datp dimh dimn coreg escaped srclen txtlen "
            "footnote footlen context value").split()

GC_TEXT = ("NOTE 2 GOING CONCERN The Company has incurred recurring losses. These factors raise substantial "
           "doubt about the Company's ability to continue as a going concern. Management plans to raise capital.")
NEUTRAL = "Revenue is recognized when control of the goods transfers to the customer."
BOILER = ("Going Concern Management evaluates whether conditions and events raise substantial doubt about the "
          "Company's ability to continue as a going concern within one year after the date the financial "
          "statements are issued.")


def tenk(adsh, filed, text=None, form="10-K", cik=CIK, tag="SubstantialDoubtAboutGoingConcernTextBlock",
         dimn="0", coreg=""):
    """One submission and, if text is given, one txt fact of it."""
    return {"adsh": adsh, "cik": cik, "form": form, "filed": filed, "text": text, "tag": tag,
            "dimn": dimn, "coreg": coreg}


def make_zip(path, subs):
    sub = ["\t".join(SUB_COLS)]
    txt = ["\t".join(TXT_COLS)]
    for s in subs:
        row = dict.fromkeys(SUB_COLS, "")
        row.update(adsh=s["adsh"], cik=str(s["cik"]), name="ACME CORP", sic="3571", form=s["form"],
                   period=s["filed"].replace("-", "")[:6] + "01", filed=s["filed"].replace("-", ""),
                   accepted=f"{s['filed']} 16:05:00.0")
        sub.append("\t".join(row[c] for c in SUB_COLS))
        if s["text"] is not None:
            t = dict.fromkeys(TXT_COLS, "")
            t.update(adsh=s["adsh"], tag=s["tag"], version="us-gaap/2024", ddate="20240630", qtrs="4",
                     iprx="0", lang="en-US", dcml="32767", durp="0.0", datp="0.0", dimh="0x00000000",
                     dimn=s["dimn"], coreg=s["coreg"], escaped="1", srclen=str(len(s["text"])),
                     txtlen=str(len(s["text"])), footlen="0", context="c-1", value=s["text"])
            txt.append("\t".join(t[c] for c in TXT_COLS))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("sub.tsv", "\n".join(sub) + "\n")
        z.writestr("txt.tsv", "\n".join(txt) + "\n")
        z.writestr("num.tsv", "adsh\ttag\n")
    return path


# Zips covering the 450 days to AS_OF (2024-09-03): quarters 2023q2 to 2024q2, then July and
# August 2024 as monthly files. Each is published (Last-Modified) a week after it closes.
WINDOW = [("2023q2_notes", "2023-07-07"), ("2023q3_notes", "2023-10-06"), ("2023q4_notes", "2024-01-08"),
          ("2024q1_notes", "2024-04-05"), ("2024q2_notes", "2024-07-08"), ("2024_07_notes", "2024-08-07"),
          ("2024_08_notes", "2024-09-02")]


def lm(day, hour=15):
    return datetime.fromisoformat(f"{day}T{hour:02d}:10:02").replace(tzinfo=timezone.utc)


def load_window(con, tmp_path, subs, skip=(), published=None):
    """Load every WINDOW zip (minus `skip`), each with the submissions filed in its period."""
    n = 0
    for name, day in WINDOW:
        if name in skip:
            continue
        lo, hi = gc.file_period(name)
        mine = [s for s in subs if lo <= date.fromisoformat(s["filed"]) <= hi]
        path = make_zip(tmp_path / f"{name}.zip", mine)
        n += gc.load_zip(con, path, name, f"sha-{name}", lm((published or {}).get(name, day)))
    return n


@pytest.fixture
def con():
    c = connect(":memory:")
    add_company(c, CIK, "ACME", cheap_company())
    return c


def row(con, as_of=AS_OF):
    return screen_rows(con, as_of)["ACME"]


# --- classifier (real sentences from 10-Ks, ROADMAP item 10 hand checks) ----------------

@pytest.mark.parametrize("text", [
    "These factors raise substantial doubt about the Company's ability to continue as a going concern.",
    "Accordingly, there is substantial doubt about the Company's ability to continue as a going concern.",
    "As a result, substantial doubt about the Company's ability to continue as a going concern exists.",
    "Management has concluded that substantial doubt about the Companys ability to continue as a going concern "
    "exists and has not been alleviated.",
    "These plans were therefore determined not to be sufficient to overcome the presumption of substantial doubt "
    "about the Companys ability to continue as a going concern within twelve months.",
    "These conditions, among others, give rise to substantial doubt about our ability to continue as a going concern.",
])
def test_doubt_stated_is_gc(text):
    label, sentence = gc.classify([BOILER, text])
    assert label == "gc" and sentence == text


@pytest.mark.parametrize("text", [
    BOILER,
    "If conditions or events raise substantial doubt about an entity's ability to continue as a going concern, "
    "but the substantial doubt is alleviated as a result of management's plans, the entity shall disclose it.",
    "Principal conditions or events that raised substantial doubt about the entity's ability to continue as a "
    "going concern (before consideration of management's plans).",
    "Based on these factors, management concluded that the conditions described above do not raise substantial "
    "doubt about the Companys ability to continue as a going concern.",
    "A failure to raise capital could raise substantial doubt about our ability to continue as a going concern.",
    "Collectively, these factors raised substantial doubt regarding the Companys ability to recover the carrying "
    "value of the investment.",
])
def test_framing_hedges_and_other_doubts_are_not_gc(text):
    assert gc.classify([text])[0] in ("mention", "none")


def test_alleviated_beats_an_earlier_doubt_sentence():
    label, sentence = gc.classify([
        "These conditions raised substantial doubt about the Company's ability to continue as a going concern.",
        "Accordingly, management believes the substantial doubt about the Company's ability to continue as a going "
        "concern has been alleviated."])
    assert label == "alleviated" and sentence.endswith("has been alleviated.")


def test_no_going_concern_text_is_none():
    assert gc.classify(["Revenue is recognized when control transfers."]) == ("none", None)
    assert gc.classify([]) == ("none", None)


def test_a_huge_block_without_full_stops_is_read_in_linear_time():
    import time
    blob = "x " * 1_000_000 + "these factors raise substantial doubt about its ability to continue as a going concern"
    t = time.perf_counter()
    assert gc.classify([blob])[0] == "gc"
    assert time.perf_counter() - t < 2


# --- files and their dates ---------------------------------------------------------

def test_file_period_from_the_name():
    assert gc.file_period("2026_10_notes") == (date(2026, 10, 1), date(2026, 10, 31))
    assert gc.file_period("2024q1_notes") == (date(2024, 1, 1), date(2024, 3, 31))
    assert gc.file_period("2010q3_notes_0") == (date(2010, 7, 1), date(2010, 9, 30))
    with pytest.raises(ValueError):
        gc.file_period("readme")


def test_zip_links_from_the_sec_page():
    html = ('<a href="/files/dera/data/financial-statement-notes-data-sets/2026_10_notes.zip">2026 10</a>'
            '<a href="/files/dera/data/financial-statement-notes-data-sets/2010q1_notes_1.zip">2010 Q1</a>'
            '<a href="/files/aqfsn_1.pdf">readme</a>')
    assert gc.zip_links(html) == [
        ("2010q1_notes_1", "https://www.sec.gov/files/dera/data/financial-statement-notes-data-sets/2010q1_notes_1.zip"),
        ("2026_10_notes", "https://www.sec.gov/files/dera/data/financial-statement-notes-data-sets/2026_10_notes.zip")]


# --- load --------------------------------------------------------------------------

READ = """SELECT g.adsh, g.cik, g.form, g.filed, r.label, r.known_at, r.fsn_file
            FROM going_concern g JOIN going_concern_readings r USING (adsh) ORDER BY g.adsh, r.known_at"""


def test_loads_one_row_per_10k_with_label_sentence_and_known_at(con, tmp_path):
    path = make_zip(tmp_path / "z.zip", [
        tenk("a1", "2024-08-05", GC_TEXT), tenk("a2", "2024-08-06", BOILER, cik=2),
        tenk("a3", "2024-08-07", NEUTRAL, form="10-KT", cik=3, tag="RevenueRecognitionPolicyTextBlock"),
        tenk("q1", "2024-08-08", GC_TEXT, form="10-Q", cik=4),       # not an annual report
        tenk("k1", "2024-08-09", GC_TEXT, form="10-K/A", cik=5)])    # amendments are not read
    assert gc.load_zip(con, path, "2024_08_notes", "sha1", lm("2024-09-04")) == 3
    rows = con.sql(READ).fetchall()
    assert rows == [("a1", CIK, "10-K", date(2024, 8, 5), "gc", date(2024, 9, 4), "2024_08_notes"),
                    ("a2", 2, "10-K", date(2024, 8, 6), "mention", date(2024, 9, 4), "2024_08_notes"),
                    ("a3", 3, "10-KT", date(2024, 8, 7), "none", date(2024, 9, 4), "2024_08_notes")]
    assert con.sql("SELECT sentence FROM going_concern_readings WHERE adsh = 'a1'").fetchall()[0][0] == (
        "These factors raise substantial doubt about the Company's ability to continue as a going concern.")
    assert con.sql("SELECT name, filed_from, filed_through, sha256, known_date, tenk FROM fsn_files").fetchall() == [
        ("2024_08_notes", date(2024, 8, 1), date(2024, 8, 31), "sha1", date(2024, 9, 4), 3)]


def test_only_the_consolidated_entity_without_dimensions_counts(con, tmp_path):
    # Review C4: no readable consolidated text block is no reading, not a "no doubt".
    path = make_zip(tmp_path / "z.zip", [tenk("a1", "2024-08-05", GC_TEXT, dimn="1"),
                                         tenk("a2", "2024-08-05", GC_TEXT, cik=2, coreg="SubsidiaryMember"),
                                         tenk("a3", "2024-08-05", None, cik=3),
                                         tenk("a4", "2024-08-05", NEUTRAL, cik=4, tag="RevenueRecognitionPolicyTextBlock")])
    gc.load_zip(con, path, "2024_08_notes", "sha1", lm("2024-09-04"))
    assert con.sql("SELECT adsh, label FROM going_concern_readings ORDER BY adsh").fetchall() == [
        ("a1", "unreadable"), ("a2", "unreadable"), ("a3", "unreadable"), ("a4", "none")]


def test_replay_inserts_nothing_and_a_republished_file_keeps_the_first_known_date(con, tmp_path):
    path = make_zip(tmp_path / "z.zip", [tenk("a1", "2024-08-05", GC_TEXT)])
    assert gc.load_zip(con, path, "2024_08_notes", "sha1", lm("2024-09-04")) == 1
    assert gc.load_zip(con, path, "2024_08_notes", "sha1", lm("2024-09-04")) == 0
    # SEC rebuilds the zip later: same 10-K, new bytes. It was public from the first date.
    path2 = make_zip(tmp_path / "z2.zip", [tenk("a1", "2024-08-05", GC_TEXT), tenk("a2", "2024-08-20", None, cik=2)])
    assert gc.load_zip(con, path2, "2024_08_notes", "sha2", lm("2025-03-01")) == 1
    assert con.sql("SELECT adsh, min(known_at) FROM going_concern_readings GROUP BY 1 ORDER BY 1").fetchall() == [
        ("a1", date(2024, 9, 4)), ("a2", date(2025, 3, 1))]
    assert con.sql("SELECT sha256, known_date FROM fsn_files").fetchall() == [("sha2", date(2024, 9, 4))]


def test_without_last_modified_the_load_day_dates_the_file(con, tmp_path):
    path = make_zip(tmp_path / "z.zip", [tenk("a1", "2024-08-05", GC_TEXT)])
    gc.load_zip(con, path, "2024_08_notes", "sha1", None, today=date(2026, 11, 28))
    assert con.sql("SELECT known_at FROM going_concern_readings").fetchall()[0][0] == date(2026, 11, 28)


def test_known_at_is_never_before_the_filing(con, tmp_path):
    path = make_zip(tmp_path / "z.zip", [tenk("a1", "2024-08-30", GC_TEXT)])
    gc.load_zip(con, path, "2024_08_notes", "sha1", lm("2024-08-20"))
    assert con.sql("SELECT known_at FROM going_concern_readings").fetchall()[0][0] == date(2024, 8, 30)


# --- ingest: listing, conditional GET, raw file removed ----------------------------------

class FakeClient:
    def __init__(self, tmp_path, files):
        self.files, self.calls = files, []          # name -> (zip bytes, Last-Modified string)
        self.page = "".join(f'<a href="/files/dera/data/financial-statement-notes-data-sets/{n}.zip">x</a>'
                            for n in files).encode()

    def get(self, url):
        self.calls.append(("get", url))
        return self.page

    def download(self, url, dest, force=False):
        import hashlib
        name = url.rsplit("/", 1)[1][:-4]
        self.calls.append(("download", name))
        data, last_modified = self.files[name]
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return {"changed": True, "path": str(dest), "sha256": hashlib.sha256(data).hexdigest(),
                "last_modified": last_modified, "bytes": len(data)}


def zbytes(tmp_path, name, subs):
    return make_zip(tmp_path / f"src-{name}.zip", subs).read_bytes()


def test_ingest_loads_new_files_rechecks_only_the_newest_two_and_deletes_raw(con, tmp_path):
    files = {n: (zbytes(tmp_path, n, []), "Wed, 04 Sep 2024 15:10:02 GMT")
             for n in ("2024q1_notes", "2024q2_notes", "2024_07_notes", "2024_08_notes")}
    client = FakeClient(tmp_path, files)
    s = gc.ingest(con, client, tmp_path / "raw", log=lambda *a: None)
    assert (s.loaded, s.skipped) == (4, 0)
    assert not list((tmp_path / "raw").glob("*.zip"))
    client.calls.clear()
    s = gc.ingest(con, client, tmp_path / "raw", log=lambda *a: None)
    assert (s.loaded, s.skipped) == (0, 4)
    assert [c for c in client.calls if c[0] == "download"] == [("download", "2024_07_notes"), ("download", "2024_08_notes")]


def test_ingest_limit(con, tmp_path):
    files = {n: (zbytes(tmp_path, n, []), None) for n in ("2024q1_notes", "2024q2_notes", "2024_07_notes")}
    s = gc.ingest(con, FakeClient(tmp_path, files), tmp_path / "raw", limit=1, log=lambda *a: None)
    assert s.loaded == 1
    assert con.sql("SELECT name FROM fsn_files").fetchall() == [("2024q1_notes",)]


# --- screen ------------------------------------------------------------------------

def test_nothing_loaded_is_unknown(con):
    r = row(con)
    assert (r["going_concern"], r["gc_label"], r["fsn_through"]) == (None, None, None)
    assert "going_concern" not in r["signals"]


def test_a_going_concern_10k_is_a_signal_with_its_sentence(con, tmp_path):
    load_window(con, tmp_path, [tenk("old", "2023-09-01", None), tenk("a1", "2024-03-01", GC_TEXT)])
    r = row(con)
    assert r["going_concern"] is True and "going_concern" in r["signals"]
    assert (r["gc_label"], r["gc_10k_filed"], r["gc_10k_accn"], r["fsn_through"]) == (
        "gc", date(2024, 3, 1), "a1", date(2024, 8, 31))
    assert r["gc_sentence"].startswith("These factors raise substantial doubt")


def test_the_latest_10k_decides(con, tmp_path):
    load_window(con, tmp_path, [tenk("a0", "2023-08-01", GC_TEXT), tenk("a1", "2024-07-15", BOILER)])
    r = row(con)
    assert (r["going_concern"], r["gc_label"], r["gc_10k_accn"]) == (False, "mention", "a1")
    assert "going_concern" not in r["signals"]


def test_a_10k_published_after_as_of_is_never_read(con, tmp_path):
    # The August file is published 2024-09-04, the day after AS_OF: its 10-K is not known yet.
    load_window(con, tmp_path, [neutral("a0", "2023-08-01"), tenk("a1", "2024-08-20", GC_TEXT)],
                published={"2024_08_notes": "2024-09-04"})
    # a1 was filed on EDGAR by AS_OF, so a0's reading no longer stands (fix 10): unknown, not False.
    r = row(con)
    assert (r["going_concern"], r["gc_10k_accn"], r["fsn_through"], r["gc_newer_10k_filed"]) == (
        None, "a0", date(2024, 7, 31), date(2024, 8, 20))
    assert row(con, date(2024, 9, 4))["going_concern"] is True


def test_a_missing_month_in_the_window_is_unknown(con, tmp_path):
    load_window(con, tmp_path, [tenk("a1", "2024-03-01", None)], skip=("2023q4_notes",))
    r = row(con)
    assert (r["going_concern"], r["gc_label"], r["fsn_through"]) == (None, None, None)


def test_no_10k_in_the_window_is_no_reading(con, tmp_path):
    load_window(con, tmp_path, [tenk("old", "2023-05-01", GC_TEXT)])      # 2023q2, more than 450 days back
    r = row(con)
    assert (r["going_concern"], r["gc_label"], r["fsn_through"]) == (None, None, date(2024, 8, 31))


def test_going_concern_never_changes_status_rank_or_shortlist(tmp_path):
    def build(with_gc):
        c = connect(":memory:")
        add_company(c, CIK, "ACME", cheap_company())
        add_buy(c, CIK, "b1")
        add_tied(c)
        if with_gc:
            load_window(c, tmp_path, [tenk("a1", "2024-03-01", GC_TEXT)])
        return screen_list(c, lambda r: (r["status"], r["failed_filters"], r["issues"], r["flags"],
                    [x for x in r["signals"] if x != "going_concern"]))
    assert_screen_unchanged(build)


# --- vault --------------------------------------------------------------------------

def test_company_note_dashboard_and_source_note_show_going_concern(con, tmp_path):
    add_buy(con, CIK, "b1")
    load_window(con, tmp_path, [tenk("0001-24-000001", "2024-03-01", GC_TEXT)])
    vault = tmp_path / "vault"
    sync_vault(con, vault, AS_OF)
    note = (vault / "Companies" / "ACME.md").read_text()
    meta = dict(split_note(note)[0])
    assert meta["going_concern"] is True and "going_concern" in meta["signals"]
    assert ("The 10-K filed 2024-03-01 says substantial doubt exists about the company's ability to continue as a "
            "going concern: \"These factors raise substantial doubt about the Company's ability to continue as a "
            "going concern.\"") in note
    assert "SEC's text covers 10-Ks filed through 2024-08-31; a later 10-K is not read yet." in note
    assert "10-K going-concern text filed 2024-03-01" in (vault / "Dashboard.md").read_text()
    source = (vault / "Sources" / "SEC Financial Statement and Notes data sets.md").read_text()
    assert "Last-Modified" in source and "substantial doubt" in source
    assert sum(sync_vault(con, vault, AS_OF).written.values()) == 0


def test_the_note_says_unknown_none_or_no_reading(con, tmp_path):
    add_buy(con, CIK, "b1")
    sync_vault(con, tmp_path / "v1", AS_OF)
    n1 = (tmp_path / "v1" / "Companies" / "ACME.md").read_text()
    assert ("Going-concern reading unknown: SEC's Financial Statement and Notes text is not loaded for every month "
            "of the 450 days to 2024-09-03.") in n1
    assert dict(split_note(n1)[0])["going_concern"] is None
    load_window(con, tmp_path, [tenk("a1", "2024-07-15", BOILER)])
    sync_vault(con, tmp_path / "v2", AS_OF)
    assert ("The 10-K filed 2024-07-15 does not state that substantial doubt exists about the company's ability "
            "to continue as a going concern.") in (tmp_path / "v2" / "Companies" / "ACME.md").read_text()


def test_cli_ingest_fsn_is_manual_and_passes_its_options(monkeypatch, tmp_path):
    from src import cli, config
    seen = {}
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(cli, "_client", lambda: "client")
    monkeypatch.setattr(gc, "ingest", lambda con, client, raw, limit=None, keep_raw=False, log=print:
                        seen.update(client=client, raw=raw, limit=limit, keep_raw=keep_raw) or gc.IngestStats(2, 5, 7))
    args = cli.build_parser().parse_args(["ingest", "fsn", "--limit", "3", "--keep-raw"])
    cli.ingest_fsn(None, args)
    assert seen == {"client": "client", "raw": tmp_path / "raw" / "fsn", "limit": 3, "keep_raw": True}
    assert cli.ingest_fsn not in cli.INGEST_JOBS["all"]


# --- review round 1 (Codex, reviews/M12-10-going-concern.md) ---------------------------

def neutral(adsh, filed, cik=CIK):
    return tenk(adsh, filed, NEUTRAL, cik=cik, tag="RevenueRecognitionPolicyTextBlock")


def republish(con, tmp_path, subs, sha, day, name="2024_08_notes"):
    return gc.load_zip(con, make_zip(tmp_path / f"{sha}.zip", subs), name, sha, lm(day))


def test_c1_a_changed_reading_counts_only_from_its_own_publication(con, tmp_path):
    load_window(con, tmp_path, [neutral("a1", "2024-08-20")])            # August zip public 2024-09-02
    republish(con, tmp_path, [tenk("a1", "2024-08-20", GC_TEXT)], "sha-b", "2024-10-04")
    assert (row(con)["going_concern"], row(con)["gc_label"]) == (False, "none")
    assert row(con, date(2024, 10, 3))["going_concern"] is False
    assert row(con, date(2024, 10, 4))["going_concern"] is True
    republish(con, tmp_path, [neutral("a1", "2024-08-20")], "sha-c", "2024-11-05")   # reverted
    assert row(con, date(2024, 10, 20))["going_concern"] is True
    assert row(con, date(2024, 11, 5))["going_concern"] is False


def test_c1_reverse_load_order_gives_the_same_readings(con, tmp_path):
    republish(con, tmp_path, [tenk("a1", "2024-08-20", GC_TEXT)], "sha-b", "2024-10-04")
    load_window(con, tmp_path, [neutral("a1", "2024-08-20")])
    assert row(con)["going_concern"] is False
    assert row(con, date(2024, 10, 4))["going_concern"] is True


def test_c1_a_same_reading_republished_keeps_its_first_date(con, tmp_path):
    load_window(con, tmp_path, [tenk("a1", "2024-08-20", GC_TEXT)])
    republish(con, tmp_path, [tenk("a1", "2024-08-20", GC_TEXT)], "sha-b", "2024-10-04")
    assert row(con)["going_concern"] is True


class ConditionalClient(FakeClient):
    """Keeps validators beside the zip, as SecClient does: a non-forced request for the bytes
    the validators describe answers 304."""
    def download(self, url, dest, force=False):
        import hashlib, json
        name = url.rsplit("/", 1)[1][:-4]
        data, last_modified = self.files[name]
        sha = hashlib.sha256(data).hexdigest()
        meta = dest.with_name(dest.name + ".meta.json")
        if not force and meta.exists() and json.loads(meta.read_text())["sha256"] == sha:
            self.calls.append(("304", name))
            return {"changed": False, "path": None, "sha256": sha, "last_modified": last_modified}
        self.calls.append(("download", name))
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        meta.write_text(json.dumps({"sha256": sha}))
        return {"changed": True, "path": str(dest), "sha256": sha, "last_modified": last_modified, "bytes": len(data)}


def test_c2_a_failed_refresh_is_applied_on_retry_despite_a_304(con, tmp_path, monkeypatch):
    import hashlib
    raw = tmp_path / "raw"
    a = zbytes(tmp_path, "a", [tenk("a1", "2024-08-05", None)])
    b = zbytes(tmp_path, "b", [tenk("a1", "2024-08-05", None), tenk("a2", "2024-08-06", GC_TEXT, cik=2)])
    client = ConditionalClient(tmp_path, {"2024_08_notes": (a, "Wed, 04 Sep 2024 15:10:02 GMT")})
    gc.ingest(con, client, raw, log=lambda *x: None)
    client.files["2024_08_notes"] = (b, "Fri, 04 Oct 2024 15:10:02 GMT")
    real = gc.load_zip
    monkeypatch.setattr(gc, "load_zip", lambda *a, **k: (_ for _ in ()).throw(OSError("disk")))
    with pytest.raises(OSError):
        gc.ingest(con, client, raw, log=lambda *x: None)
    monkeypatch.setattr(gc, "load_zip", real)
    gc.ingest(con, client, raw, log=lambda *x: None)
    assert con.sql("SELECT sha256 FROM fsn_files").fetchall() == [(hashlib.sha256(b).hexdigest(),)]
    assert con.sql("SELECT count(*) FROM going_concern").fetchall() == [(2,)]


def test_c2_a_304_whose_bytes_never_committed_fetches_them_again(con, tmp_path):
    import hashlib, json
    raw = tmp_path / "raw"
    a = zbytes(tmp_path, "a", [tenk("a1", "2024-08-05", None)])
    b = zbytes(tmp_path, "b", [tenk("a1", "2024-08-05", None), tenk("a2", "2024-08-06", GC_TEXT, cik=2)])
    client = ConditionalClient(tmp_path, {"2024_08_notes": (a, "Wed, 04 Sep 2024 15:10:02 GMT")})
    gc.ingest(con, client, raw, log=lambda *x: None)
    # A run died between download and commit: B's validators were left, its rows never loaded.
    client.files["2024_08_notes"] = (b, "Fri, 04 Oct 2024 15:10:02 GMT")
    (raw / "2024_08_notes.zip.meta.json").write_text(json.dumps({"sha256": hashlib.sha256(b).hexdigest()}))
    gc.ingest(con, client, raw, log=lambda *x: None)
    assert con.sql("SELECT sha256 FROM fsn_files").fetchall() == [(hashlib.sha256(b).hexdigest(),)]
    assert ("download", "2024_08_notes") in client.calls


IG_WARN = "These conditions raise substantial doubt about the Company's ability to continue as a going concern."
IG_SUB = [  # InterGroup 0001493152-25-016154: the doubt is about its subsidiary Portsmouth
    "These subsidiary-level factors raised substantial doubt about Portsmouths ability to continue as a going "
    "concern at that time.",
    "Management evaluated Portsmouths ability to continue as a going concern for the twelve months following "
    "issuance and concluded that the conditions and events that initially raised substantial doubt have been "
    "alleviated and that substantial doubt does not exist for Portsmouth as of issuance under ASC 205-40."]
PCT = [  # PureCycle 0000950170-25-028422: the issuer's own doubt, alleviated by its plans
    "The conditions described above raise substantial doubt regarding PCTs ability to continue as a going concern "
    "for a period of at least one year from the date of issuance of the consolidated financial statements.",
    "After considering managements plans to mitigate these conditions, including operational progress and "
    "re-marketing of the Bonds, PCT believes this substantial doubt has been alleviated and it has sufficient "
    "liquidity to continue as a going concern for the next twelve months."]


def test_c3_did_alleviate_and_did_not_alleviate():
    yes = "Management did alleviate substantial doubt about our ability to continue as a going concern."
    no = "Management did not alleviate substantial doubt about our ability to continue as a going concern."
    assert gc.classify([yes])[0] == "alleviated"
    assert gc.classify([no])[0] == "gc"


def test_c3_another_entitys_doubt_is_not_the_issuers():
    assert gc.classify(IG_SUB, name="INTERGROUP CORP")[0] in ("mention", "none")
    assert gc.classify([IG_WARN] + IG_SUB, name="INTERGROUP CORP") == ("gc", IG_WARN)


def test_c3_the_issuer_under_its_own_short_name_still_counts():
    assert gc.classify(PCT, name="PURECYCLE TECHNOLOGIES, INC.")[0] == "alleviated"
    assert gc.classify(PCT[:1], name="PURECYCLE TECHNOLOGIES, INC.")[0] == "gc"


def test_c4_an_unreadable_latest_10k_is_no_reading(con, tmp_path):
    load_window(con, tmp_path, [tenk("a0", "2023-09-01", GC_TEXT), tenk("a1", "2024-07-15", None)])
    r = row(con)
    assert (r["going_concern"], r["gc_label"], r["gc_10k_accn"]) == (None, "unreadable", "a1")
    assert "going_concern" not in r["signals"]


def test_c4_the_note_says_why_there_is_no_reading(con, tmp_path):
    add_buy(con, CIK, "b1")
    load_window(con, tmp_path, [tenk("a1", "2024-07-15", None)])
    sync_vault(con, tmp_path / "v", AS_OF)
    note = (tmp_path / "v" / "Companies" / "ACME.md").read_text()
    assert ("The 10-K filed 2024-07-15 has no readable text for the consolidated company in SEC's Financial "
            "Statement and Notes data, so there is no going-concern reading.") in note
    assert dict(split_note(note)[0])["going_concern"] is None


@pytest.mark.parametrize("text", [   # real 10-K sentences from the round-2 re-ingest (review C3 follow-up)
    "These factors raise substantial doubt about the Company s ability to continue as a going concern.",
    "These conditions raise substantial doubt about the Company&#8217;s ability to continue as a going concern.",
    "These factors raise substantial doubt regarding the Company`s ability to continue as a going concern.",
    "These factors raise substantial doubt about the Company\\'s ability to continue as a going concern.",
    "These factors raise substantial doubt about the Company&amp;#65533;s ability to continue as a going concern.",
    "Such conditions raise substantial doubts about the Company's long term ability to continue as a going concern.",
    "These conditions raise substantial doubt as to ability to continue as a going concern.",
    "Management has concluded that due to the conditions described above, there is substantial doubt about the "
    "entities ability to continue as a going concern.",
])
def test_c3_possessive_spellings_still_mean_the_issuer(text):
    assert gc.classify([text], name="ACME CORP")[0] == "gc"


def test_c3_plans_do_alleviate_is_alleviated():
    s = ("As a result, the Company has concluded that managements plans do alleviate substantial doubt about the "
         "Companys ability to continue as a going concern.")
    assert gc.classify([s], name="SERITAGE GROWTH PROPERTIES")[0] == "alleviated"


@pytest.mark.parametrize("text", [
    "Due to the continued losses and reduced liquidity, there is substantial doubt as to the China JVs ability to "
    "continue as a going concern.",
    "Since these plans are preliminary and have not been approved at this date, there is substantial doubt about FOPs "
    "ability to continue as a going concern.",
])
def test_c3_a_named_other_entity_is_not_the_issuer(text):
    assert gc.classify([text], name="WIRECO WORLDGROUP INC.")[0] == "mention"


@pytest.mark.parametrize("text,name", [   # round-2 misses: the issuer's own doubt, spelled other ways
    ("Due to the Company's limited capital and the Company's limited ability to pay its debts, these factors raise "
     "substantial doubt about the Company's ability to continue as a going concern.", "GREEN EARTH TECHNOLOGIES, INC."),
    ("These conditions raise substantial doubt about Kingdom Koncrete, Inc.'s ability to continue as a going concern.",
     "KINGDOM KONCRETE, INC."),
    ("These matters raise substantial doubt about the Company ' s ability to continue as a going concern.", "ICEWEB INC"),
    ("All of which raise substantial doubt about VCMG?s ability to continue as a going concern.",
     "VERACITY MANAGEMENT GLOBAL, INC."),
    ("Uncertainty as to the outcome of these factors raises substantial doubt about EME's and Midwest Generation's "
     "ability to continue as going concerns.", "EDISON MISSION ENERGY"),
    ("All of which raise substantial doubt about Vitas ability to continue as a going concern.",
     "GOLD DYNAMICS CORP. | VITA MOBILE SYSTEMS INC"),      # SEC's former name, as read_zip passes it
])
def test_c3_the_issuers_own_doubt_in_other_spellings(text, name):
    assert gc.classify([text], name=name)[0] == "gc"


def test_c3_a_parents_filing_about_a_subsidiary_is_not_its_doubt():
    s = "As a result of these factors, there is substantial doubt about GenOn's ability to continue as a going concern."
    assert gc.classify([s], name="NRG ENERGY, INC.")[0] == "mention"
    assert gc.classify([s], name="GENON ENERGY, INC.")[0] == "gc"


# --- review round 2 (Codex re-check) ------------------------------------------------

@pytest.mark.parametrize("other", [
    "Substantial doubt that Subsidiary A can continue as a going concern has been alleviated.",
    "Substantial doubt about AXY's ability to continue as a going concern has been alleviated.",
])
def test_r2_c3_an_uncertain_or_other_subject_cannot_cancel_the_issuers_warning(other):
    assert gc.classify([IG_WARN, other], name="ACME CORPORATION") == ("gc", IG_WARN)


def test_r2_c3_a_named_subsidiary_without_ability_to_is_not_the_issuer():
    s = "Substantial doubt that Subsidiary A can continue as a going concern has been alleviated."
    assert gc.classify([s], name="ACME CORPORATION")[0] == "mention"


def test_r2_c3_an_unnamed_alleviation_still_cancels():
    s = ("After considering managements plans, management believes this substantial doubt has been alleviated and "
         "it has sufficient liquidity to continue as a going concern for the next twelve months.")
    assert gc.classify([IG_WARN, s], name="ACME CORPORATION")[0] == "alleviated"


def test_r2_c4_a_blank_only_text_block_is_unreadable(con, tmp_path):
    load_window(con, tmp_path, [neutral("a0", "2023-09-01"), tenk("a1", "2024-07-15", "   ")])
    r = row(con)
    assert (r["going_concern"], r["gc_label"], r["gc_10k_accn"]) == (None, "unreadable", "a1")


def test_r2_c5_same_day_revisions_follow_publication_time_not_sha(con, tmp_path):
    load_window(con, tmp_path, [neutral("a0", "2023-09-01")])
    # Two versions of the August zip on Oct 4; the SHAs sort opposite to their times.
    gc.load_zip(con, make_zip(tmp_path / "va.zip", [neutral("a1", "2024-08-20")]), "2024_08_notes", "zzzz",
                lm("2024-10-04", 9))
    gc.load_zip(con, make_zip(tmp_path / "vb.zip", [tenk("a1", "2024-08-20", GC_TEXT)]), "2024_08_notes", "aaaa",
                lm("2024-10-04", 17))
    assert row(con, date(2024, 10, 5))["going_concern"] is True


def test_r2_c5_a_reversion_to_identical_bytes_counts_from_its_new_publication(con, tmp_path):
    load_window(con, tmp_path, [neutral("a0", "2023-09-01")])
    za = make_zip(tmp_path / "va.zip", [neutral("a1", "2024-08-20")])
    gc.load_zip(con, za, "2024_08_notes", "sha-a", lm("2024-10-04"))
    gc.load_zip(con, make_zip(tmp_path / "vb.zip", [tenk("a1", "2024-08-20", GC_TEXT)]), "2024_08_notes", "sha-b",
                lm("2024-10-08"))
    gc.load_zip(con, za, "2024_08_notes", "sha-a", lm("2024-11-04"))       # A's exact bytes again
    assert row(con, date(2024, 10, 5))["going_concern"] is False
    assert row(con, date(2024, 10, 9))["going_concern"] is True
    assert row(con, date(2024, 11, 5))["going_concern"] is False
    # A normal replay of the same publication adds nothing.
    n = con.sql("SELECT count(*) FROM going_concern_readings").fetchall()[0][0]
    assert gc.load_zip(con, za, "2024_08_notes", "sha-a", lm("2024-11-04")) == 0
    assert con.sql("SELECT count(*) FROM going_concern_readings").fetchall()[0][0] == n


# --- review round 3 (Codex re-check) ------------------------------------------------

OUR_WARN = "Conditions raise substantial doubt about our ability to continue as a going concern."


@pytest.mark.parametrize("other", [
    "Substantial doubt about our wholly owned subsidiary's ability to continue as a going concern has been alleviated.",
    "Substantial doubt about its subsidiary's ability to continue as a going concern has been alleviated.",
])
def test_r3_c3_our_as_owner_of_a_subsidiary_is_not_the_issuer(other):
    """'our' that modifies another noun names the owner, not whose ability is in doubt."""
    assert gc._subject(other, "ACME CORPORATION") == "other"
    assert gc.classify([OUR_WARN, other], name="ACME CORPORATION") == ("gc", OUR_WARN)


@pytest.mark.parametrize("own", [
    "Substantial doubt about our ability to continue as a going concern has been alleviated.",
    "Substantial doubt about our own ability to continue as a going concern has been alleviated.",
    "Substantial doubt about our continued ability to continue as a going concern has been alleviated.",
    "Substantial doubt about the Company's ability to continue as a going concern has been alleviated.",
    "Substantial doubt about our and our subsidiaries' ability to continue as a going concern has been alleviated.",
])
def test_r3_c3_the_issuers_own_our_still_cancels(own):
    assert gc._subject(own, "ACME CORPORATION") == "issuer"
    assert gc.classify([OUR_WARN, own], name="ACME CORPORATION")[0] == "alleviated"


def test_r3_c3_our_in_a_comma_list_is_the_issuer():
    """Real FSN sentence (DISH DBS, 0001558370-24-004539): "our," opens a joint subject."""
    s = ("Because we do not currently have committed financing to fund our operations for at least twelve months "
         "from the issuance of these consolidated financial statements, substantial doubt exists about our, our "
         "parent, DISH Networks, and our ultimate parent, EchoStars, ability to continue as a going concern.")
    assert gc._subject(s, "DISH DBS CORP") == "issuer"
    assert gc.classify([s], name="DISH DBS CORP")[0] == "gc"


def test_r3_c3_our_in_a_comma_list_counts_without_the_name():
    s = ("Substantial doubt exists about our, our parent, Parent Networks, and our ultimate parent, Topco, "
         "ability to continue as a going concern.")
    assert gc._subject(s, "ACME CORPORATION") == "issuer"


# --- ROADMAP M13 item 10, fix 10: a newer 10-K filed by as_of, not read yet ------------------

def tenk_fact(con, accn, filed, form="10-K", cik=CIK):
    """A 10-K known from companyfacts (xbrl_facts) only: filed by as_of, not yet in a notes zip."""
    con.execute("""INSERT INTO xbrl_facts VALUES (?, 'us-gaap', 'Revenues', 'USD', DATE '2023-07-01',
                   DATE '2024-06-30', 365, 'annual', 2024, 'FY', ?, ?, ?, NULL, 1.0)""",
                [cik, form, accn, date.fromisoformat(filed)])


def test_a_newer_10k_filed_by_as_of_leaves_the_reading_unknown(con, tmp_path):
    """Reviewer, verified live: 56 companies at 2026-10-31 showed an older 10-K's label (23 `gc`)
    although a newer 10-K was filed. The notes zip covers to 2024-08-31; a 10-K filed 2024-09-02
    is public by AS_OF, so the older reading is no longer the company's."""
    load_window(con, tmp_path, [tenk("a1", "2023-09-01", GC_TEXT)])
    tenk_fact(con, "a2", "2024-09-02")
    r = row(con)
    assert (r["going_concern"], r["gc_label"], r["gc_newer_10k_filed"]) == (None, None, date(2024, 9, 2))
    assert (r["gc_10k_filed"], r["gc_10k_accn"]) == (date(2023, 9, 1), "a1")
    assert "going_concern" not in r["signals"]


@pytest.mark.parametrize("filed, form, newer", [
    ("2024-09-04", "10-K", None),            # filed after AS_OF
    ("2024-03-01", "10-K", None),            # the read 10-K's own day, or older
    ("2024-09-02", "10-K/A", None),          # an amendment is not a new annual report
    ("2024-09-02", "10-Q", None),
    ("2024-09-02", "10-KT", date(2024, 9, 2))])
def test_only_an_original_10k_or_10kt_filed_after_the_read_one_and_by_as_of_counts(con, tmp_path, filed, form, newer):
    load_window(con, tmp_path, [tenk("a1", "2024-03-01", GC_TEXT)])
    tenk_fact(con, "x1", filed, form=form)
    r = row(con)
    assert r["gc_newer_10k_filed"] == newer
    assert r["going_concern"] is (None if newer else True)


def test_the_note_says_a_newer_10k_is_not_read_yet(con, tmp_path):
    add_buy(con, CIK, "b1")
    load_window(con, tmp_path, [tenk("a1", "2023-09-01", GC_TEXT)])
    tenk_fact(con, "a2", "2024-09-02")
    sync_vault(con, tmp_path / "v", AS_OF)
    note = (tmp_path / "v" / "Companies" / "ACME.md").read_text()
    assert ("Going-concern reading unknown: the 10-K filed 2024-09-02 is not in SEC's Financial Statement and Notes "
            "text yet; the newest one read, filed 2023-09-01, no longer stands.") in note
    assert dict(split_note(note)[0])["going_concern"] is None
