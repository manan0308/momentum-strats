#!/usr/bin/env python3
"""Extract what NSE's 67 demerger circulars actually state, for round-3 input.

    python3 "...parse_demerger_circulars.py"          # dry run (the default)
    python3 "...parse_demerger_circulars.py" --live   # write the factors CSV

    -> data/db/all_market_demerger_factors.csv
       (symbol, date, factor, method, circular_ref, confidence)

THE HEADLINE, BEFORE THE CODE
-----------------------------
**Not one of the 67 circulars states a price-adjustment factor.** The word does not
appear in any of them. That is not a parsing failure, it is what these documents are:
they are Futures & Options *contract* adjustment circulars, and for a demerger NSE
does not publish a cash-market price factor at all. The circulars say so themselves —
"Based on the price determined after opening of the cash market on <ex-date>, three
in-the-money strikes..." The ex-price is discovered by the market, not decreed.

So this script does not pretend to yield factors. It yields what the circulars really
carry, which is still worth having:

    ex-date / record date   the exact day the value left the parent, which lets round 3
                            CLASSIFY an unexplained move as a demerger rather than snap
                            it to a wrong clean ratio
    entitlement ratio       N shares of a NEW company per M held — records the event,
                            but is NOT a price factor: the price effect depends on what
                            fraction of the parent's value went with the business, which
                            no circular states
    share consolidation     the one case that IS mechanical — where the parent's OWN
                            shares are consolidated or their face value changed

Only the last is a real factor, and in these 67 it occurs once (L&T, 2004), where it
is co-dated with the UltraTech demerger, so even there a single factor does not
describe the day. It is emitted at ``confidence=low`` with ``method=composite`` and
must not be applied blind.

THE CROSS-REFERENCE THAT WAS ASKED FOR
--------------------------------------
QC §2b's 60 `unrepaired_move_of_other_size` rows are **not demergers**: 32 splits and
28 bonuses, zero mentioning a scheme of arrangement. Their panel factors sit a median
11.3% from the official ratio — the price-band signature, not a composite event — so
`band_aware_confirm.py` and the status filter in `apply_official_ca_fixes.plan_fixes`
are what govern them. This file covers 0 of the 60, and the run prints that.

FORMATS
-------
The download folder is named `..._pdfs` but holds both Word-exported `.htm` (the older
circulars) and real `.pdf`. HTML is parsed with the stdlib `html.parser`; PDFs go
through `pdftotext -layout`, falling back to `pypdf` when the binary is absent.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Final

import pandas as pd
from html.parser import HTMLParser

# data/94-26 backtest data/pipeline/ -> data/
DATA: Final[Path] = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DATA))
from ops_safety import atomic_csv, refresh_lock  # noqa: E402

DB: Final[Path] = DATA / "db"
QC: Final[Path] = DATA / "94-26 backtest data" / "qc"

CIRCULAR_DIR: Final[Path] = QC / "raw" / "nse_demerger_circular_pdfs"
CIRCULAR_INDEX: Final[Path] = QC / "normalized" / "nse_demerger_scheme_adjustment_circulars.csv"
RECALL: Final[Path] = QC / "out" / "recall_detail.csv"
PANEL: Final[Path] = DB / "all_market_pit.parquet"

OUT: Final[Path] = DB / "all_market_demerger_factors.csv"

OUT_COLUMNS: Final[tuple[str, ...]] = (
    "symbol", "date", "factor", "method", "circular_ref", "confidence",
    "date_kind", "entitlement", "subject", "source_file",
)

PDF_TIMEOUT_S: Final[int] = 30

MONTHS: Final[str] = ("January|February|March|April|May|June|July|August|September|"
                      "October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec")

# Two vintages of date formatting share the archive:
#   "Ex-date : December 18, 2006"          the older Word circulars
#   "Ex-date & effective date 06-JAN-2025" the modern PDF template, sometimes with a
#                                          weekday in front ("Friday 05-December-2025")
DATE_FORMS: Final[str] = (rf"(?:{MONTHS})\s+\d{{1,2}},?\s+\d{{4}}"
                          rf"|\d{{1,2}}[\-\s](?:{MONTHS})[\-\s]\d{{4}}")

# The label can appear several times before the one that actually carries a date —
# L&T's circular says "on the Record Date will be issued" long before it states the
# date — so these are scanned with finditer and the first match that parses wins.
RE_EX_DATE: Final[re.Pattern[str]] = re.compile(
    rf"ex[\s\-–]?date\b[\s\S]{{0,60}}?({DATE_FORMS})", re.I)
RE_RECORD_DATE: Final[re.Pattern[str]] = re.compile(
    rf"record\s+date\b[\s\S]{{0,80}}?({DATE_FORMS})", re.I)
# "...has fixed May 27, 2004 as the Record Date" — the date leads instead of trailing
RE_RECORD_DATE_LEADING: Final[re.Pattern[str]] = re.compile(
    rf"({DATE_FORMS})\s+(?:has been fixed |as )?(?:the )?['\"]?record\s+date", re.I)
# L&T's 2004 circular puts ~180 characters of subordinate clause between "Record Date"
# and the date itself, so neither windowed pattern reaches it. "fixed as <date>" is
# specific enough to match across any amount of intervening prose.
RE_FIXED_AS_DATE: Final[re.Pattern[str]] = re.compile(
    rf"fixed\s+(?:as\s+)?({DATE_FORMS})", re.I)

# a share consolidation / face-value change of the PARENT's own shares — the only
# mechanically derivable price factor a demerger circular ever carries
RE_CONSOLIDATION: Final[re.Pattern[str]] = re.compile(
    r"one\s+equity\s+share\s+of\s+the\s+(?:demerged|resulting)\s+company[\s\S]{0,90}?"
    r"for\s+every\s+(\w+)\s+equity\s+shares?", re.I)
# entitlement in a NEW company: records the event, gives no price factor
RE_ENTITLEMENT_RATIO: Final[re.Pattern[str]] = re.compile(
    r"\bratio\s+of\s+(\d+)\s*[:\-]\s*(\d+)", re.I)
RE_ENTITLEMENT_WORDS: Final[re.Pattern[str]] = re.compile(
    r"for\s+every\s+(\w+)\s+(?:\(\d+\)\s+)?equity\s+shares?", re.I)
RE_ADJUSTMENT_FACTOR: Final[re.Pattern[str]] = re.compile(
    r"adjust\w*\s+factor[^0-9]{0,40}([0-9]+(?:\.[0-9]+)?)", re.I)

NUMBER_WORDS: Final[dict[str, int]] = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
}

# "in the security ZEETELE", "contracts of GRASIM", "the security L&T"
RE_SYMBOL: Final[tuple[re.Pattern[str], ...]] = (
    re.compile(r"(?:corporate\s+action\s+in\s+the\s+)?security\s+([A-Z][A-Z0-9&\-]{1,14})\b"),
    re.compile(r"contracts?\s+(?:of|on|in)\s+(?:the\s+underlying\s+)?([A-Z][A-Z0-9&\-]{1,14})\b"),
    re.compile(r"underlying\s+([A-Z][A-Z0-9&\-]{1,14})\b"),
    re.compile(r"\(([A-Z][A-Z0-9&\-]{1,14})\)"),
)
# tokens the symbol patterns pick up that are words, not tickers
SYMBOL_STOPWORDS: Final[frozenset[str]] = frozenset({
    "NSE", "NSCCL", "F&O", "CM", "SEBI", "LTD", "LIMITED", "THE", "AND", "FOR", "ALL",
    "GTC", "GTD", "NA", "RS", "INR", "I", "II", "III", "A", "B", "C", "T", "PS03", "PS04",
    "FAOP", "CMPT", "SURV", "CIRCULAR", "SUBJECT", "DATE", "EX", "NIL", "ONE", "TWO",
})


def log(msg: str) -> None:
    print(msg, flush=True)


# --------------------------------------------------------------------------- #
# text extraction
# --------------------------------------------------------------------------- #
class _TextExtractor(HTMLParser):
    """Visible text from Word-exported HTML, skipping style/script/xml islands."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._buf: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: object) -> None:
        if tag in ("script", "style", "xml"):
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "xml"):
            self._skip = max(0, self._skip - 1)

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self._buf.append(data)

    @property
    def text(self) -> str:
        return " ".join("".join(self._buf).split())


