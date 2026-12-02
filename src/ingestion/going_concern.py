"""M12 item 10: going-concern doubt in 10-Ks, from SEC's Financial Statement and Notes data sets.

SEC (DERA) publishes one zip per quarter to 2025q3, then one per month. Each holds tab-separated
tables; two are read here, streamed from the zip:
- `sub`: one row per XBRL submission, with its form and `filed` date;
- `txt`: one row per non-numeric fact. `value` holds whole text blocks with markup removed (the
  readme's 2048-byte limit does not apply; ROADMAP item 10).

One `going_concern` row per original 10-K or 10-KT (not 10-K/A, not 10-Q), with a label read
from the consolidated entity's facts (no dimensions, no co-registrant):
- `gc`: a sentence says substantial doubt about continuing as a going concern exists;
- `alleviated`: a sentence says such doubt was alleviated or no longer exists (this wins);
- `mention`: going-concern doubt is discussed but not stated (e.g. "evaluates whether");
- `none`: no such sentence, in a filing with readable consolidated text blocks;
- `unreadable`: no consolidated text block at all, so nothing can be said (review C4).
Only 22% of going-concern 10-Ks use the standard tag, so every text fact is read, not the tag.

Known-at (review rule: never the filing date): a zip's rows are public from SEC's Last-Modified
for those bytes (its UTC date), or the load day when there is none. A rebuilt zip has a later
Last-Modified than its first publication, which is conservative. Each zip's bytes give each 10-K
its own reading (`going_concern_readings`), never known before the filing; at as_of the newest
reading public by then counts, so a changed reading starts only from its own bytes (review C1). `fsn_files` is the ledger, with
the filing dates each zip covers (from its name), so the screen can tell a gap from a "no".
"""
from __future__ import annotations

import calendar
import csv
import email.utils
import io
import re
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable

import duckdb
import pyarrow as pa

PAGE_URL = "https://www.sec.gov/data-research/sec-markets-data/financial-statement-notes-data-sets"
BASE = "https://www.sec.gov"
PARSER = 1
# M13 item 3: SIC readings (filing_sic) have their own version and ledger (fsn_sic_files), so adding
# them never re-reads or re-dates going-concern readings, which the screen reads at PARSER only.
SIC_PARSER = 1
FORMS = ("10-K", "10-KT")
RECHECK = 2                     # newest loaded zips asked again each run: SEC can republish them
SENTENCE_MAX = 400              # characters of the deciding sentence kept

_LINK = re.compile(r'href="(/files/dera/data/financial-statement-notes-data-sets/((\d{4})(?:_(\d{2})|q([1-4]))_notes(?:_\d)?)\.zip)"')
_NAME = re.compile(r"^(\d{4})(?:_(\d{2})|q([1-4]))_notes(?:_\d)?$")

# --- classifier (rules checked by hand on real 10-Ks; ROADMAP item 10) ----------------------

_SD = re.compile(r"substantial doubts?", re.I)
_END = re.compile(r"[.;](?:\s|$)")
_GC = re.compile(r"going[ -]concern", re.I)
_NOT_ALLEV = re.compile(
    r"\b(?:cannot|can ?not|could not|unable to) conclude[^.;]{0,120}alleviated"
    r"|\bnot (?:been |be |yet been )?alleviated"
    r"|\bnot (?:to be |be |been )?(?:sufficient|adequate|enough) to (?:alleviate|overcome|mitigate)"
    r"|\b(?:(?:did|do|does|will|would|could|can) not|cannot|can['’]?t|could ?n['’]?t|did ?n['’]?t|does ?n['’]?t"
    r"|do ?n['’]?t|won['’]?t) (?:fully |sufficiently )?(?:alleviate|overcome|mitigate)", re.I)
