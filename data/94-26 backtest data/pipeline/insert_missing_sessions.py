#!/usr/bin/env python3
"""Insert the recovered bhavcopies QC found missing from the PIT panel.

    python3 "...insert_missing_sessions.py"            # dry run (the default)
    python3 "...insert_missing_sessions.py" --live     # actually write the parquet

WHAT IS MISSING AND WHY
-----------------------
`qc/QC_REPORT.md` §7 reconciled the panel against NSE's holiday sources and
found five source-confirmed trading days absent:

    2013-11-21  Thursday  an ordinary session; in no holiday list, in no circular,
                          and the days either side carry ~1,390 symbols. One lost
                          bhavcopy — a genuine fetch defect.
    2009-08-12  Wednesday an ordinary session whose official legacy NSE bhavcopy
                          remains downloadable from the exchange archive.
    2013-11-03  Sunday    Diwali muhurat
    2016-10-30  Sunday    Diwali muhurat
    2023-11-12  Sunday    Diwali muhurat

The muhurat three are the *weekend* half of an inconsistency: the panel already
holds four other muhurat sessions (2019-10-27 Sunday, 2020-11-14 Saturday) and two
special Saturday live sessions, so the archive's weekend coverage is patchy rather
than governed by a rule. Inserting these makes it uniform.

COMPOSITION, NOT REBUILD
------------------------
Everything about these rows is produced by `build_all_market`'s own normaliser, so
a session inserted here is indistinguishable from one the original build wrote:
the same series filter, the same (date, symbol) dedup by series seniority, the same
ETF/rights rules, the same corporate-action scan. Nothing else in the panel is
touched except the two statistics that are *defined* across sessions and therefore
genuinely change when a session appears between two others:

    turnover_rank   trailing 63-session median turnover, so the 63 sessions from
                    each insertion forward see a different window
    ca_flag         a close-to-close scan, so the first row after an insertion now
                    compares against the inserted day instead of skipping it

Both are recomputed for exactly the affected rows and for no others.

PUBLICATION INCIDENT AND GUARD
------------------------------
On 2026-08-09 an insertion had the correct in-memory row/session count, but a
subsequent read of the published parquet found one 2,048-row chunk with its dates
changed to the Unix epoch. The affected source rows were 681 observations from
2024-11-21 and 1,367 from 2024-11-22; they were restored byte-for-byte from the
tracked prior generation. The evidence pins the failure to publication/storage
after the in-memory invariants, but does not prove whether the underlying cause was
the parquet serializer, filesystem, or a concurrent stale writer.

This script now writes to an atomic staging path, re-opens that staged parquet, and
verifies its lower date bound, complete expected session set, row count and unique
``(date, symbol)`` keys before ``os.replace`` can publish it. An epoch date or any
other unrequested session therefore aborts while the prior canonical file is intact.

IDENTITY: THE PANEL'S ISIN WINS OVER THE PRINTED ONE
----------------------------------------------------
`extend_all_market_1994.resolve_identity` collapses each symbol onto one ISIN —
the one the rest of the database already uses — because a company that changes its
shares' face value has two ISINs and following the printed one would split it into
two entities. The 2013 and 2016 files print an ISIN that disagrees with the panel
for 96, 87 and 36 symbols respectively, so this is not hypothetical. The same rule
is applied here. (The 2023 file carries no ISIN column at all, which is the modern
`sec_bhavdata_full` layout; every one of its symbols resolves from the panel.)
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_all_market as B  # noqa: E402
from build_all_market import (  # noqa: E402
    ETF_REGEX,
    FUND_ISIN_PREFIX,
    SERIES_PRIORITY,
    log,
)
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ops_safety import atomic_target, refresh_lock  # noqa: E402

DB: Final[Path] = B.DB
PIT: Final[Path] = B.PIT
BHAV: Final[Path] = B.BHAV

PIT_COLS: Final[tuple[str, ...]] = (
    "date", "symbol", "series", "isin", "open", "high", "low", "close",
    "last", "prev_close", "vwap", "volume", "turnover", "trades",
    "deliv_qty", "deliv_per", "is_etf", "is_rights", "ca_flag", "turnover_rank",
)

TURNOVER_WINDOW: Final[int] = 63
TURNOVER_MIN_PERIODS: Final[int] = 10
CANONICAL_PANEL_START: Final[pd.Timestamp] = pd.Timestamp("1994-11-03")

# Round-1's corporate-action scan only looks back over a short gap; reproduced here
# so an inserted session flags the same way the original build would have.
MIN_PREV_CLOSE: Final[float] = B.MIN_PREV_CLOSE
MAX_SESSION_GAP: Final[int] = B.MAX_SESSION_GAP


@dataclass(frozen=True)
class MissingSession:
    """One recovered bhavcopy, with the QC finding that justifies inserting it."""

    tag: str
    date: str
    weekday: str
    why: str

    @property
    def path(self) -> Path:
        return BHAV / f"sec_bhavdata_full_{self.tag}.csv"

    @property
    def stamp(self) -> pd.Timestamp:
        return pd.Timestamp(self.date)


MISSING: Final[tuple[MissingSession, ...]] = (
    MissingSession(
        "20090812", "2009-08-12", "Wednesday",
        "ordinary session recovered from NSE's official legacy bhavcopy archive "
        "(QC_REPORT.md §7b)",
    ),
    MissingSession(
        "20131103", "2013-11-03", "Sunday",
        "Diwali muhurat session, absent from the archive pull (QC_REPORT.md §7a)",
    ),
    MissingSession(
        "20131121", "2013-11-21", "Thursday",
        "ordinary session in no holiday list or circular — a lost bhavcopy "
        "(QC_REPORT.md §7a)",
    ),
    MissingSession(
        "20161030", "2016-10-30", "Sunday",
        "Diwali muhurat session, absent from the archive pull (QC_REPORT.md §7a)",
    ),
    MissingSession(
        "20231112", "2023-11-12", "Sunday",
        "Diwali muhurat session, absent from the archive pull (QC_REPORT.md §7a)",
    ),
)


# --------------------------------------------------------------------------- #
# parsing — the panel build's own path, nothing reimplemented
# --------------------------------------------------------------------------- #
def parse_session(sess: MissingSession) -> pd.DataFrame:
    """One bhavcopy through `build_all_market._norm_frame`, deduped by series rank."""
    if not sess.path.exists():
        raise FileNotFoundError(f"recovered bhavcopy missing: {sess.path}")
    try:
        df = pd.read_csv(sess.path, dtype=str, keep_default_na=False,
                         na_values=[""], encoding="utf-8")
    except UnicodeDecodeError:
        df = pd.read_csv(sess.path, dtype=str, keep_default_na=False,
                         na_values=[""], encoding="latin-1")

    frame = B._norm_frame(df, sess.stamp)
    if frame is None or frame.empty:
        raise SystemExit(f"{sess.path.name}: no usable rows after the series filter")

    # DATE1 inside the file is authoritative — NSE serves the previous session's file
    # when a holiday is requested, so a filename date can lie. If it lies here the
    # recovered file is not the session we think it is and inserting it would put
    # duplicate prices on a date that already exists.
    stamped = frame["date"].unique()
    if len(stamped) != 1 or pd.Timestamp(stamped[0]) != sess.stamp:
        raise SystemExit(
            f"{sess.path.name}: DATE1 says {[str(pd.Timestamp(d).date()) for d in stamped]}, "
            f"filename says {sess.date} — refusing to insert a misdated session"
        )

    frame["_pri"] = frame["series"].map(SERIES_PRIORITY)
    n0 = len(frame)
    frame = (frame.sort_values(["date", "symbol", "_pri"], kind="stable")
                  .drop_duplicates(["date", "symbol"], keep="first")
                  .drop(columns="_pri"))
    if n0 != len(frame):
        log(f"  {sess.date}: {n0 - len(frame)} duplicate (date, symbol) rows dropped "
            "by series seniority")
    return frame.reset_index(drop=True)


def resolve_identity(
    frame: pd.DataFrame,
    pit_map: dict[str, str],
    panel_etf: dict[str, bool],
    panel_rights: dict[str, bool],
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Attach ISIN / is_etf / is_rights, preferring what the panel already says.

    Continuity is the whole point: every one of these symbols already trades in the
    panel on the sessions either side, so any flag that disagrees with the panel's
    would make one company look like two, or flip a name in and out of the tradable
    universe for a single day.
    """
    frame = frame.copy()
    printed = frame["isin"].copy()
    sym2isin_ref, _renames, etf_list = B.load_reference()

    stats = {"isin_from_panel": 0, "isin_from_file": 0, "isin_from_nse_master": 0,
             "isin_synthetic": 0, "printed_isin_overridden": 0}
    resolved: list[str] = []
    for sym, native in zip(frame["symbol"], printed):
        if sym in pit_map:
            if isinstance(native, str) and native and native != pit_map[sym]:
                stats["printed_isin_overridden"] += 1
            resolved.append(pit_map[sym])
            stats["isin_from_panel"] += 1
        elif isinstance(native, str) and native:
            resolved.append(native)
            stats["isin_from_file"] += 1
        elif sym in sym2isin_ref:
            resolved.append(sym2isin_ref[sym])
            stats["isin_from_nse_master"] += 1
        else:
            resolved.append(f"SYM:{sym}")
            stats["isin_synthetic"] += 1
    frame["isin"] = pd.Series(resolved, index=frame.index, dtype="string")

    # The ETF rule as `resolve_identity` states it: a resolved company ISIN
    # (INE.../IN9...) vetoes the name regex, which otherwise deletes real companies
    # whose ticker happens to match an ETF pattern.
    is_company_isin = frame["isin"].str.startswith(("INE", "IN9"), na=False)
    rule_etf = (frame["isin"].str.startswith(FUND_ISIN_PREFIX, na=False)
                | frame["symbol"].isin(etf_list)
                | (~is_company_isin & frame["symbol"].str.contains(ETF_REGEX, na=False)))
    rule_rights = frame["symbol"].str.endswith("-RE")

    from_panel_etf = frame["symbol"].map(panel_etf)
    from_panel_rights = frame["symbol"].map(panel_rights)
    frame["is_etf"] = from_panel_etf.fillna(pd.Series(rule_etf, index=frame.index)).astype(bool)
    frame["is_rights"] = (from_panel_rights
                          .fillna(pd.Series(rule_rights, index=frame.index)).astype(bool))
    stats["etf_flag_differs_from_rule"] = int(
        (from_panel_etf.notna() & (from_panel_etf.astype("boolean") != rule_etf)).sum())
    stats["etf_rows"] = int(frame["is_etf"].sum())
    stats["rights_rows"] = int(frame["is_rights"].sum())
    return frame, stats


