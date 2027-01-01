"""Phone alerts: what a scheduled run says, when it stays quiet, and that an alert never breaks a run."""
import json
import subprocess
from datetime import date

import pytest

from src import alerts, cli, config, ops
from src.db.schema import connect

TODAY = date(2024, 8, 20)


def buy(con, cik, owner, usd, filed=date(2024, 8, 16)):
    con.execute("""INSERT INTO form4_transactions BY NAME SELECT ? AS accn, 1 AS line_no, false AS is_derivative,
                   false AS is_holding, ? AS issuer_cik, ? AS owner_cik, ? AS owner_name, true AS is_director,
                   false AS is_officer, ? AS filed, ? AS txn_date, 'Common Stock' AS security_title, 'P' AS txn_code,
                   'A' AS acq_disp, 1000.0 AS shares, ? AS price, false AS is_10b5_1""",
                [f"{cik}-{owner}", cik, owner, f"Owner {owner}", filed, filed, usd / 1000])


def company(con, cik, ticker):
    con.execute("INSERT INTO companies BY NAME SELECT ? AS cik, ? AS name, [?] AS tickers, false AS is_financial, false AS is_shell",
                [cik, ticker, ticker])
    con.execute("INSERT INTO tickers BY NAME SELECT ? AS ticker, ? AS cik, 'NYSE' AS exchange, current_date AS fetched_on", [ticker, cik])
    con.execute("INSERT INTO loaded_filings (cik, accn) VALUES (?, ?)", [cik, f"k{cik}"])


def note(vault, cik, ticker, status):
    (vault / "Companies").mkdir(parents=True, exist_ok=True)
    (vault / "Companies" / f"{ticker}.md").write_text(f"---\ncik: {cik}\nticker: {ticker}\nstatus: {status}\n---\nx\n")


def dashboard(vault, *ciks, text=None):
    """The published list. The notes only give the names."""
    vault.mkdir(parents=True, exist_ok=True)
    listed = "".join(f"- {c}\n" for c in ciks) or "[]\n"
    (vault / "Dashboard.md").write_text(text or f"---\ntype: dashboard\nshortlist_ciks:{chr(10) if ciks else ' '}{listed}---\nx\n")


@pytest.fixture
def con():
    return connect(":memory:")


# --- what is known after a run --------------------------------------------------------

def test_the_shortlist_is_the_published_one(con, tmp_path):
    note(tmp_path, 1, "LPG", "shortlist")
    note(tmp_path, 2, "AN", "quarantine")
    note(tmp_path, 3, "DINO", "shortlist")
    (tmp_path / "Companies" / "broken.md").write_text("---\n[\n---\n")          # one bad note hides no other
    dashboard(tmp_path, 1, 3)
    assert alerts.known(con, tmp_path, TODAY)["shortlist"] == {"1": "LPG", "3": "DINO"}


def test_an_old_note_does_not_keep_a_company_on_the_list(con, tmp_path):
    """Codex C1: a sync rewrites only the companies in the screen, so the note of one that left it still says shortlist."""
    note(tmp_path, 1, "OLD", "shortlist")
    dashboard(tmp_path)
    assert alerts.known(con, tmp_path, TODAY)["shortlist"] == {}
    note(tmp_path, 3, "DINO", "quarantine")                                     # the dashboard decides, not the note
    dashboard(tmp_path, 3, 4)
    assert alerts.known(con, tmp_path, TODAY)["shortlist"] == {"3": "DINO", "4": "CIK 4"}


@pytest.mark.parametrize("text", [None, "---\n[\n---\n", "no frontmatter", "---\ntype: dashboard\n---\nx\n",
                                  "---\nshortlist_ciks: soon\n---\nx\n", "---\nshortlist_ciks:\n---\nx\n",
                                  *(f"---\nshortlist_ciks: [{x}]\n---\nx\n" for x in ("null", "1, null", "LPG", "true", "0", "-3", "1.5", "[1]"))])
def test_a_list_that_cannot_be_read_is_unknown_and_not_empty(con, tmp_path, text):
    note(tmp_path, 1, "LPG", "shortlist")
    if text is not None:
        dashboard(tmp_path, text=text)
    assert "shortlist" not in alerts.known(con, tmp_path, TODAY)


def test_a_cluster_is_three_insiders_and_a_million_dollars_in_thirty_days(con, tmp_path):
    for cik, ticker in ((1, "BIG"), (2, "TWO"), (3, "SMALL"), (4, "OLD")):
        company(con, cik, ticker)
    for owner in (11, 12, 13):
        buy(con, 1, owner, 400_000.0)
        buy(con, 3, owner, 300_000.0)
        buy(con, 4, owner, 400_000.0, filed=date(2024, 7, 1))
        buy(con, 9, owner, 400_000.0)                                          # not a company the screen covers
    for owner in (11, 12):
        buy(con, 2, owner, 900_000.0)
    assert alerts.known(con, tmp_path, TODAY)["clusters"] == {"1": "BIG (3 insiders, $1.2M)"}