_ALLEV = re.compile(r"alleviat|\bmitigat|\bovercome|\bno longer\b|\bresolved\b|\bdispel", re.I)
_VERB = re.compile(
    r"\b(?:rais(?:e|es|ed|ing)|creat(?:e|es|ed)|indicat(?:e|es|ed)|casts?|gives? rise to|leads? to|results? in)\b"
    r"[^.;]{0,25}substantial doubt"
    r"|\bthere (?:is|was|exists|existed|remains|continues to be) (?:a )?substantial doubt"
    r"|substantial doubt[^.;]{0,160}?\b(?:exists|existed|remains|remained|continues to exist)\b", re.I)
_HEDGE = re.compile(r"\b(?:not|no|never|whether|could|may|might|would|can|cannot|if|unless)\b", re.I)
# Framing: an evaluation, a condition, or a quote of ASU 2014-15 (the generic "entity").
_FRAME = re.compile(r"\b(?:an|the) entity['’]?s\b|\bentitys\b|\bprincipal conditions\b|\bwhether\b|\bif\b|"
                    r"\bunless\b|\brequired to\b|\bresponsib|\bmust (?:evaluate|assess|determine)", re.I)
_EXPLICIT = re.compile(
    r"\bno longer (?:exists?|any substantial doubt|substantial doubt|raises?)"
    r"|substantial doubt[^.;]{0,120}\bno longer exists?"
    r"|\b(?:has|have|had) been (?:sufficiently |fully |effectively )?alleviated"
    r"|\b(?:is|are|was|were) (?:sufficiently |fully |effectively )?alleviated"
    r"|\balleviated (?:the|such|this|that|any) substantial doubt"
    r"|\bplans? (?:have |has )?(?:sufficiently |fully |effectively )?alleviated"
    r"|\b(?:did|do|does) (?:fully |sufficiently |effectively )?alleviate\b", re.I)
_SPACE = re.compile(r"\s+")
# Whose ability to continue (review C3): "the Company's", "our", "PCTs", or another entity's
# ("Portsmouths", a tenant, a subsidiary). FSN text spells the possessive many ways: "Companys",
# "Company s", "Company ' s", "Company`s", "Company\'s", "Company&#8217;s", "VCMG?s".
_APOS = re.compile(r"&amp;#\d+;|&#\d+;|\\'|[`'’]|\?(?=s\b)")
_ABILITY = re.compile(r"\bability\s+(?:of\s+(?P<of>[^.;]{1,60}?)\s+)?to\s+(?P<verb>\w+)", re.I)
_CUT = re.compile(r"\b(?:about|regarding|as to|concerning|on|over|of|whether|that|for|in|upon|to)\b", re.I)
_SKIP = {"the", "a", "an", "and", "or", "s", "limited", "long", "term", "future", "continued", "ongoing", "own",
         "current", "inc", "corp", "ltd", "llc", "co"}
_SELF = {"company", "companys", "companies", "our", "its", "their", "we", "us", "group", "groups", "partnership",
         "partnerships", "trust", "trusts", "registrant", "registrants", "corporation", "corporations", "fund", "funds",
         "bank", "banks", "firm", "firms", "entity", "entitys", "entities", "business", "issuer", "issuers", "combined",
         "consolidated", "organization", "organizations"}
_NAME_STOP = {"inc", "incorporated", "corp", "corporation", "co", "company", "ltd", "limited", "llc", "plc", "the",
              "holdings", "holding", "group", "and", "of", "sa", "nv", "lp", "l", "p", "new", "de"}


def _name_words(name: str) -> list[str]:
    words = []
    for w in re.findall(r"[A-Za-z]+", name or ""):
        parts = re.findall(r"[A-Z][a-z]+|[A-Z]+(?![a-z])|[a-z]+", w) if not w.isupper() else [w]
        words += [x.lower() for x in parts]
    return [w for w in words if w not in _NAME_STOP]


_DOUBT_THAT = re.compile(r"\bdoubts?\s+(?:that|whether|about whether|as to whether|regarding whether)\s+"
                        r"(?P<subj>[^.;]{1,60}?)\s+(?:can|will|could|would|may|is able to|are able to)\s+"
                        r"(?:continue|remain|operate)", re.I)


