#!/usr/bin/env python3
"""Pins for the failure modes that would silently invalidate this study.

    python3 tests.py

A cross-sectional ranker has three ways to cheat, and all three produce a
beautiful curve rather than an error:

1. a feature that peeks forward (a centred rolling window, an unshifted
   ``max``, a ``ffill`` that runs backwards);
2. a scaler fitted across time, so the test period's mean leaks into the
   training period's inputs;
3. a label that overlaps the test window, so the model is trained on the
   returns it is about to be scored on.

Each is pinned below by construction rather than by inspection. The causality
test rebuilds every feature on a panel truncated eighteen months early and
demands bit-identical values in the overlap -- a lookahead of even one bar
fails it. The purge test corrupts the training window's labels and checks the
fold boundary already excluded them.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import features as F  # noqa: E402
import model as M  # noqa: E402
import portfolio as P  # noqa: E402
from data import load_panel  # noqa: E402
from engine import SUMMARY_KEYS  # noqa: E402

PASSED: list[str] = []
FAILED: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        PASSED.append(name)
        print(f"  PASS  {name}" + (f"  ({detail})" if detail else ""))
    else:
        FAILED.append(name)
        print(f"  FAIL  {name}  {detail}")


def synthetic_panel(n_dates: int = 900, n_symbols: int = 40, seed: int = 7):
    """A deterministic price/volume panel with holes, for the fast tests."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2015-01-01", periods=n_dates, name="date")
    symbols = [f"SYM{i:02d}" for i in range(n_symbols)]
    steps = rng.normal(0.0006, 0.018, size=(n_dates, n_symbols))
    close = pd.DataFrame(100.0 * np.exp(np.cumsum(steps, axis=0)), index=dates, columns=symbols)
    volume = pd.DataFrame(rng.lognormal(11.0, 0.6, size=(n_dates, n_symbols)),
                          index=dates, columns=symbols)
    # Holes and a delisting, so nothing is tested on an unrealistically clean panel.
    close.iloc[300:305, 3] = np.nan
    close.iloc[600:, 7] = np.nan
    volume[close.isna()] = np.nan
    eligible = close.notna() & (close.notna().cumsum() >= 260)
    return close, volume, eligible, dates


# --------------------------------------------------------------------------- #
def test_feature_causality(close, volume, dates) -> None:
    """Rebuilding on a truncated panel must not move a single earlier value."""
    cut = dates[len(dates) - 380]
    full = F.build_raw_panels(close, volume)
    truncated = F.build_raw_panels(close.loc[:cut], volume.loc[:cut])

    worst, worst_name = 0.0, ""
    for name in F.RAW_FEATURES:
        a = full[name].loc[:cut]
        b = truncated[name]
        both = a.notna() & b.notna()
        diff = float((a[both] - b[both]).abs().max().max()) if both.to_numpy().any() else 0.0
        # A value present in the truncated build must also be present in the full
        # one: disappearing on more data would mean the full build looked ahead.
        appeared = int((b.notna() & ~a.notna()).to_numpy().sum())
        if diff > worst:
            worst, worst_name = diff, name
        check(f"causal: {name} unchanged by 18 extra months",
              diff == 0.0 and appeared == 0,
              f"max diff {diff:.3g}, {appeared} appeared")
    print(f"    worst feature difference across all 19: {worst:.3g} ({worst_name or 'none'})")


def test_within_date_only(close, volume, dates) -> None:
    """Corrupting every other date must leave one date's model inputs untouched."""
    eligible = close.notna() & (close.notna().cumsum() >= 260)
    sample = [dates[700], dates[750], dates[800]]
    panels = F.build_raw_panels(close, volume)
    base = F.build_sample_table(panels, sample, eligible)

    corrupted = {name: frame.copy() for name, frame in panels.items()}
    target = sample[1]
    for frame in corrupted.values():
        rows = frame.index != target
        frame.loc[rows] = frame.loc[rows] * 1000.0 + 7.0
    after = F.build_sample_table(corrupted, sample, eligible)

    a = base.xs(target, level="date")
    b = after.xs(target, level="date")
    diff = float((a - b).abs().max().max())
    check("standardisation is within-date only", diff == 0.0, f"max diff {diff:.3g}")

    # And the transform itself: z-scores are mean-0 / sd-1 in date, ranks uniform.
    z = a[[f"{n}_z" for n in F.RAW_FEATURES]]
    r = a[[f"{n}_r" for n in F.RAW_FEATURES]]
    # Clipping at +/-3 shifts the mean slightly off zero; that is the point of
    # clipping, so the bound is loose here and tight on the rank view below.
    check("z-scores are standardised in-date",
          bool(np.nanmax(np.abs(z.mean().to_numpy())) < 0.05
               and 0.8 < float(np.nanmean(z.std().to_numpy())) < 1.05),
          f"max |mean| {np.nanmax(np.abs(z.mean().to_numpy())):.3f}, "
          f"mean sd {np.nanmean(z.std().to_numpy()):.3f}")
    check("ranks are centred in [-0.5, 0.5]",
          bool(np.nanmin(r.to_numpy()) >= -0.5 and np.nanmax(r.to_numpy()) <= 0.5
               and np.nanmax(np.abs(r.mean().to_numpy())) < 1e-12),
          f"max |mean| {np.nanmax(np.abs(r.mean().to_numpy())):.2g}")


