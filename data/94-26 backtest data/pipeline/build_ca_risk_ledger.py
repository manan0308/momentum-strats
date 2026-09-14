#!/usr/bin/env python3
"""Build the conservative corporate-action uncertainty ledger.

This command never adjusts a price.  It combines the two small, manually
reviewed unresolved ledgers with the adjusted panel's pre-2010 residual-move
audit and assigns a date-local quarantine interval.  Only the reviewed
``refused_official`` and ``unverified_candidate`` rows are enforced by default;
the much broader pre-2010 residual population is retained as a labelled
sensitivity set because it also contains genuine crashes.

The quarantine lasts 252 exchange sessions including the event session.  That
is the longest common momentum lookback in this repository, so an unexplained
scale step cannot enter a later trailing-return score.  Nothing is excluded
before the event becomes observable.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Final

import pandas as pd


DATA: Final[Path] = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DATA))
from ops_safety import atomic_csv, atomic_text, refresh_lock  # noqa: E402

DB: Final[Path] = DATA / "db"
REFUSED: Final[Path] = DB / "all_market_ca_fixes_refused.csv"
UNVERIFIED: Final[Path] = DB / "all_market_ca_unverified.csv"
RESIDUAL: Final[Path] = DB / "_residual_moves_1994_2026.csv"
ENTITIES: Final[Path] = DB / "all_market_entities.csv"
ADJUSTED: Final[Path] = DB / "all_market_adjusted.parquet"
OUT: Final[Path] = DB / "all_market_ca_risk_events.csv"
REPORT: Final[Path] = (
    DATA.parent / "results" / "record" / "provenance" / "corporate_action_risk" / "POLICY.md"
)
LOCK: Final[Path] = DB / ".refresh.lock"
QUARANTINE_SESSIONS: Final[int] = 252
PRE2010_END: Final[pd.Timestamp] = pd.Timestamp("2009-12-31")

OUTPUT_COLUMNS: Final[tuple[str, ...]] = (
    "symbol",
    "entity_id",
    "date",
    "quarantine_through",
    "quarantine_sessions",
    "risk_class",
    "enforced_by_default",
    "evidence",
    "source_ledger",
)


def _entity_lookup(entities: pd.DataFrame):
    frame = entities.copy()
    frame["effective_from"] = pd.to_datetime(frame["effective_from"]).dt.normalize()
    frame["effective_to"] = pd.to_datetime(frame["effective_to"]).dt.normalize()

    def lookup(symbol: str, date: pd.Timestamp, isin: str | None = None) -> str:
        candidates = frame[
            frame["symbol"].astype(str).eq(str(symbol))
            & frame["effective_from"].le(date)
            & frame["effective_to"].ge(date)
        ]
        if isin and str(isin) not in {"", "nan", "None"}:
            exact = candidates[candidates["isin"].astype(str).eq(str(isin))]
            if len(exact) == 1:
                return str(exact.iloc[0]["entity_id"])
        values = candidates["entity_id"].dropna().astype(str).unique()
        if len(values) != 1:
            raise ValueError(
                f"cannot resolve one date-effective entity for {symbol} on {date.date()}: "
                f"{values.tolist()}"
            )
        return str(values[0])

    return lookup


def _quarantine_end(date: pd.Timestamp, sessions: pd.DatetimeIndex) -> pd.Timestamp:
    position = int(sessions.searchsorted(date, side="left"))
    if position >= len(sessions) or sessions[position] != date:
        raise ValueError(f"corporate-action risk date is not an exchange session: {date.date()}")
    end = min(position + QUARANTINE_SESSIONS - 1, len(sessions) - 1)
    return pd.Timestamp(sessions[end])


def build_ledger(
    refused: pd.DataFrame,
    unverified: pd.DataFrame,
    residual: pd.DataFrame,
    entities: pd.DataFrame,
    sessions: pd.DatetimeIndex,
) -> pd.DataFrame:
    """Return a deterministic ledger without inferring any action factor."""
    lookup = _entity_lookup(entities)
    rows: list[dict[str, object]] = []

    def add(
        source: pd.Series,
        risk_class: str,
        enforced: bool,
        evidence: str,
        source_ledger: str,
    ) -> None:
        date = pd.Timestamp(source["date"]).normalize()
        symbol = str(source["symbol"])
        isin = None if pd.isna(source.get("isin")) else str(source.get("isin"))
        rows.append(
            {
                "symbol": symbol,
                "entity_id": lookup(symbol, date, isin),
                "date": date,
                "quarantine_through": _quarantine_end(date, sessions),
                "quarantine_sessions": QUARANTINE_SESSIONS,
                "risk_class": risk_class,
                "enforced_by_default": bool(enforced),
                "evidence": evidence,
                "source_ledger": source_ledger,
            }
        )

    for _, row in refused.iterrows():
        add(
            row,
            "refused_official",
            True,
            "official action exists but its factor disagrees with the printed tape; no factor applied",
            REFUSED.name,
        )
    for _, row in unverified.iterrows():
        add(
            row,
            "unverified_candidate",
            True,
            "clean-factor price move remains unresolved after name-by-name review; no factor applied",
            UNVERIFIED.name,
        )

    explicit = {(str(row["symbol"]), pd.Timestamp(row["date"]).normalize()) for row in rows}
    broad = residual.copy()
    broad["date"] = pd.to_datetime(broad["date"]).dt.normalize()
    broad = broad[
        broad["credible"].fillna(False).astype(bool)
        & broad["series"].isin(["EQ", "BE"])
        & ~broad["is_etf"].fillna(False).astype(bool)
        & broad["date"].le(PRE2010_END)
    ]
    broad = broad[
        ~broad.apply(lambda row: (str(row["symbol"]), row["date"]) in explicit, axis=1)
    ]
    for _, row in broad.iterrows():
        add(
            row,
            "pre2010_residual_large_move",
            False,
            "credible adjusted-panel move above 40%; may be a real crash or an unresolved scale event",
            RESIDUAL.name,
        )

    out = pd.DataFrame(rows, columns=list(OUTPUT_COLUMNS))
    if out.empty:
        raise RuntimeError("corporate-action risk ledger is unexpectedly empty")
    out = out.sort_values(["date", "symbol", "risk_class"], kind="stable").reset_index(drop=True)
    if out.duplicated(["entity_id", "date"]).any():
        duplicates = out[out.duplicated(["entity_id", "date"], keep=False)]
        raise ValueError(f"duplicate entity/date risk events:\n{duplicates.to_string(index=False)}")
    return out


def write_report(ledger: pd.DataFrame) -> None:
    counts = ledger.groupby(["risk_class", "enforced_by_default"]).size().reset_index(name="events")
    text = f"""# Corporate-action and delisting uncertainty policy