def _name_evidence(tok: str, name: str) -> bool:
    """The token is the issuer's own (or a former) name, a name word or its initials."""
    for n in (n for n in name.split("|") if n.strip()):
        words = _name_words(n)
        full = [x.lower() for x in re.findall(r"[A-Za-z]+", n)]
        initials = {"".join(x[0] for x in words), "".join(x[0] for x in full if x not in {"the", "and", "of"})}
        if len(tok) >= 2 and tok in initials:
            return True
        for t in words + full:
            if tok == t or (len(tok) >= 3 and t.startswith(tok)) or (len(t) >= 4 and tok.startswith(t)):
                return True
    return False


def _acronym_like(raw: str, name: str) -> bool:
    """SEC writes names in capitals, so "PCT" (PureCycle Technologies) cannot be rebuilt from them:
    a short acronym sharing the name's first letter may be the issuer, but it is no proof."""
    words = _name_words(name.split("|")[0])
    return bool(re.fullmatch(r"[A-Z]{2,5}s?", raw)) and bool(words) and raw[0].lower() == words[0][0]


def _subject(s: str, name: str | None) -> str:
    """Whose ability to continue the sentence is about (review C3):
    'issuer' (a self-reference or the issuer's name), 'weak' (only an acronym sharing its first
    letter), 'other' (someone named who is not the issuer) or 'none' (no subject named)."""
    if not name:
        return "none"
    t = _APOS.sub("", s)
    ms = list(_ABILITY.finditer(t))
    if ms:
        m = next((x for x in ms if x["verb"].lower() == "continue"), ms[0])
        if m["of"]:
            phrase = m["of"]
        else:
            head = t[:m.start()]
            cuts = list(_CUT.finditer(head))
            # Without a preposition ("Management evaluated Portsmouths ability"), only the word or
            # two right before "ability" are the possessor.
            phrase = head[cuts[-1].end():] if cuts else " ".join(head.split()[-2:])
    else:
        d = _DOUBT_THAT.search(t)              # "doubt that Subsidiary A can continue"
        if not d:
            return "none"
        phrase = d["subj"]
    words = list(re.finditer(r"[A-Za-z][\w&\-]*", phrase))[-12:]
    raws = [w.group() for w in words]
    toks = [(i, w.lower(), w) for i, w in enumerate(raws) if w.lower() not in _SKIP]
    if not toks:
        return "none"
    weak = False
    for k, (i, tok, raw) in enumerate(toks):
        # "our wholly owned subsidiary's ability": a possessive pronoun that modifies a later word
        # names that word's owner, not whose ability is in doubt (review round 3, C3). It still
        # counts alone ("our ability", "our own ability") or joined ("our and our subsidiaries'",
        # DISH's "our, our parent, DISH Networks, ... ability").
        after = phrase[words[i].end():].lstrip()
        joined = after[:1] in (",", "/") or (i + 1 < len(raws) and raws[i + 1].lower() in ("and", "or"))
        if tok in _OWNER and k + 1 < len(toks) and not joined:
            continue
        cands = {tok, tok + "s", tok[:-1] if tok.endswith("s") else tok}
        if cands & _SELF or any(_name_evidence(c, name) for c in cands):
            return "issuer"
        weak = weak or _acronym_like(raw, name)
    return "weak" if weak else "other"


_OWNER = {"our", "its", "their"}


def _about_issuer(s: str, name: str | None) -> bool:
    """False only when the sentence clearly names someone else whose ability to continue is in doubt."""
    return _subject(s, name) != "other"