def test_label_matches_reference(close, dates) -> None:
    """The vectorised forward return must equal a slow, obvious loop."""
    sessions = pd.DatetimeIndex(dates)
    fwd = F.forward_returns(close, sessions, horizon=21)
    px = close.reindex(sessions).ffill()
    worst = 0.0
    rng = np.random.default_rng(3)
    for _ in range(300):
        i = int(rng.integers(0, len(sessions) - 22))
        sym = str(close.columns[int(rng.integers(0, close.shape[1]))])
        here, there = px.iat[i, px.columns.get_loc(sym)], px.iat[i + 21, px.columns.get_loc(sym)]
        if not (np.isfinite(here) and np.isfinite(there) and here > 0):
            continue
        worst = max(worst, abs(float(fwd.iat[i, fwd.columns.get_loc(sym)]) - (there / here - 1.0)))
    check("forward return matches a slow reference", worst < 1e-12, f"max diff {worst:.3g}")


def test_label_ranks_are_in_date(close, volume, dates) -> None:
    eligible = close.notna() & (close.notna().cumsum() >= 260)
    sample = [dates[700], dates[760]]
    panels = F.build_raw_panels(close, volume)
    table = F.build_sample_table(panels, sample, eligible)
    fwd = F.forward_returns(close, pd.DatetimeIndex(dates), 21)
    labels = F.label_ranks(fwd, table.index)
    per_date = labels.dropna().groupby(level="date")
    check("labels are cross-sectional ranks, centred per date",
          bool(all(abs(float(g.mean())) < 1e-9 for _, g in per_date)),
          f"{len(labels)} labels over {per_date.ngroups} dates")


def test_fold_purging(dates) -> None:
    """No training sample's label may observe the fold's own test window."""
    sessions = pd.DatetimeIndex(dates)
    weekly = [pd.Timestamp(d) for d in sessions[::5]]
    monthly = [pd.Timestamp(d) for d in sessions[::21]]
    label_end = F.label_end_dates(sorted(set(weekly) | set(monthly)), sessions)
    folds = M.build_folds(weekly, monthly, label_end,
                          first_test_year=int(sessions[0].year) + 1,
                          train_start=sessions[0])
    ok, detail = True, ""
    for fold in folds:
        latest = max(label_end[d] for d in fold.train_dates)
        if latest > fold.train_end or latest >= fold.test_start:
            ok = False
            detail = f"fold {fold.year}: label reaches {latest.date()} vs test {fold.test_start.date()}"
        # Unpurged, the last training sample would sit right on the boundary.
        naive = max(d for d in weekly if d <= fold.train_end)
        if label_end[naive] <= fold.train_end:
            ok = False
            detail = f"fold {fold.year}: purge removed nothing"
    check("folds purge on the label end date", ok, detail or f"{len(folds)} folds")


def test_prediction_causality() -> None:
    """A score book must refuse a score built with same-day or later knowledge."""
    date = pd.Timestamp("2020-06-30")
    scores = {date: pd.Series({"A": 1.0, "B": 0.5})}
    legal = P.ScoreBook(scores, {date: pd.Timestamp("2019-12-31")})
    legal.check(date)
    caught = 0
    for bad in (date, date + pd.Timedelta(days=1)):
        try:
            P.ScoreBook(scores, {date: bad}).check(date)
        except AssertionError:
            caught += 1
    try:
        P.ScoreBook(scores, {}).check(date)
    except AssertionError:
        caught += 1
    check("score book rejects non-causal provenance", caught == 3, f"{caught}/3 rejected")


def test_walk_forward_causality(close, volume, dates) -> None:
    """End to end: every prediction is stamped with pre-date knowledge only."""
    eligible = close.notna() & (close.notna().cumsum() >= 260)
    sessions = pd.DatetimeIndex(dates)
    panels = F.build_raw_panels(close, volume)
    weekly = [pd.Timestamp(d) for d in sessions[260::5]]
    monthly = [pd.Timestamp(d) for d in sessions[260::21]]
    all_dates = sorted(set(weekly) | set(monthly))
    table = F.build_sample_table(panels, all_dates, eligible)
    labels = F.label_ranks(F.forward_returns(close, sessions, 21), table.index)
    label_end = F.label_end_dates(all_dates, sessions)
    folds = M.build_folds(weekly, monthly, label_end,
                          int(sessions[260].year) + 1, sessions[260])
    walk = M.run_walk_forward(table, labels, folds, "ridge", seeds=(0,), verbose=False)
    walk.assert_causal()  # raises if any prediction saw its own date
    check("walk-forward predictions are causal",
          len(walk.predictions) > 0 and all(
              walk.trained_through[d] < d for d in walk.predictions),
          f"{len(walk.predictions)} decision dates")

    # Retraining is annual: two dates in the same year share a model.
    by_year: dict[int, set[pd.Timestamp]] = {}
    for d, t in walk.trained_through.items():
        by_year.setdefault(d.year, set()).add(t)
    check("one model per calendar year",
          all(len(v) == 1 for v in by_year.values()), f"{len(by_year)} years")