# --------------------------------------------------------------------------- #
# the two cross-session statistics
# --------------------------------------------------------------------------- #
def recompute_ca_flags(panel: pd.DataFrame, touched: pd.DatetimeIndex) -> pd.DataFrame:
    """Re-run the close-to-close scan on the rows whose predecessor changed.

    Inserting session S changes the previous close of exactly two kinds of row: the
    inserted rows themselves (their predecessor is the session before S) and each
    symbol's first row strictly after S (which previously skipped over S). Every
    other row in the panel keeps the same predecessor it always had, so re-running
    the scan panel-wide would be 11M rows of work to reproduce 11M identical answers.
    """
    sessions = pd.Index(sorted(panel["date"].unique()))
    sess_no = pd.Series(np.arange(len(sessions)), index=sessions)

    panel = panel.sort_values(["symbol", "date"], kind="stable").reset_index(drop=True)
    ordinal = panel["date"].map(sess_no)
    prev_close = panel.groupby("symbol", sort=False)["close"].shift(1)
    session_gap = ordinal - ordinal.groupby(panel["symbol"]).shift(1)

    ratio = (panel["close"] / prev_close).to_numpy(dtype="float64")
    ratio = np.where(np.isfinite(ratio) & (ratio > 0), ratio, np.nan)

    big = np.abs(ratio - 1.0) > 0.40
    tradable = prev_close.to_numpy(dtype="float64") >= MIN_PREV_CLOSE
    near = session_gap.to_numpy(dtype="float64") <= MAX_SESSION_GAP

    close_to = np.zeros(len(ratio), dtype=bool)
    m = big & np.isfinite(ratio)
    if m.any():
        _pick, ok = B.nearest_factor(ratio[m])
        close_to[m] = ok
    new_flag = m & tradable & near & close_to

    # restrict the answer to the rows that can actually have changed
    is_inserted = panel["date"].isin(touched).to_numpy()
    prev_date = panel.groupby("symbol", sort=False)["date"].shift(1)
    follows_insert = prev_date.isin(touched).to_numpy()
    affected = is_inserted | follows_insert

    panel = panel.copy()
    panel.loc[affected, "ca_flag"] = new_flag[affected]
    n_changed = int((panel.loc[affected, "ca_flag"].to_numpy()
                     != panel.loc[affected, "_ca_flag_before"].to_numpy()).sum())
    log(f"  ca_flag: {int(affected.sum()):,} rows in scope, {n_changed} flags changed")
    return panel