def _sentences(v: str) -> list[str]:
    """The sentence around each "substantial doubt", found without backtracking: text blocks run
    to 590k characters, sometimes with no full stop for pages."""
    out, last = [], -1
    for m in _SD.finditer(v):
        if m.start() < last:
            continue
        a = max(v.rfind(". ", 0, m.start()), v.rfind("; ", 0, m.start()), m.start() - 600)
        e = _END.search(v, m.end(), m.end() + 600)
        b = e.end() if e else min(len(v), m.end() + 600)
        out.append(v[a + 1:b].strip() if a >= 0 else v[:b].strip())
        last = b
    return out


def _sentence_label(s: str, name: str | None = None) -> str | None:
    if not _GC.search(s):
        return None
    if not _about_issuer(s, name):
        return "mention"
    m = _VERB.search(s)
    if m and (_FRAME.search(s[:m.start()]) or re.search(r"\bexists? when\b", s, re.I)):
        return "mention"
    if _NOT_ALLEV.search(s):
        return "gc"
    if m:
        head = s[:m.start()]
        pre = head[max(head.rfind(","), len(head) - 45) + 1:] + " " + s[m.start():m.end()]
        post = s[m.end():m.end() + 30]
        if (_HEDGE.search(pre) or re.match(r"\s*(?:is|was|are|were|has|have|had)?\s*not\b", post, re.I)
                or _ALLEV.search(s)):
            return "alleviated" if _EXPLICIT.search(s) and not _FRAME.search(s) else "mention"
        return "gc"
    if _ALLEV.search(s) and _EXPLICIT.search(s) and not _FRAME.search(s):
        return "alleviated"
    return "mention" if _ALLEV.search(s) else None


def classify(values: list[str], name: str | None = None) -> tuple[str, str | None]:
    """One filing's text facts -> (label, the deciding sentence). Alleviated wins over gc, gc over
    mention: a note can say the doubt was raised and then that management's plans alleviated it.
    Only an alleviation whose subject is the issuer, or unnamed, can cancel a warning; one about an
    uncertain or other subject is a mention (review re-check C3)."""
    found: dict[str, str] = {}
    for v in values:
        for s in _sentences(v):
            lab = _sentence_label(s, name)
            if lab == "gc" and _EXPLICIT.search(s) and not _NOT_ALLEV.search(s) and not _FRAME.search(s):
                lab = "alleviated"
            if lab == "alleviated" and _subject(s, name) == "weak":
                lab = "mention"
            if lab and lab not in found:
                found[lab] = _SPACE.sub(" ", s)[:SENTENCE_MAX]
    for lab in ("alleviated", "gc", "mention"):
        if lab in found:
            return lab, found[lab]
    return "none", None


# --- files -------------------------------------------------------------------------------

def file_period(name: str) -> tuple[date, date]:
    """The filing dates a zip covers, from its name: '2026_10_notes' a month, '2024q1_notes' (or
    '2010q3_notes_0') a quarter."""
    m = _NAME.match(name)
    if not m:
        raise ValueError(f"not a Financial Statement and Notes zip: {name!r}")
    y = int(m[1])
    first, last = (int(m[2]), int(m[2])) if m[2] else (3 * int(m[3]) - 2, 3 * int(m[3]))
    return date(y, first, 1), date(y, last, calendar.monthrange(y, last)[1])


def zip_links(html: str) -> list[tuple[str, str]]:
    """(name, url) of every data-set zip on SEC's page, oldest first."""
    seen = {m[2]: BASE + m[1] for m in _LINK.finditer(html)}
    return sorted(seen.items(), key=lambda kv: (file_period(kv[0]), kv[0]))


def _known_date(last_modified: datetime | None, today: date) -> date:
    if last_modified is None:
        return today
    lm = last_modified if last_modified.tzinfo else last_modified.replace(tzinfo=timezone.utc)
    return lm.astimezone(timezone.utc).date()


def _ymd(s: str) -> date | None:
    try:
        return date(int(s[:4]), int(s[4:6]), int(s[6:8]))
    except (ValueError, IndexError):
        return None