# --- what is said ---------------------------------------------------------------------

OLD = {"shortlist": {"1": "LPG", "3": "DINO"}, "clusters": {"7": "ABC (3 insiders, $1.2M)"}}


def ok(job="daily", **kw):
    return {"job": job, "status": "ok", "steps": [{"name": "sync-vault", "status": "ok", "message": None}], **kw}


def test_nothing_new_says_nothing():
    assert alerts.lines("daily", ok(), None, OLD, OLD) == []


def test_a_shortlist_change_names_who_came_who_left_and_the_list_now():
    new = {**OLD, "shortlist": {"1": "LPG", "5": "BLBD"}}
    assert alerts.lines("daily", ok(), None, OLD, new) == ["Shortlist: BLBD in, DINO out. Now BLBD, LPG."]
    assert alerts.lines("daily", ok(), None, OLD, {**OLD, "shortlist": {}}) == ["Shortlist: DINO, LPG out. Now empty."]


def test_a_renamed_ticker_is_not_a_change():
    assert alerts.lines("daily", ok(), None, OLD, {**OLD, "shortlist": {"1": "LPGX", "3": "DINO"}}) == []


def test_only_a_new_cluster_is_named_even_when_an_old_one_grows():
    new = {**OLD, "clusters": {"7": "ABC (5 insiders, $3.0M)", "8": "XYZ (4 insiders, $2.0M)"}}
    assert alerts.lines("daily", ok(), None, OLD, new) == ["Insiders buying within 30 days: XYZ (4 insiders, $2.0M)."]


def test_a_failed_step_is_named_and_its_message_is_not_sent():
    r = {"job": "daily", "status": "failed", "steps": [
        {"name": "ingest form4 --strict", "status": "ok", "message": None},
        {"name": "ingest prices --strict", "status": "failed", "message": "HTTPError: https://x/?api_key=SECRET"},
        {"name": "sync-vault", "status": "not run", "message": None}]}
    got = alerts.lines("daily", r, None, OLD, OLD)
    assert got == ["The daily run failed at: ingest prices --strict. See Reports/Health.md in the vault."]


def test_a_run_that_did_not_start_or_crashed_is_told():
    assert alerts.lines("daily", None, SystemExit("not started: another run holds the lock"), OLD, None) == [
        "The daily run stopped: not started: another run holds the lock"]
    assert alerts.lines("forward", None, OSError("disk https://x/?api_key=SECRET"), OLD, None) == [
        "The forward run stopped: OSError"]


def test_a_night_without_most_closes_is_told_though_every_step_is_ok():
    r = ok()
    r["steps"][0]["price_coverage"] = {"session": "2026-12-17", "companies": 4177, "fresh": 1765, "missing": 2412}
    assert alerts.lines("daily", r, None, OLD, OLD) == ["2,412 of 4,177 companies have no close for 2026-12-17."]
    r["steps"][0]["price_coverage"]["missing"] = 20
    assert alerts.lines("daily", r, None, OLD, OLD) == []


def test_the_weekly_always_speaks_so_silence_means_a_fault():
    assert alerts.lines("weekly", ok("weekly"), None, OLD, OLD) == ["The weekly run is done. Shortlist: DINO, LPG."]


def test_the_first_alert_says_alerts_are_on_and_does_not_list_every_cluster():
    assert alerts.lines("daily", ok(), None, None, OLD) == ["Phone alerts are on. Shortlist: DINO, LPG."]
    assert alerts.lines("forward", None, None, None, None) == ["Phone alerts are on."]


def test_a_list_not_known_before_is_told_and_nobody_came_in():
    before = {"clusters": OLD["clusters"]}
    assert alerts.lines("daily", ok(), None, before, OLD) == ["Shortlist: DINO, LPG."]
    assert alerts.lines("weekly", ok("weekly"), None, before, OLD) == ["Shortlist: DINO, LPG.", "The weekly run is done."]
    assert alerts.lines("daily", ok(), None, OLD, before) == [] == alerts.lines("daily", ok(), None, before, before)


# --- the run command ------------------------------------------------------------------

@pytest.fixture
def run(tmp_path, monkeypatch):
    db = tmp_path / "data" / "edgar.duckdb"
    db.parent.mkdir()
    connect(str(db)).close()
    for k, v in {"DATA_DIR": db.parent, "DB_PATH": db, "VAULT_DIR": tmp_path / "vault", "ALERT_LIST": "Quant"}.items():
        monkeypatch.setattr(config, k, v)
    monkeypatch.setitem(cli.RUN_STEPS, "daily", [["stats"]])
    publish((1, "LPG"))
    sent = []
    monkeypatch.setattr(alerts, "send", lambda ls: sent.append(ls) or True)
    return sent


def publish(*companies):
    for cik, ticker in companies:
        note(config.VAULT_DIR, cik, ticker, "shortlist")
    dashboard(config.VAULT_DIR, *(cik for cik, _ in companies))