def affected_turnover_sessions(
    sessions: pd.DatetimeIndex, inserted: pd.DatetimeIndex
) -> pd.DatetimeIndex:
    """Sessions whose trailing 63-session turnover window contains an insertion.

    A window ending at session j spans j-62..j, so inserting at index k moves every
    window from k through k+62 and no others.
    """
    pos = pd.Series(np.arange(len(sessions)), index=sessions)
    keep: set[int] = set()
    for d in inserted:
        k = int(pos[d])
        keep.update(range(k, min(k + TURNOVER_WINDOW, len(sessions))))
    return sessions[sorted(keep)]


def recompute_turnover_rank(
    panel: pd.DataFrame, inserted: pd.DatetimeIndex
) -> tuple[pd.DataFrame, pd.DatetimeIndex]:
    """Redo `turnover_rank` on the affected sessions only, by the panel's own rule.

    Same semantics as `extend_all_market_1994.full_turnover_rank`: trailing
    63-session median turnover ending on the current session inclusive (causal), then
    a cross-sectional dense rank with 1 = most liquid. Computed on a slice that
    carries a full window of history before the first affected session, so each
    answer is identical to the one a whole-panel pass would give.
    """
    sessions = pd.DatetimeIndex(sorted(panel["date"].unique()))
    affected = affected_turnover_sessions(sessions, inserted)
    pos = pd.Series(np.arange(len(sessions)), index=sessions)

    # The insertions are years apart, so one min..max slice would span a decade of
    # sessions to recompute a few hundred. Work per contiguous run instead: each
    # block carries the full window of history it needs and nothing more.
    idx = np.array(sorted(int(pos[d]) for d in affected))
    blocks = np.split(idx, np.flatnonzero(np.diff(idx) != 1) + 1)
    log(f"  turnover_rank: {len(affected)} affected sessions in {len(blocks)} contiguous "
        f"block(s)")

    parts: list[pd.Series] = []
    for blk in blocks:
        lo = max(int(blk[0]) - TURNOVER_WINDOW, 0)
        hi = int(blk[-1])
        window_sessions = sessions[lo:hi + 1]
        sl = panel[panel["date"].isin(window_sessions)]
        local = pd.Series(np.arange(len(window_sessions)), index=window_sessions)
        wide = (sl.assign(_d=sl["date"].map(local))
                  .pivot(index="_d", columns="symbol", values="turnover")
                  .reindex(np.arange(len(window_sessions))))
        med = wide.rolling(TURNOVER_WINDOW, min_periods=TURNOVER_MIN_PERIODS).median()
        del wide
        rank = med.rank(axis=1, method="dense", ascending=False)
        del med
        # only the block's own sessions are trustworthy; the leading window is history
        rank = rank.loc[rank.index >= int(blk[0]) - lo]
        long = rank.stack().rename("_new_rank")
        long.index = long.index.set_levels(window_sessions[int(blk[0]) - lo:], level=0)
        long.index = long.index.set_names(["date", "symbol"])
        del rank
        parts.append(long)
        log(f"    block {sessions[int(blk[0])]:%Y-%m-%d}..{sessions[hi]:%Y-%m-%d} "
            f"({len(blk)} sessions) over a {len(window_sessions)}-session slice")

    long = pd.concat(parts)
    out = panel.merge(long, how="left", left_on=["date", "symbol"], right_index=True)
    on_affected = out["date"].isin(affected)
    out.loc[on_affected, "turnover_rank"] = out.loc[on_affected, "_new_rank"].astype("float32")
    out = out.drop(columns="_new_rank")

    new = out.loc[on_affected, "turnover_rank"].to_numpy(dtype="float64")
    was = out.loc[on_affected, "_rank_before"].to_numpy(dtype="float64")
    moved = ~np.isclose(new, was, equal_nan=True)
    log(f"  turnover_rank: {int(on_affected.sum()):,} rows in scope, "
        f"{int(moved.sum()):,} ranks changed")
    if moved.any():
        delta = np.abs(new[moved] - was[moved])
        delta = delta[np.isfinite(delta)]
        if len(delta):
            log(f"    |rank shift| median {np.median(delta):.0f}, "
                f"p95 {np.percentile(delta, 95):.0f}, max {delta.max():.0f} — a dense rank "
                "over a shifted median reshuffles broadly but by small amounts")
    return out, affected