def _rows(zf: zipfile.ZipFile, member: str):
    with zf.open(member) as f:
        r = csv.reader(io.TextIOWrapper(f, "utf-8", errors="replace", newline=""), delimiter="\t",
                       quoting=csv.QUOTE_NONE)
        header = next(r, None)
        if header is None:
            return
        ix = {c: i for i, c in enumerate(header)}
        for row in r:
            yield ix, row


def read_zip(path: Path) -> list[dict]:
    """One dict per original 10-K / 10-KT in the zip, with its label and sentence."""
    csv.field_size_limit(1 << 30)
    with zipfile.ZipFile(path) as zf:
        subs = {}
        for ix, row in _rows(zf, "sub.tsv"):
            if row[ix["form"]] not in FORMS:
                continue
            filed = _ymd(row[ix["filed"]])
            if filed is None:
                continue
            subs[row[ix["adsh"]]] = {"adsh": row[ix["adsh"]], "cik": int(row[ix["cik"]]), "form": row[ix["form"]],
                                     "period": _ymd(row[ix["period"]]), "filed": filed,
                                     "name": " | ".join(x for x in (row[ix["name"]], row[ix["former"]] if "former" in ix else "") if x)}
        texts: dict[str, list[str]] = {}
        readable: set[str] = set()          # a consolidated text block was read (review C4)
        for ix, row in _rows(zf, "txt.tsv"):
            a = row[ix["adsh"]]
            if a not in subs or row[ix["dimn"]] not in ("0", "") or row[ix["coreg"]]:
                continue
            v = row[ix["value"]] if len(row) > ix["value"] else ""
            if v.strip() and row[ix["tag"]].lower().endswith("textblock"):
                readable.add(a)
            if _SD.search(v):
                texts.setdefault(a, []).append(v)
    for a, s in subs.items():
        s["label"], s["sentence"] = classify(texts.get(a, []), s["name"])
        if s["label"] == "none" and a not in readable:
            s["label"] = "unreadable"
    return list(subs.values())


def read_sic(path: Path) -> list[dict]:
    """One dict per submission in the zip's `sub` table with a SIC of 1-9999 (M13 item 3), any form.
    Anything else is no reading, so the company stays unknown."""
    out = []
    with zipfile.ZipFile(path) as zf:
        for ix, row in _rows(zf, "sub.tsv"):
            raw = row[ix["sic"]].strip() if "sic" in ix and len(row) > ix["sic"] else ""
            filed = _ymd(row[ix["filed"]])
            if not raw.isdigit() or not 1 <= int(raw) <= 9999 or filed is None:     # a 4-digit code (review C3)
                continue
            out.append({"adsh": row[ix["adsh"]], "cik": int(row[ix["cik"]]), "sic": int(raw),
                        "form": row[ix["form"]], "filed": filed})
    return out