This ledger is an **exclusion ledger, not an adjustment ledger**. No price,
corporate-action factor, settlement value or delisting recovery is invented.

## Policy

- The six manually reviewed but unresolved events are quarantined by default
  from the event session through 252 exchange sessions. This prevents the
  unexplained scale step contaminating the longest standard momentum lookback.
- The broader pre-2010 residual >40% population is flagged but not excluded by
  default. It contains genuine crashes and low-price limit moves as well as
  possible missed actions; treating all of them as actions would erase real
  losses. It is available for a conservative sensitivity run.
- Every block begins on the event date. Earlier history is never removed by a
  future event.
- The event session's close is when the risk becomes known. New entries are
  blocked on that date; a position already held is liquidated on the next
  executable session (event mode at the open, close-executed portfolio mode at
  that session's close). Missing bars keep the exit pending and never create a
  stale-price sale.
- A held security that stops printing is governed separately by the engine's
  bounded stale-price rule: after five missing market sessions its value is
  written down to the configured recovery (zero by default). A missing bar is
  never treated as a sale at the last quote.
- Exchange delisting/suspension records before 2002 are incomplete. The engine
  therefore does not claim to know which missing histories are delistings, and
  never fabricates a cash settlement.

## Ledger summary

{counts.to_markdown(index=False)}

Source: `data/db/all_market_ca_risk_events.csv`, built deterministically from
`all_market_ca_fixes_refused.csv`, `all_market_ca_unverified.csv`,
`_residual_moves_1994_2026.csv`, the entity ledger and the canonical exchange
calendar.
"""
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    atomic_text(text, REPORT)


def main() -> int:
    with refresh_lock(LOCK):
        refused = pd.read_csv(REFUSED, parse_dates=["date"])
        unverified = pd.read_csv(UNVERIFIED, parse_dates=["date"])
        residual = pd.read_csv(RESIDUAL, parse_dates=["date"])
        entities = pd.read_csv(ENTITIES)
        dates = pd.read_parquet(ADJUSTED, columns=["date"])["date"]
        sessions = pd.DatetimeIndex(pd.to_datetime(dates).unique()).sort_values()
        ledger = build_ledger(refused, unverified, residual, entities, sessions)
        atomic_csv(ledger, OUT, index=False, date_format="%Y-%m-%d")
        write_report(ledger)
        print(
            f"wrote {OUT}: {len(ledger):,} events, "
            f"{int(ledger['enforced_by_default'].sum())} enforced by default"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
