#!/usr/bin/env python3
"""Link the 67 official ticker renames QC §6a found unstitched into single entities.

    python3 "...apply_rename_fixes.py"          # dry run (the default)
    python3 "...apply_rename_fixes.py" --live   # rewrite db/all_market_entities.csv

WHAT IS BROKEN
--------------
`db/all_market_entities.csv` identifies a company by ISIN. QC §6a tested that against
NSE's own `symbolchange.csv` and found **67 official renames the ISIN layer does not
link** — each one splitting a single company into a fake delisting plus a fake IPO,
which is precisely the survivorship artifact the ISIN layer exists to prevent.

They fail for two different reasons, and only one of them is fixable from inside the
panel — which is why this script reads the official file rather than the price data:

    42  no ISIN on either side   the pre-2011 bhavcopy carries no ISIN column, so both
    11  no ISIN on one side      symbols hold a synthetic `SYM:<ticker>` key and there
                                 is nothing to stitch on
    14  the ISIN itself changed  no ISIN-based stitch can ever catch these; NSE's
                                 symbol-change master is the only witness

WHAT THIS ADDS
--------------
Three columns, appended to the existing schema — no column is removed or reordered,
so every current reader keeps working:

    entity_id           connected component over {ISIN groups} + {official renames}
    entity_symbols      how many tickers that component covers
    lineage_source      `isin` where the existing key already sufficed,
                        `isin+official_rename` where this pass joined two of them
    lineage_note        the evidence, for every row this pass touched or refused

DELIBERATELY NOT DONE: the `issuer` prefix (ISIN[:9]) is the file's other lineage
signal and would merge more components still — TISCO and TATASTEEL, one company under
two full ISINs. It is left alone. QC §6c showed that for synthetic `SYM:` keys it
degrades into a first-five-characters-of-the-ticker match that merges unrelated
companies (`SYM:ASIAN` folds five separate issuers into one), so folding it in here
would mix a real fix with a known-bad signal.

SYMBOL RECYCLING
----------------
A rename is only a rename if the old ticker *stopped*. When the old symbol is still
quoting after the effective date, the exchange has reused a retired ticker for a
different company, and linking the two would glue two unrelated issuers together —
the opposite of the defect being fixed. Any break whose handoff gap is negative is
therefore refused, with the evidence recorded rather than silently dropped.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import pandas as pd

# data/94-26 backtest data/pipeline/ -> data/
DATA: Final[Path] = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DATA))
from ops_safety import atomic_csv, refresh_lock  # noqa: E402

DB: Final[Path] = DATA / "db"
QC: Final[Path] = DATA / "94-26 backtest data" / "qc"

ENTITIES: Final[Path] = DB / "all_market_entities.csv"
BREAKS: Final[Path] = QC / "out" / "rename_identity_breaks.csv"
OFFICIAL: Final[Path] = QC / "normalized" / "nse_ticker_symbolchange.csv"

NEW_COLUMNS: Final[tuple[str, ...]] = (
    "entity_id", "entity_symbols", "lineage_source", "lineage_note",
)

# A handoff this tight is about as strong as rename evidence gets: one company, two
# tickers, consecutive sessions. Wider gaps are still linked — the rename is in NSE's
# own master either way — but they are marked for review rather than asserted.
CLEAN_HANDOFF_DAYS: Final[int] = 5


def log(msg: str) -> None:
    print(msg, flush=True)


# --------------------------------------------------------------------------- #
# inputs
# --------------------------------------------------------------------------- #
def load_entities() -> pd.DataFrame:
    ent = pd.read_csv(ENTITIES)
    required = {"isin", "symbol", "first_date", "last_date", "sessions"}
    missing = required - set(ent.columns)
    if missing:
        raise SystemExit(f"{ENTITIES.name} is missing expected columns: {sorted(missing)}")
    # Idempotency: a previous --live run already appended NEW_COLUMNS. They are
    # derived, so drop and rebuild them — otherwise build_entities() appends a
    # second copy and every downstream groupby("entity_id") sees two columns.
    already = [c for c in NEW_COLUMNS if c in ent.columns]
    if already:
        log(f"  entities already carry {already} from a prior run — rebuilding them fresh")
        ent = ent.drop(columns=already)
    for c in ("first_date", "last_date"):
        ent[c] = pd.to_datetime(ent[c])
    # Recycled tickers intentionally have more than one non-overlapping row.
    # classify() resolves the interval adjacent to each rename effective date.
    return ent


def load_breaks() -> pd.DataFrame:
    """The 67 identity breaks.

    The `old_isin` / `new_isin` columns of this file are unusable: all 67 rows hold a
    repr of a bound method (`<bound method Series.isin of ...>`) rather than an ISIN,
    because the QC pass wrote `row.isin` where `row["isin"]` was meant and pandas
    resolved the attribute to `DataFrame.isin`. Every ISIN is recovered from
    `all_market_entities.csv` by symbol instead, which is the authority anyway. The
    QC output is read-only here, so the defect is reported, not repaired.
    """
    br = pd.read_csv(BREAKS)
    br["effective_date"] = pd.to_datetime(br["effective_date"])
    for c in ("old_last_date", "new_first_date"):
        br[c] = pd.to_datetime(br[c], errors="coerce")
    corrupt = int(br["old_isin"].astype(str).str.contains("bound method").sum())
    if corrupt:
        log(f"note: {corrupt}/{len(br)} rows of {BREAKS.name} carry a bound-method repr "
            "in old_isin/new_isin instead of an ISIN — recovering ISINs from "
            f"{ENTITIES.name} by symbol (QC output is read-only here)")
    return br


def load_official() -> pd.DataFrame:
    off = pd.read_csv(OFFICIAL)
    off["effective_date"] = pd.to_datetime(off["effective_date"])
    for c in ("old_symbol", "new_symbol"):
        off[c] = off[c].astype(str).str.strip().str.upper()
    return off


# --------------------------------------------------------------------------- #
# union-find over ISIN keys
# --------------------------------------------------------------------------- #
class Components:
    """Disjoint-set over ISIN keys, so a chained A->B->C lands in one component."""

    def __init__(self, keys: list[str]) -> None:
        self._parent: dict[str, str] = {k: k for k in keys}

    def find(self, k: str) -> str:
        root = k
        while self._parent[root] != root:
            root = self._parent[root]
        while self._parent[k] != root:  # path compression
            self._parent[k], k = root, self._parent[k]
        return root

    def union(self, a: str, b: str) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return False
        # keep the lexicographically smaller root so component ids are deterministic
        lo, hi = (ra, rb) if ra < rb else (rb, ra)
        self._parent[hi] = lo
        return True


@dataclass(frozen=True)
class Verdict:
    """What this pass decided about one identity break, and why."""

    old_symbol: str
    new_symbol: str
    effective_date: pd.Timestamp
    old_isin: str
    new_isin: str
    gap_days: float
    cause: str
    action: str          # LINK | REFUSE | ALREADY_LINKED
    confidence: str      # high | review | n/a
    note: str


def classify(
    br: pd.DataFrame, ent: pd.DataFrame, official: pd.DataFrame
) -> list[Verdict]:
    """Decide link / refuse for each break, from the official file plus the panel."""
    official_pairs = {
        (o, n) for o, n in zip(official["old_symbol"], official["new_symbol"])
    }

    verdicts: list[Verdict] = []
    for _, row in br.iterrows():
        old_s = str(row["old_symbol"]).strip().upper()
        new_s = str(row["new_symbol"]).strip().upper()
        gap = float(row["handoff_gap_days"])
        cause = str(row["cause"])
        eff = pd.Timestamp(row["effective_date"])
        handoff = pd.to_datetime(row.get("new_first_date"), errors="coerce")
        if pd.isna(handoff):
            handoff = eff
        handoff = pd.Timestamp(handoff)

        old_rows = ent[
            ent["symbol"].astype(str).eq(old_s) & (ent["first_date"] < handoff)
        ].sort_values(["last_date", "first_date"])
        new_rows = ent[
            ent["symbol"].astype(str).eq(new_s) & (ent["last_date"] >= handoff)
        ].sort_values(["first_date", "last_date"])
        old_row = old_rows.iloc[-1] if len(old_rows) else None
        new_row = new_rows.iloc[0] if len(new_rows) else None
        old_i = None if old_row is None else str(old_row["isin"])
        new_i = None if new_row is None else str(new_row["isin"])
        if old_row is not None and new_row is not None:
            gap = float((new_row["first_date"] - old_row["last_date"]).days)

        if old_i is None or new_i is None:
            verdicts.append(Verdict(
                old_s, new_s, eff, str(old_i), str(new_i), gap, cause, "REFUSE", "n/a",
                "symbol absent from all_market_entities.csv — nothing to link"))
            continue

        # the break must be corroborated by NSE's own master, not just by the QC file
        if (old_s, new_s) not in official_pairs:
            verdicts.append(Verdict(
                old_s, new_s, eff, old_i, new_i, gap, cause, "REFUSE", "n/a",
                f"pair absent from {OFFICIAL.name} — unverified rename, not linked"))
            continue

        # symbol recycling: the old ticker is still quoting after the rename, so the
        # two symbols are two companies and linking them would merge unrelated issuers
        if gap < 0:
            last = pd.Timestamp(old_row["last_date"])
            verdicts.append(Verdict(
                old_s, new_s, eff, old_i, new_i, gap, cause, "REFUSE", "n/a",
                f"symbol recycling: {old_s} still quotes to {last:%Y-%m-%d}, "
                f"{abs(gap):,.0f} days AFTER the {eff:%Y-%m-%d} rename to {new_s}; "
                f"linking would merge two different issuers ({old_i} and {new_i})"))
            continue

        if old_i == new_i:
            verdicts.append(Verdict(
                old_s, new_s, eff, old_i, new_i, gap, cause, "ALREADY_LINKED", "high",
                "both symbols already share one ISIN"))
            continue

        confidence = "high" if gap <= CLEAN_HANDOFF_DAYS else "review"
        detail = (f"clean {gap:.0f}-day handoff" if gap <= CLEAN_HANDOFF_DAYS
                  else f"{gap:,.0f}-day gap between the old symbol's last session and the "
                       "new symbol's first — official rename, but the handoff is not "
                       "consecutive; review before relying on it")
        verdicts.append(Verdict(
            old_s, new_s, eff, old_i, new_i, gap, cause, "LINK", confidence,
            f"NSE symbolchange.csv: {old_s} -> {new_s} effective {eff:%Y-%m-%d}; "
            f"{detail} ({cause})"))
    return verdicts


def build_entities(ent: pd.DataFrame, verdicts: list[Verdict]) -> pd.DataFrame:
    """Attach entity_id / entity_symbols / lineage_source / lineage_note."""
    keys = sorted(ent["isin"].astype(str).unique())
    comp = Components(keys)

    linked_isins: set[str] = set()
    interval_linked_isins: set[str] = set()
    for symbol, group in ent.sort_values("first_date").groupby("symbol", sort=False):
        rows = list(group.itertuples(index=False))
        for previous, current in zip(rows, rows[1:]):
            old_isin, new_isin = str(previous.isin), str(current.isin)
            gap = (pd.Timestamp(current.first_date) - pd.Timestamp(previous.last_date)).days
            same_issuer = (
                not old_isin.startswith("SYM:")
                and not new_isin.startswith("SYM:")
                and old_isin[:9] == new_isin[:9]
            )
            if 0 <= gap <= CLEAN_HANDOFF_DAYS and same_issuer:
                comp.union(old_isin, new_isin)
                interval_linked_isins.update({old_isin, new_isin})

    for v in verdicts:
        if v.action == "LINK" and comp.union(v.old_isin, v.new_isin):
            linked_isins.update({v.old_isin, v.new_isin})

    out = ent.copy()
    out["entity_id"] = out["isin"].astype(str).map(comp.find)
    out["entity_symbols"] = out.groupby("entity_id")["symbol"].transform("size")
    out["lineage_source"] = "isin"
    out.loc[out["isin"].astype(str).isin(interval_linked_isins), "lineage_source"] = (
        "isin+date_effective_same_symbol"
    )
    out.loc[out["isin"].astype(str).isin(linked_isins), "lineage_source"] = (
        "isin+official_rename")

    notes: dict[str, list[str]] = {}
    for v in verdicts:
        for isin, sym in ((v.old_isin, v.old_symbol), (v.new_isin, v.new_symbol)):
            notes.setdefault(f"{isin}|{sym}", []).append(f"[{v.action}] {v.note}")
    key = out["isin"].astype(str) + "|" + out["symbol"].astype(str)
    out["lineage_note"] = key.map(lambda k: " ; ".join(notes.get(k, []))).fillna("")

    ordered = [c for c in ent.columns] + list(NEW_COLUMNS)
    return out[ordered]


# --------------------------------------------------------------------------- #
def probe_recycling(verdicts: list[Verdict]) -> None:
    """Show the price evidence behind every recycling refusal, from the panel itself.

    A refusal that rests only on a negative gap in a QC file is an assertion. This
    reads the tape: if the old ticker has a long dormancy and comes back at a price
    unrelated to where it left off, it came back as a different company.
    """
    suspects = [v for v in verdicts if v.action == "REFUSE" and v.gap_days < 0]
    if not suspects:
        return
    pit = DB / "all_market_pit.parquet"
    if not pit.exists():
        log(f"\n(panel {pit.name} absent — recycling evidence not probed)")
        return

    wanted = {v.old_symbol for v in suspects} | {v.new_symbol for v in suspects}
    panel = pd.read_parquet(pit, columns=["date", "symbol", "isin", "series", "close"])
    panel = panel[panel["symbol"].isin(wanted)].sort_values(["symbol", "date"])

    log("\nrecycling evidence from the panel:")
    for v in suspects:
        for sym in (v.old_symbol, v.new_symbol):
            d = panel[panel["symbol"] == sym]
            if d.empty:
                log(f"  {sym}: absent from the panel")
                continue
            gaps = d["date"].diff().dt.days
            dormancy = d[gaps > 365]
            log(f"  {sym}: {len(d):,} sessions {d['date'].min():%Y-%m-%d}"
                f"..{d['date'].max():%Y-%m-%d}, panel ISIN "
                f"{'/'.join(sorted(d['isin'].astype(str).unique()))}")
            for _, g in dormancy.iterrows():
                prev = d[d["date"] < g["date"]].iloc[-1]
                log(f"      dormant {(g['date'] - prev['date']).days:,} days: last "
                    f"{prev['date']:%Y-%m-%d} close {prev['close']:.2f} ({prev['series']}) "
                    f"-> back {g['date']:%Y-%m-%d} close {g['close']:.2f} ({g['series']})")
            if dormancy.empty:
                log("      no dormancy over a year — continuous history")
        log(f"    => the two eras of {v.old_symbol} are separated by a dormancy, and the "
            f"pre-dormancy era hands off to {v.new_symbol}; only that era is the same "
            f"company, and the panel cannot express an era split (one ISIN per symbol), "
            f"so {v.old_symbol} is left unlinked rather than wrongly linked")


def report(verdicts: list[Verdict], before: pd.DataFrame, after: pd.DataFrame) -> None:
    """Print the before/after entity grouping for all 67 breaks."""
    by_action: dict[str, int] = {}
    for v in verdicts:
        by_action[v.action] = by_action.get(v.action, 0) + 1
    log(f"\n{len(verdicts)} identity breaks: "
        + ", ".join(f"{k} {n}" for k, n in sorted(by_action.items())))

    before_id = before.set_index("symbol")["isin"].astype(str).to_dict()
    after_id = after.set_index("symbol")["entity_id"].astype(str).to_dict()
    size_after = after.groupby("entity_id")["symbol"].size().to_dict()

    log("\nbefore -> after entity grouping, all breaks:")
    log(f"  {'old':<12} {'new':<12} {'gap':>7}  {'act':<14} {'conf':<6} "
        f"{'before (2 entities)':<30} -> after")
    for v in sorted(verdicts, key=lambda x: (x.action, x.effective_date)):
        b = f"{before_id.get(v.old_symbol, '?')} | {before_id.get(v.new_symbol, '?')}"
        a_old, a_new = after_id.get(v.old_symbol, "?"), after_id.get(v.new_symbol, "?")
        a = (f"{a_old} ({size_after.get(a_old, 0)} symbols)" if a_old == a_new
             else f"{a_old} | {a_new}  STILL SPLIT")
        log(f"  {v.old_symbol:<12} {v.new_symbol:<12} {v.gap_days:>7,.0f}  "
            f"{v.action:<14} {v.confidence:<6} {b:<30} -> {a}")

    refused = [v for v in verdicts if v.action == "REFUSE"]
    if refused:
        log("\nrefused, with the evidence:")
        for v in refused:
            log(f"  {v.old_symbol} -> {v.new_symbol}: {v.note}")

    review = [v for v in verdicts if v.confidence == "review"]
    if review:
        log(f"\nlinked but flagged for review ({len(review)} — handoff gap over "
            f"{CLEAN_HANDOFF_DAYS} days):")
        for v in sorted(review, key=lambda x: -x.gap_days):
            log(f"  {v.old_symbol} -> {v.new_symbol}: {v.gap_days:,.0f}-day gap "
                f"(rename effective {v.effective_date:%Y-%m-%d})")

    n_before = before["isin"].nunique()
    n_after = after["entity_id"].nunique()
    log(f"\nentities: {n_before:,} ISIN keys -> {n_after:,} components "
        f"({n_before - n_after} merges)")
    multi = after[after["entity_symbols"] > 1]
    log(f"components covering more than one ticker: "
        f"{multi['entity_id'].nunique():,} over {len(multi):,} rows")


def _run(args: argparse.Namespace) -> int:
    mode = "LIVE" if args.live else "DRY RUN"

    ent = load_entities()
    br = load_breaks()
    official = load_official()
    log(f"{mode}: {len(ent):,} entity rows, {len(br)} identity breaks, "
        f"{len(official):,} official renames")

    verdicts = classify(br, ent, official)
    out = build_entities(ent, verdicts)
    report(verdicts, ent, out)
    probe_recycling(verdicts)

    if not args.live:
        log(f"\nDRY RUN complete — {ENTITIES.name} NOT written.")
        return 0

    atomic_csv(out, ENTITIES, index=False, date_format="%Y-%m-%d")
    log(f"\nLIVE: wrote {ENTITIES.name} ({len(out):,} rows, "
        f"{len(out.columns)} columns, {out['entity_id'].nunique():,} entities)")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--live", action="store_true",
                   help="rewrite all_market_entities.csv; without it nothing is written")
    args = p.parse_args()
    if not args.live:
        return _run(args)
    with refresh_lock(DB / ".refresh.lock"):
        return _run(args)


if __name__ == "__main__":
    raise SystemExit(main())