def load_zip(con: duckdb.DuckDBPyConnection, path: Path, name: str, sha: str,
             last_modified: datetime | None, today: date | None = None) -> int:
    """Load one zip. Returns the 10-Ks new to the table. Two parts, each with its own ledger:
    going-concern readings (fsn_files, PARSER) and SIC readings (fsn_sic_files, SIC_PARSER, M13
    item 3). A part the ledger already holds for these bytes is skipped. Other bytes, including
    earlier bytes published again, add a reading per 10-K for that publication; the screen reads,
    per 10-K, the newest one public by as_of. One transaction: a failed load leaves no partial rows."""
    today = today or date.today()
    gc_done = bool(con.execute("SELECT 1 FROM fsn_files WHERE name = ? AND sha256 = ? AND parser = ?",
                               [name, sha, PARSER]).fetchall())
    lo, hi = file_period(name)
    known = _known_date(last_modified, today)
    lm_ts = (last_modified.astimezone(timezone.utc).replace(tzinfo=None)
             if last_modified and last_modified.tzinfo else last_modified)
    published = lm_ts or datetime.now(timezone.utc).replace(tzinfo=None)
    if gc_done and lm_ts is None:
        # The bytes on file, loaded before SIC readings existed, with no Last-Modified: their SIC
        # readings take that load's own publication time and its UTC day, from these exact bytes
        # (their going-concern reading, else the ledger's load time for them), never another
        # hash's date nor a new one (review M13-3a C2, C4).
        prior = con.execute("""
            SELECT coalesce((SELECT max(published_at) FROM going_concern_readings WHERE sha256 = $sha AND fsn_file = $name),
                            (SELECT timezone('UTC', CAST(loaded_at AS TIMESTAMPTZ)) FROM fsn_files   -- stored local, read as UTC
                             WHERE name = $name AND sha256 = $sha))""", {"sha": sha, "name": name}).fetchall()[0][0]
        if prior is not None:
            published, known = prior, prior.date()
    # One SIC ledger row per publication of these bytes (review C5): a republication of earlier
    # bytes is new, the same publication read again is not.
    sic_done = bool(con.execute("SELECT 1 FROM fsn_sic_files WHERE name = ? AND sha256 = ? AND published_at = ? AND parser = ?",
                                [name, sha, published, SIC_PARSER]).fetchall())
    if gc_done and sic_done:
        return 0
    n = 0
    con.begin()
    try:
        if not gc_done:
            recs = read_zip(path)
            tbl = pa.table({
                "adsh": [r["adsh"] for r in recs], "cik": pa.array([r["cik"] for r in recs], pa.int32()),
                "form": [r["form"] for r in recs], "period": pa.array([r["period"] for r in recs], pa.date32()),
                "filed": pa.array([r["filed"] for r in recs], pa.date32()), "label": [r["label"] for r in recs],
                "sentence": pa.array([r["sentence"] for r in recs], pa.string())})
            con.register("gc_new", tbl)
            before = con.execute("SELECT count(*) FROM going_concern").fetchall()[0][0]
            con.execute("""INSERT INTO going_concern SELECT adsh, cik, form, period, filed FROM gc_new
                           ON CONFLICT (adsh) DO NOTHING""")
            n = con.execute("SELECT count(*) FROM going_concern").fetchall()[0][0] - before
            # One reading per 10-K and per zip bytes, public from those bytes' date (review C1): a later
            # republication with a different reading never inherits an earlier date. The same bytes
            # read by a new PARSER replace their own reading, keeping its date.
            # One reading per 10-K per publication of these bytes (review re-check C5): the same bytes
            # published again after other bytes count again from their new time, and two versions on
            # one day are ordered by their time, not their hash.
            con.execute("""
                INSERT INTO going_concern_readings
                SELECT adsh, ?, ?::TIMESTAMP, ?, ?, label, sentence, greatest(filed, ?::DATE) FROM gc_new
                ON CONFLICT (adsh, sha256, published_at) DO UPDATE SET
                    label = excluded.label, sentence = excluded.sentence, parser = excluded.parser""",
                        [sha, published, name, PARSER, known])
            con.unregister("gc_new")
            con.execute("""
                INSERT INTO fsn_files VALUES (?, ?, ?, ?, ?, ?, ?, ?, current_timestamp)
                ON CONFLICT (name) DO UPDATE SET sha256 = excluded.sha256, last_modified = excluded.last_modified,
                    known_date = least(fsn_files.known_date, excluded.known_date), parser = excluded.parser,
                    tenk = excluded.tenk, loaded_at = excluded.loaded_at""",
                        [name, lo, hi, sha, lm_ts, known, PARSER, len(recs)])
        if not sic_done:
            # SIC readings (M13 item 3): the same publication rule as the going-concern readings.
            sics = read_sic(path)
            con.register("sic_new", pa.table({
                "adsh": [r["adsh"] for r in sics], "cik": pa.array([r["cik"] for r in sics], pa.int32()),
                "sic": pa.array([r["sic"] for r in sics], pa.int32()), "form": [r["form"] for r in sics],
                "filed": pa.array([r["filed"] for r in sics], pa.date32())}))
            con.execute("""
                INSERT INTO filing_sic
                SELECT adsh, cik, sic, form, filed, ?, ?::TIMESTAMP, ?, greatest(filed, ?::DATE) FROM sic_new
                ON CONFLICT (adsh, sha256, published_at) DO UPDATE SET sic = excluded.sic""",
                        [sha, published, name, known])
            con.unregister("sic_new")
            con.execute("""INSERT INTO fsn_sic_files VALUES (?, ?, ?::TIMESTAMP, ?, ?, current_timestamp)
                           ON CONFLICT (name, sha256, published_at) DO UPDATE SET parser = excluded.parser,
                               rows = excluded.rows, loaded_at = excluded.loaded_at""",
                        [name, sha, published, SIC_PARSER, len(sics)])
        con.commit()
    except BaseException:
        con.rollback()
        raise
    return n


