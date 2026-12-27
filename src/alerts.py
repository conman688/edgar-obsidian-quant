"""Phone alerts after a scheduled run: one reminder in the Mac's Reminders app, which iCloud shows on the phone.

Off unless EOQ_ALERT_LIST names a Reminders list. No account, key or phone number, and nothing goes to anyone
else. An alert only reads: it never changes a run, its exit code or the forward record, and a fault in it is
printed, not raised. It says:

- a run that failed, crashed or did not start, and a night that left most closes out
- who came onto the published shortlist and who left
- a new cluster of insider purchases anywhere in the screened universe (CLUSTER)
- every weekly run, so a Saturday without an alert means the alerts or the runs have stopped

data/alerts.json holds what the last alert knew. It is written only once the alert is sent, so a change that
could not be sent is sent by the next run.
"""
from __future__ import annotations

import json
import os
import subprocess
from datetime import date
from pathlib import Path

from src import config, ops
from src.db.queries import cluster_buys_sql
from src.ingestion.prices import universe
from src.obsidian.writer import split_note

# Far above the screen's rule (two insiders, or one purchase of $100k, in 90 days), which is met by about 9 new
# companies a night. This one: 44 in the 71 weekdays to 2026-12-09, none on 42 of them.
CLUSTER = {"days": 30, "insiders": 3, "usd": 1_000_000}
SEND_TIMEOUT = 60            # seconds; the first send waits here for the Mac's permission question
# The text arrives as arguments, never inside the script. The reminder rings 2 minutes on, once iCloud has it.
SCRIPT = """on run {listName, theTitle, theBody}
    tell application "Reminders"
        if not (exists list listName) then make new list with properties {name:listName}
        tell list listName to make new reminder with properties {name:theTitle, body:theBody, remind me date:(current date) + 2 * minutes}
    end tell
end run"""


def _meta(note: Path) -> dict:
    """A note's frontmatter; nothing for one that is missing or was edited by hand into something unreadable."""
    try:
        return split_note(note.read_text(encoding="utf-8"))[0]
    except Exception:
        return {}


def _shortlist(vault: Path) -> dict[str, str] | None:
    """CIK -> ticker of the shortlist on the published Dashboard. None when that cannot be read: unknown, not
    empty. The company notes only give the names: the note of a company that left the screen is not rewritten
    and can say shortlist for good."""
    ciks = _meta(vault / "Dashboard.md").get("shortlist_ciks")
    if not isinstance(ciks, list) or not all(type(c) is int and c > 0 for c in ciks):      # one bad entry: the whole list is in doubt
        return None
    names = {str(m.get("cik")): m.get("ticker") for m in map(_meta, sorted((vault / "Companies").glob("*.md")))} if ciks else {}
    return {str(c): str(names.get(str(c)) or f"CIK {c}") for c in ciks}


def known(con, vault: Path | None, today: date) -> dict:
    """The published shortlist (when a vault has one) and the live clusters of the screened companies."""
    tickers = {cik: t for cik, t, _ in universe(con)}
    clusters = con.execute(
        f"SELECT issuer_cik, n_insiders, usd_bought FROM ({cluster_buys_sql(CLUSTER['days'])}) "
        "WHERE n_insiders >= $n AND usd_bought >= $usd ORDER BY issuer_cik",
        {"as_of": today, "n": CLUSTER["insiders"], "usd": CLUSTER["usd"]}).fetchall()
    out = {"clusters": {str(cik): f"{tickers[cik]} ({n} insiders, ${usd / 1e6:.1f}M)"
                        for cik, n, usd in clusters if cik in tickers}}
    listed = None if vault is None else _shortlist(vault)
    return out if listed is None else {"shortlist": listed, **out}


def after_steps(con, vault: Path | None, today: date) -> dict | None:
    """`known`, while the run still has the database open. None when alerts are off or it cannot be read."""
    if not config.ALERT_LIST:
        return None
    try:
        return known(con, vault, today)
    except Exception as e:
        print(f"alerts: shortlist and purchases not read: {type(e).__name__}: {e}")
        return None


def _names(shortlist: dict[str, str]) -> str:
    return ", ".join(sorted(shortlist.values())) or "empty"


def _problems(job: str, r: dict | None, error: BaseException | None) -> list[str]:
    """Only step names, error types and this program's own exit messages: another library's message can hold
    a URL with a key in it."""
    if r is None:
        if error is None:
            return []
        return [f"The {job} run stopped: {str(error.code)[:200] if isinstance(error, SystemExit) else type(error).__name__}"]
    out = [f"The {job} run failed at: {s['name']}. See Reports/Health.md in the vault."
           for s in r["steps"] if s["status"] == "failed"]
    for s in r["steps"]:
        c = s.get("price_coverage")
        if c and "error" not in c and ops.thin(c):
            out.append(f"{c['missing']:,} of {c['companies']:,} companies have no close for {c['session']}.")
    return out


def lines(job: str, r: dict | None, error: BaseException | None, old: dict | None, new: dict | None) -> list[str]:
    """What to say after a run, most pressing first; empty for nothing. `r` is ops.run_steps' result, None
    when the run gave none; `old` is what the last alert knew, None before the first."""
    out, new = _problems(job, r, error), new or {}
    now = new.get("shortlist")
    shown = "" if now is None else f" Shortlist: {_names(now)}."
    if old is None:
        return [*out, f"Phone alerts are on.{shown}"]
    before = old.get("shortlist")
    if now is not None and before is None:                            # not known before: nobody came in or left
        out.append(shown.strip())
        shown = ""
    elif now is not None and before is not None and now.keys() != before.keys():
        came = ", ".join(sorted(now[c] for c in now.keys() - before.keys()))
        left = ", ".join(sorted(before[c] for c in before.keys() - now.keys()))
        out.append(f"Shortlist: {', '.join([f'{came} in'] * bool(came) + [f'{left} out'] * bool(left))}. Now {_names(now)}.")
        shown = ""
    if "clusters" in old and (fresh := [v for c, v in new.get("clusters", {}).items() if c not in old["clusters"]]):
        out.append(f"Insiders buying within {CLUSTER['days']} days: {', '.join(sorted(fresh))}.")
    if job == "weekly" and r is not None and r["status"] == "ok":
        out.append(f"The weekly run is done.{shown}")
    return out


def send(text: list[str]) -> bool:
    """One reminder: the first line is its title, the rest its notes. False, with the reason printed, when
    Reminders did not take it."""
    try:
        subprocess.run(["/usr/bin/osascript", "-e", SCRIPT, config.ALERT_LIST, text[0], "\n".join(text[1:])],
                       check=True, capture_output=True, text=True, timeout=SEND_TIMEOUT)
        return True
    except (OSError, subprocess.SubprocessError) as e:
        print(f"alert not sent: {type(e).__name__}: {(getattr(e, 'stderr', None) or '').strip() or 'no answer'}")
        return False


def after_run(job: str, r: dict | None, error: BaseException | None, new: dict | None) -> None:
    """Send what there is to say, then remember it. Called once the run has let go of the database and lock."""
    if not config.ALERT_LIST:
        return
    try:
        path = config.DATA_DIR / "alerts.json"
        old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        text = lines(job, r, error, old, new)
        if text and not send(text):
            return
        if new is not None or old is None:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps({**(old or {}), **(new or {})}, indent=1), encoding="utf-8")   # keeps what is unknown now
            os.replace(tmp, path)
    except Exception as e:
        print(f"alert not sent: {type(e).__name__}: {e}")