def state():
    return json.loads((config.DATA_DIR / "alerts.json").read_text())


def test_a_change_is_sent_once(run):
    for _ in range(2):
        cli.main(["run", "daily"])
    publish((1, "LPG"), (3, "DINO"))
    for _ in range(2):
        cli.main(["run", "daily"])
    assert run == [["Phone alerts are on. Shortlist: LPG."], ["Shortlist: DINO in. Now DINO, LPG."]]
    assert state()["shortlist"] == {"1": "LPG", "3": "DINO"}


@pytest.mark.parametrize("bad", ["", "---\nshortlist_ciks: [null]\n---\nx\n", "---\nshortlist_ciks: [3, null]\n---\nx\n"])
def test_a_night_without_a_readable_list_announces_no_exits_and_forgets_nothing(run, bad):
    cli.main(["run", "daily"])
    good = (config.VAULT_DIR / "Dashboard.md").read_text()
    (config.VAULT_DIR / "Dashboard.md").write_text(bad)
    cli.main(["run", "daily"])
    assert len(run) == 1 and state()["shortlist"] == {"1": "LPG"}
    (config.VAULT_DIR / "Dashboard.md").write_text(good)
    cli.main(["run", "daily"])
    assert len(run) == 1


def test_a_change_that_could_not_be_sent_is_sent_by_the_next_run(run, monkeypatch):
    cli.main(["run", "daily"])
    publish((1, "LPG"), (3, "DINO"))
    with monkeypatch.context() as m:
        m.setattr(alerts, "send", lambda ls: False)
        cli.main(["run", "daily"])
    cli.main(["run", "daily"])
    assert run[1:] == [["Shortlist: DINO in. Now DINO, LPG."]]


def test_a_failed_run_alerts_and_still_exits_1(run, monkeypatch):
    cli.main(["run", "daily"])
    monkeypatch.setitem(cli.RUN_STEPS, "daily", [["facts", "NOPE", "revenue"]])
    with pytest.raises(SystemExit) as e:
        cli.main(["run", "daily"])
    assert e.value.code == 1 and "failed at: facts NOPE revenue" in run[-1][0]


def test_a_refused_run_alerts_and_keeps_its_exit_message(run, monkeypatch):
    monkeypatch.setattr(cli, "READ_WAIT", 0)
    cli.main(["run", "daily"])
    before = state()
    with ops.run_lock(config.DATA_DIR / ".run.lock"), pytest.raises(SystemExit, match="not started"):
        cli.main(["run", "daily"])
    assert run[-1][0].startswith("The daily run stopped: not started") and state() == before


@pytest.mark.parametrize("part", ["known", "lines", "send"])
def test_a_broken_alert_never_breaks_the_run(run, monkeypatch, capsys, part):
    def boom(*a):
        raise RuntimeError("alert bug")
    monkeypatch.setattr(alerts, part, boom)
    cli.main(["run", "daily"])
    assert "alert bug" in capsys.readouterr().out
    con = connect(str(config.DB_PATH))
    assert con.execute("SELECT status FROM run_log").fetchall() == [("ok",)]


def test_alerts_are_off_unless_a_list_is_named(run, monkeypatch):
    monkeypatch.setattr(config, "ALERT_LIST", None)
    cli.main(["run", "daily"])
    assert run == [] and not (config.DATA_DIR / "alerts.json").exists()


def test_the_forward_job_is_quiet_when_there_is_no_record_to_make(run, monkeypatch):
    from src import m13
    monkeypatch.setattr(m13, "today", lambda: date(2026, 12, 25))
    for _ in range(2):
        cli.main(["run", "forward"])
    assert run == [["Phone alerts are on."]]
    cli.main(["run", "daily"])                                                 # the first shortlist is news too
    assert run[1:] == [["Shortlist: LPG."]]


# --- the reminder ---------------------------------------------------------------------

def test_a_reminder_takes_the_text_as_arguments_never_as_script(monkeypatch):
    monkeypatch.setattr(config, "ALERT_LIST", "Quant")
    calls = []
    monkeypatch.setattr(alerts.subprocess, "run", lambda argv, **kw: calls.append((argv, kw)))
    evil = 'x" & (do shell script "id") & "'
    assert alerts.send([evil, "second"]) is True
    argv, kw = calls[0]
    assert argv[0] == "/usr/bin/osascript" and argv[-3:] == ["Quant", evil, "second"]
    assert all(evil not in a for a in argv[:-3]) and kw["timeout"] and kw["check"]


@pytest.mark.parametrize("error", [subprocess.TimeoutExpired("osascript", 60), OSError("gone"),
                                   subprocess.CalledProcessError(1, "osascript", stderr="Not authorized to send Apple events")])
def test_a_reminder_that_fails_is_reported_and_not_raised(monkeypatch, capsys, error):
    def fail(*a, **k):
        raise error
    monkeypatch.setattr(alerts.subprocess, "run", fail)
    assert alerts.send(["x"]) is False
    assert "alert not sent" in capsys.readouterr().out