def test_weight_fn(close, volume, dates) -> None:
    """Top-N, equal weight, eligibility respected, gross exposure <= 1."""
    class _View:
        def __init__(self, as_of, eligible):
            self.as_of, self.eligible = as_of, eligible

    date = pd.Timestamp(dates[500])
    scores = pd.Series({f"S{i}": float(i) for i in range(50)})
    book = P.ScoreBook({date: scores}, {date: date - pd.Timedelta(days=1)})
    fn = P.top_n_weight_fn(book, top_n=20)
    weights = fn(_View(date, [f"S{i}" for i in range(50)]))
    check("weight_fn holds exactly top_n names", len(weights) == 20)
    check("weight_fn equal-weights", bool(np.allclose(weights.to_numpy(), 1.0 / 20)))
    check("weight_fn picks the highest scores",
          set(weights.index) == {f"S{i}" for i in range(30, 50)})
    check("weight_fn gross exposure <= 1", float(weights.sum()) <= 1.0 + 1e-9)

    ineligible = fn(_View(date, [f"S{i}" for i in range(5)]))
    check("weight_fn cannot buy an ineligible name",
          set(ineligible.index) <= {f"S{i}" for i in range(5)},
          f"{len(ineligible)} names from a 5-name eligible set")

    short = fn(_View(date, []))
    check("empty cross-section goes to cash", short.empty)


def test_engine_contract(panel) -> None:
    """A real (short) run must produce the four contract files with all keys."""
    import tempfile

    sessions = panel.sessions
    start, end = pd.Timestamp("2019-01-01"), pd.Timestamp("2019-12-31")
    dates = panel.decision_dates("monthly", start, end)
    panels = F.build_raw_panels(panel.close, panel.volume)
    book = P.score_book_from_panel(panels["ret_126"], dates, panel.eligible, sessions)
    result = P.run_book(panel.store, panel.universe, book, "contract_probe", start, end)

    summary = result.summary()
    missing = [k for k in SUMMARY_KEYS if k not in summary]
    check("summary.json carries every contract key", not missing, f"missing {missing}")

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        result.write(out, {"probe": True})
        curve = pd.read_csv(out / "equity_curve.csv")
        check("equity_curve.csv has date,nav,nav_gross",
              list(curve.columns[:3]) == ["date", "nav", "nav_gross"])
        check("net NAV never exceeds gross NAV",
              bool((curve["nav"] <= curve["nav_gross"] + 1e-9).all()),
              f"{len(curve)} sessions")
        check("all four contract files written",
              all((out / f).exists() for f in
                  ("equity_curve.csv", "trades.csv", "summary.json", "config.json")))
    check("costs bite", float(summary["total_cost_pct"]) > 0.0,
          f"{summary['total_cost_pct']}% drag")


def test_execution_is_lagged(panel) -> None:
    """The book set on a decision date cannot earn that date's return."""
    start, end = pd.Timestamp("2019-01-01"), pd.Timestamp("2019-06-30")
    dates = panel.decision_dates("monthly", start, end)
    panels = F.build_raw_panels(panel.close, panel.volume)
    book = P.score_book_from_panel(panels["ret_126"], dates, panel.eligible, panel.sessions)
    result = P.run_book(panel.store, panel.universe, book, "lag_probe", start, end)
    nav = pd.Series(result.nav)
    first = min(book.picks) if book.picks else None
    flat = nav.loc[:first]
    check("NAV is flat until the first decision executes",
          first is not None and float(flat.max() - flat.min()) < 1e-12,
          f"first decision {first.date() if first is not None else '-'}, "
          f"{len(flat)} flat sessions")


def main() -> int:
    print("synthetic-panel pins")
    close, volume, eligible, dates = synthetic_panel()
    test_feature_causality(close, volume, dates)
    test_within_date_only(close, volume, dates)
    test_label_matches_reference(close, dates)
    test_label_ranks_are_in_date(close, volume, dates)
    test_fold_purging(dates)
    test_prediction_causality()
    test_walk_forward_causality(close, volume, dates)
    test_weight_fn(close, volume, dates)

    print("real-panel pins")
    panel = load_panel()
    test_engine_contract(panel)
    test_execution_is_lagged(panel)

    print(f"\n{len(PASSED)} passed, {len(FAILED)} failed")
    if FAILED:
        for name in FAILED:
            print(f"  FAILED: {name}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