# --------------------------------------------------------------------------- #
def build_inserts(
    pending: list[MissingSession], pit_map: dict[str, str],
    panel_etf: dict[str, bool], panel_rights: dict[str, bool],
) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for sess in pending:
        frame = parse_session(sess)
        frame, stats = resolve_identity(frame, pit_map, panel_etf, panel_rights)
        log(f"  {sess.date} ({sess.weekday}): {len(frame):,} rows — {stats}")
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


def sessions_for_range(start: str, end: str) -> tuple[MissingSession, ...]:
    """Official bhavcopies present for an inclusive incremental refresh range.

    Every weekday must be either a downloaded file or a fetcher-confirmed market
    holiday.  This prevents an incomplete download from being mistaken for a
    complete append.  Weekend special sessions remain explicit QC recoveries;
    they are never guessed from a weekday range.
    """
    lo, hi = pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize()
    if hi < lo:
        raise ValueError(f"end {hi.date()} precedes start {lo.date()}")
    holidays_path = BHAV / "_holidays.txt"
    holidays = set(holidays_path.read_text().split()) if holidays_path.exists() else set()
    sessions: list[MissingSession] = []
    missing: list[str] = []
    for date in pd.bdate_range(lo, hi):
        tag = date.strftime("%Y%m%d")
        path = BHAV / f"sec_bhavdata_full_{tag}.csv"
        if path.exists():
            sessions.append(
                MissingSession(
                    tag,
                    date.strftime("%Y-%m-%d"),
                    date.day_name(),
                    "official NSE bhavcopy incremental refresh",
                )
            )
        elif tag not in holidays:
            missing.append(date.strftime("%Y-%m-%d"))
    if missing:
        raise FileNotFoundError(
            f"{len(missing)} weekday(s) have neither an official bhavcopy nor a "
            f"confirmed-holiday record: {', '.join(missing)}"
        )
    return tuple(sessions)