def extract_html(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("cp1252", "utf-8", "latin-1"):
        try:
            s = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        s = raw.decode("cp1252", errors="replace")
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    parser = _TextExtractor()
    parser.feed(s)
    return parser.text


def extract_pdf(path: Path) -> str:
    if shutil.which("pdftotext"):
        try:
            proc = subprocess.run(["pdftotext", "-layout", str(path), "-"],
                                  capture_output=True, text=True, timeout=PDF_TIMEOUT_S)
            if proc.returncode == 0 and proc.stdout.strip():
                return " ".join(proc.stdout.split())
            log(f"  note: pdftotext returned {proc.returncode} on {path.name}, "
                "falling back to pypdf")
        except subprocess.TimeoutExpired:
            log(f"  note: pdftotext timed out on {path.name}, falling back to pypdf")
    try:
        import pypdf
    except ImportError as exc:
        raise SystemExit(
            f"cannot read {path.name}: pdftotext unavailable or failed and pypdf is not "
            f"installed ({exc})") from exc
    reader = pypdf.PdfReader(str(path))
    return " ".join(" ".join((p.extract_text() or "") for p in reader.pages).split())


def extract_text(path: Path) -> str:
    return extract_pdf(path) if path.suffix.lower() == ".pdf" else extract_html(path)


# --------------------------------------------------------------------------- #
# field extraction
# --------------------------------------------------------------------------- #
def _parse_date(raw: str) -> pd.Timestamp | None:
    cleaned = re.sub(r"\s+", " ", raw.replace(",", " ").replace("-", " ")).strip()
    # "07 APRIL 2025" and "December 18 2006" both parse day-first without ambiguity
    # here because the month is always spelled, never numeric.
    stamp = pd.to_datetime(cleaned, errors="coerce", dayfirst=True)
    if pd.isna(stamp):
        return None
    stamp = pd.Timestamp(stamp)
    # a circular archive spanning 1994-2026; anything outside that is a misparse
    if not pd.Timestamp("1994-01-01") <= stamp <= pd.Timestamp("2030-12-31"):
        return None
    return stamp


def _first_parsed(pattern: re.Pattern[str], text: str) -> pd.Timestamp | None:
    """First occurrence of `pattern` whose captured date actually parses."""
    for m in pattern.finditer(text):
        stamp = _parse_date(m.group(1))
        if stamp is not None:
            return stamp
    return None


def find_dates(text: str) -> tuple[pd.Timestamp | None, pd.Timestamp | None]:
    ex = _first_parsed(RE_EX_DATE, text)
    record = None
    for pattern in (RE_RECORD_DATE, RE_RECORD_DATE_LEADING, RE_FIXED_AS_DATE):
        record = _first_parsed(pattern, text)
        if record is not None:
            break
    return ex, record


def find_symbol(text: str, known: set[str] | None) -> str | None:
    """The traded ticker the circular is about, validated against the panel if given."""
    candidates: list[str] = []
    for pattern in RE_SYMBOL:
        for m in pattern.finditer(text):
            token = m.group(1).strip().upper()
            if token in SYMBOL_STOPWORDS or len(token) < 2:
                continue
            candidates.append(token)
    if not candidates:
        return None
    if known:
        for token in candidates:
            if token in known:
                return token
        return None
    return candidates[0]


@dataclass(frozen=True)
class Extracted:
    """Everything one circular yields, factor or not."""

    symbol: str | None
    date: pd.Timestamp | None
    date_kind: str
    factor: float | None
    method: str
    confidence: str
    entitlement: str
    circular_ref: str
    subject: str
    source_file: str


def parse_one(path: Path, ref: str, subject: str, known: set[str] | None) -> Extracted:
    text = extract_text(path)
    ex, record = find_dates(text)
    date, kind = (ex, "ex_date") if ex is not None else (record, "record_date")
    if date is None:
        kind = "none"
    symbol = find_symbol(text, known)

    entitlement = ""
    m = RE_ENTITLEMENT_RATIO.search(text)
    if m:
        entitlement = f"{m.group(1)}:{m.group(2)}"
    else:
        m = RE_ENTITLEMENT_WORDS.search(text)
        if m:
            word = m.group(1).strip().lower()
            n = NUMBER_WORDS.get(word)
            entitlement = f"1:{n}" if n else f"1 per {word}"

    # a stated adjustment factor would be the ideal case — none of the 67 has one,
    # but the branch stays so a future circular batch is picked up rather than ignored
    m = RE_ADJUSTMENT_FACTOR.search(text)
    if m:
        return Extracted(symbol, date, kind, float(m.group(1)), "stated_adjustment_factor",
                         "high", entitlement, ref, subject, path.name)

    # the parent's own shares consolidated: mechanically a price factor
    m = RE_CONSOLIDATION.search(text)
    if m:
        word = m.group(1).strip().lower()
        n = NUMBER_WORDS.get(word)
        if n:
            composite = bool(RE_ENTITLEMENT_WORDS.search(text) or RE_ENTITLEMENT_RATIO.search(text))
            return Extracted(
                symbol, date, kind, 1.0 / n,
                "composite" if composite else "share_consolidation",
                "low" if composite else "high",
                entitlement or f"consolidation 1 per {n}", ref, subject, path.name)

    if entitlement:
        return Extracted(symbol, date, kind, None, "entitlement_only", "low",
                         entitlement, ref, subject, path.name)
    if date is not None:
        return Extracted(symbol, date, kind, None, "date_only", "low", "", ref,
                         subject, path.name)
    return Extracted(symbol, None, "none", None, "unparsed", "low", "", ref,
                     subject, path.name)


# --------------------------------------------------------------------------- #
def load_index() -> dict[str, tuple[str, str]]:
    """circular_number -> (display ref, subject), from the normalised index."""
    if not CIRCULAR_INDEX.exists():
        return {}
    idx = pd.read_csv(CIRCULAR_INDEX, dtype=str)
    out: dict[str, tuple[str, str]] = {}
    for _, r in idx.iterrows():
        num = str(r.get("circular_number", "")).strip()
        if num:
            out[num] = (str(r.get("circular_display_no", num)), str(r.get("subject", "")))
    return out


def known_symbols() -> set[str] | None:
    if not PANEL.exists():
        log("note: panel absent — symbols will not be validated against it")
        return None
    panel = pd.read_parquet(PANEL, columns=["symbol"])
    return set(panel["symbol"].astype(str).str.upper().unique())


def cross_reference(rows: pd.DataFrame) -> None:
    """How many of QC §2b's 60 misses this file supplies a usable factor for."""
    if not RECALL.exists():
        log("\n(qc/out/recall_detail.csv absent — §2b cross-reference skipped)")
        return
    rec = pd.read_csv(RECALL)
    rec["ex_date"] = pd.to_datetime(rec["ex_date"])
    misses = rec[rec["status"] == "unrepaired_move_of_other_size"].copy()

    usable = rows[rows["factor"].notna() & (rows["confidence"] == "high")]
    keys = {(str(s).upper(), pd.Timestamp(d)) for s, d in
            zip(usable["symbol"], usable["date"]) if pd.notna(d)}
    # allow a few sessions of slack between a circular's stated ex-date and the panel's
    covered = 0
    for sym, ex in zip(misses["symbol"], misses["ex_date"]):
        if any(s == str(sym).upper() and abs((d - ex).days) <= 5 for s, d in keys):
            covered += 1

    is_demerger = misses["ratio_details"].astype(str).str.contains(
        "demerg|arrangement|scheme", case=False, na=False)
    log(f"\ncross-reference against QC §2b ({len(misses)} `unrepaired_move_of_other_size`):")
    log(f"  of those, action types: "
        + ", ".join(f"{k} {v}" for k, v in misses['action_type'].value_counts().items()))
    log(f"  mentioning a demerger / scheme of arrangement   {int(is_demerger.sum())}")
    log(f"  now covered by a usable official factor here    {covered}")
    log("  Reading: the §2b misses are splits and bonuses, not demergers. Their panel "
        "factors sit ~11% from the official ratio, which is the price-band signature "
        "(see band_aware_confirm.py), so this file is not the instrument for them.")


def _run(args: argparse.Namespace) -> int:
    mode = "LIVE" if args.live else "DRY RUN"

    if not CIRCULAR_DIR.exists():
        raise SystemExit(f"circular folder missing: {CIRCULAR_DIR}")
    files = sorted(f for f in CIRCULAR_DIR.iterdir() if f.is_file())
    if not files:
        raise SystemExit(f"no circulars in {CIRCULAR_DIR}")

    index = load_index()
    known = known_symbols()
    suffixes = pd.Series([f.suffix.lower() for f in files]).value_counts().to_dict()
    log(f"{mode}: {len(files)} circulars {suffixes}")

    rows: list[dict[str, object]] = []
    for f in files:
        num = f.stem
        ref, subject = index.get(num, (num, ""))
        rows.append(asdict(parse_one(f, ref, subject, known)))

    out = pd.DataFrame(rows)
    out = out.reindex(columns=list(OUT_COLUMNS))
    out = out.sort_values(["date", "symbol"], kind="stable", na_position="last").reset_index(drop=True)

    log(f"\nparse yield over {len(out)} circulars:")
    for method, n in out["method"].value_counts().items():
        log(f"  {method:<26} {n:>3}")
    log(f"\n  symbol identified            {int(out['symbol'].notna().sum()):>3}/{len(out)}")
    log(f"  ex-date or record date        {int(out['date'].notna().sum()):>3}/{len(out)}")
    log(f"  entitlement ratio recorded    {int((out['entitlement'] != '').sum()):>3}/{len(out)}")
    log(f"  A PRICE FACTOR                {int(out['factor'].notna().sum()):>3}/{len(out)}"
        f"  (of which usable unblended: "
        f"{int((out['factor'].notna() & (out['confidence'] == 'high')).sum())})")

    factored = out[out["factor"].notna()]
    if len(factored):
        log("\n  the factor-bearing circulars:")
        for _, r in factored.iterrows():
            when = f"{r['date']:%Y-%m-%d}" if pd.notna(r["date"]) else "(no date)"
            log(f"    {str(r['symbol']):<12} {when} factor {r['factor']:g} "
                f"[{r['method']}, {r['confidence']}] {r['circular_ref']}")
            log(f"      {str(r['subject'])[:120]}")

    cross_reference(out)

    if not args.live:
        log(f"\nDRY RUN complete — {OUT.name} NOT written.")
        return 0

    atomic_csv(out, OUT, index=False, date_format="%Y-%m-%d")
    log(f"\nLIVE: wrote {OUT} ({len(out)} rows)")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--live", action="store_true",
                   help="write the factors CSV; without it nothing is written")
    args = p.parse_args()
    if not args.live:
        return _run(args)
    with refresh_lock(DB / ".refresh.lock"):
        return _run(args)


if __name__ == "__main__":
    raise SystemExit(main())