@dataclass
class IngestStats:
    loaded: int = 0             # zips loaded (new bytes or a new PARSER)
    skipped: int = 0            # zips already loaded with these bytes
    tenk: int = 0               # 10-Ks new to the table


def ingest(con: duckdb.DuckDBPyConnection, client, raw_dir: Path, limit: int | None = None,
           keep_raw: bool = False, log: Callable[..., None] = print) -> IngestStats:
    """List SEC's zips; load each not yet loaded with this PARSER, oldest first, and ask again for
    the RECHECK newest loaded ones (SEC republishes recent files). Raw zips are deleted after
    loading unless keep_raw. Manual: not part of `ingest all` or any schedule."""
    links = zip_links(client.get(PAGE_URL).decode("utf-8", "replace"))
    done = {n for (n,) in con.execute("""
        SELECT DISTINCT f.name FROM fsn_files f JOIN fsn_sic_files s ON s.name = f.name AND s.sha256 = f.sha256
        WHERE f.parser = ? AND s.parser = ?""", [PARSER, SIC_PARSER]).fetchall()}
    recheck = {n for n, _ in [l for l in links if l[0] in done][-RECHECK:]}
    s = IngestStats()
    for name, url in links:
        if name in done and name not in recheck:
            s.skipped += 1
            continue
        if limit is not None and s.loaded >= limit:
            break
        dest = raw_dir / f"{name}.zip"
        meta = client.download(url, dest, force=name not in done)
        if not meta.get("changed", True):
            have = con.execute("SELECT sha256 FROM fsn_files WHERE name = ?", [name]).fetchall()
            if have and have[0][0] == meta.get("sha256"):
                s.skipped += 1
                continue
            # A 304 for bytes never committed (a run died after the download; review C2).
            meta = client.download(url, dest, force=True)
        lm = email.utils.parsedate_to_datetime(meta["last_modified"]) if meta.get("last_modified") else None
        same = con.execute("""SELECT 1 FROM fsn_files f JOIN fsn_sic_files s ON s.name = f.name AND s.sha256 = f.sha256
                              WHERE f.name = ? AND f.sha256 = ? AND f.parser = ? AND s.parser = ?""",
                           [name, meta["sha256"], PARSER, SIC_PARSER]).fetchall() != []
        try:
            n = load_zip(con, Path(meta["path"]), name, meta["sha256"], lm)
        except BaseException:
            # The validators describe bytes that never loaded: drop them, so the retry fetches
            # in full instead of trusting a 304 (review C2).
            dest.with_name(dest.name + ".meta.json").unlink(missing_ok=True)
            Path(meta["path"]).unlink(missing_ok=True)
            raise
        if not keep_raw:
            Path(meta["path"]).unlink(missing_ok=True)
        if same:
            s.skipped += 1
            continue
        s.loaded += 1
        s.tenk += n
        log(f"fsn {name}: {n:,} new 10-Ks")
    return s