def validate_publication(
    before: pd.DataFrame,
    after: pd.DataFrame,
    inserted_dates: pd.DatetimeIndex,
) -> None:
    """Hard bounds/key gate immediately before the atomic parquet replacement.

    A 2026 refresh once converted 2,048 valid November-2024 dates to the Unix epoch.
    Row-count checks did not detect it because no rows were added or removed.  Pin the
    complete session set and the canonical lower bound so date mutation can never be
    published as a syntactically valid parquet again.
    """
    if after["date"].isna().any():
        raise SystemExit("null dates present after insertion — refusing to publish")
    if pd.Timestamp(after["date"].min()) < CANONICAL_PANEL_START:
        raise SystemExit(
            f"date before canonical start {CANONICAL_PANEL_START.date()}: "
            f"{pd.Timestamp(after['date'].min()).date()} — refusing to publish"
        )
    expected_sessions = set(pd.DatetimeIndex(before["date"].unique())) | set(inserted_dates)
    actual_sessions = set(pd.DatetimeIndex(after["date"].unique()))
    if actual_sessions != expected_sessions:
        unexpected = sorted(actual_sessions - expected_sessions)
        missing = sorted(expected_sessions - actual_sessions)
        raise SystemExit(
            "session set changed outside requested inserts — refusing to publish; "
            f"unexpected={[str(d.date()) for d in unexpected[:5]]}, "
            f"missing={[str(d.date()) for d in missing[:5]]}"
        )
    expected_rows = len(before) + int(after["date"].isin(inserted_dates).sum())
    if len(after) != expected_rows:
        raise SystemExit(
            f"publication row count mismatch: expected {expected_rows:,}, got {len(after):,}"
        )
    if after.duplicated(["date", "symbol"]).any():
        raise SystemExit("duplicate (date, symbol) keys after insertion — refusing to publish")


def _run(
    args: argparse.Namespace,
    requested_sessions: tuple[MissingSession, ...] | None = None,
) -> int:
    mode = "LIVE" if args.live else "DRY RUN"
    requested = MISSING if requested_sessions is None else requested_sessions

    log(f"{mode}: loading {PIT.name}")
    panel = pd.read_parquet(PIT)
    dtypes = panel.dtypes.to_dict()
    have = set(pd.DatetimeIndex(panel["date"].unique()))
    log(f"{mode}: panel holds {len(panel):,} rows over {len(have):,} sessions "
        f"{panel['date'].min():%Y-%m-%d}..{panel['date'].max():%Y-%m-%d}")

    pending = [s for s in requested if s.stamp not in have]
    already = [s for s in requested if s.stamp in have]
    for s in already:
        log(f"  {s.date}: already present — nothing to insert (idempotent)")
    if not pending:
        log(f"{mode}: all {len(requested)} sessions already present. Nothing to do.")
        return 0

    log(f"{mode}: {len(pending)} session(s) to insert")
    pit_map = (panel[["symbol", "isin"]].drop_duplicates("symbol")
               .set_index("symbol")["isin"].to_dict())
    per_symbol = panel.groupby("symbol")[["is_etf", "is_rights"]].max()
    panel_etf = per_symbol["is_etf"].to_dict()
    panel_rights = per_symbol["is_rights"].to_dict()

    inserts = build_inserts(pending, pit_map, panel_etf, panel_rights)
    inserted_dates = pd.DatetimeIndex(sorted(inserts["date"].unique()))

    log(f"{mode}: per-session row counts to insert:")
    for d, n in inserts.groupby("date").size().items():
        sess = next(s for s in pending if s.stamp == d)
        log(f"  {d:%Y-%m-%d} ({sess.weekday:<8}) {n:>6,} rows   {sess.why}")
    log(f"{mode}: {len(inserts):,} rows total; sessions "
        f"{len(have):,} -> {len(have) + len(inserted_dates):,}")

    # widen the frame to the panel's schema, then let the two cross-session
    # statistics be recomputed rather than guessed
    inserts = inserts.reindex(columns=list(PIT_COLS))
    for c in ("is_etf", "is_rights"):
        inserts[c] = inserts[c].fillna(False).astype(bool)
    inserts["ca_flag"] = False
    inserts["turnover_rank"] = np.nan
    # Match the panel's dtypes before concatenating: the legacy vintages carry no
    # VWAP or delivery data, so several columns arrive all-NA and pandas would
    # otherwise infer their dtype from the other side of the concat.
    for c, dt in dtypes.items():
        if c in inserts.columns:
            inserts[c] = inserts[c].astype(dt)

    joined = pd.concat([panel[list(PIT_COLS)], inserts], ignore_index=True)
    joined = joined.sort_values(["date", "symbol"], kind="stable").reset_index(drop=True)
    joined["_ca_flag_before"] = joined["ca_flag"]
    joined["_rank_before"] = joined["turnover_rank"]

    joined = recompute_ca_flags(joined, inserted_dates)
    joined, affected = recompute_turnover_rank(joined, inserted_dates)
    joined = joined.drop(columns=["_ca_flag_before", "_rank_before"])
    joined = joined.sort_values(["date", "symbol"], kind="stable").reset_index(drop=True)

    # nothing outside the inserted sessions and the recomputed statistics may move
    untouched_cols = [c for c in PIT_COLS if c not in ("ca_flag", "turnover_rank")]
    old_rows = joined[~joined["date"].isin(inserted_dates)]
    if len(old_rows) != len(panel):
        raise SystemExit(f"row count outside the inserted sessions changed: "
                         f"{len(panel):,} -> {len(old_rows):,}")
    ref = panel.sort_values(["date", "symbol"], kind="stable").reset_index(drop=True)
    for c in untouched_cols:
        a = old_rows[c].to_numpy()
        b = ref[c].to_numpy()
        if pd.api.types.is_numeric_dtype(a) and not pd.api.types.is_bool_dtype(a):
            same = np.array_equal(
                old_rows[c].to_numpy(dtype="float64", na_value=np.nan),
                ref[c].to_numpy(dtype="float64", na_value=np.nan), equal_nan=True)
        else:
            same = np.array_equal(a, b)
        if not same:
            raise SystemExit(f"pre-existing column '{c}' changed — refusing to write")
    log(f"{mode}: asserted every pre-existing row unchanged outside ca_flag/turnover_rank")

    for c, dt in dtypes.items():
        if c in joined.columns and str(joined[c].dtype) != str(dt):
            joined[c] = joined[c].astype(dt)

    validate_publication(panel, joined, inserted_dates)

    if not args.live:
        log(f"\nDRY RUN complete — {len(inserts):,} rows across {len(inserted_dates)} "
            f"sessions would be inserted, {len(affected)} sessions' turnover_rank "
            f"recomputed. {PIT.name} NOT written.")
        return 0

    # Validate the bytes that will actually be renamed, not only the in-memory frame.
    # A prior publication had a clean in-memory session count but one 2,048-row
    # parquet chunk re-opened with epoch dates. The staged-file read catches storage
    # or serializer corruption before `atomic_target` performs os.replace.
    with atomic_target(PIT) as staged:
        joined[list(PIT_COLS)].to_parquet(staged, index=False, compression="zstd")
        staged_keys = pd.read_parquet(staged, columns=["date", "symbol"])
        validate_publication(
            panel[["date", "symbol"]], staged_keys, inserted_dates
        )
        if len(staged_keys) != len(joined):
            raise SystemExit(
                f"staged parquet row count changed: {len(joined):,} -> "
                f"{len(staged_keys):,}; refusing atomic replacement"
            )
        log("LIVE: re-opened staged parquet and verified date/session/key invariants")
    log(f"LIVE: wrote {PIT.name} rows={len(joined):,} "
        f"sessions={joined['date'].nunique():,} size={PIT.stat().st_size / 1e6:.1f} MB")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--live", action="store_true",
                   help="write the repaired PIT parquet; without it nothing is written")
    p.add_argument("--start", help="first date of an official incremental append")
    p.add_argument("--end", help="last date of an official incremental append")
    args = p.parse_args()
    if bool(args.start) != bool(args.end):
        p.error("--start and --end must be supplied together")
    requested = sessions_for_range(args.start, args.end) if args.start else None
    if not args.live:
        return _run(args, requested)
    with refresh_lock(DB / ".refresh.lock"):
        return _run(args, requested)


if __name__ == "__main__":
    raise SystemExit(main())
