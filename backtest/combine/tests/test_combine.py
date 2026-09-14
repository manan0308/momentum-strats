"""Tests for the strategy combiner. Run directly: ``python3 tests/test_combine.py``.

Covers hand-computed blend math (drift and monthly rebalance with costs), input
validation, and real runs against FABLE-15 / GOLDBEES / SILVERBEES.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

COMBINE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = COMBINE_DIR.parents[1]
sys.path.insert(0, str(COMBINE_DIR))

from blend_metrics import downside_deviation, performance_metrics  # noqa: E402
from combine import (  # noqa: E402
    FIXED_RESEARCH_SELECTED_COMPARATOR,
    CombineConfig,
    blend,
    rebalance_sessions,
    write_outputs,
)
from loaders import load_calendar, load_nav, parse_component_spec  # noqa: E402
from metrics_contract import SUMMARY_KEYS as SHARED_SUMMARY_KEYS  # noqa: E402
from artifact_contract import write_artifact_manifest  # noqa: E402
from collect_all_metrics import (  # noqa: E402
    FINALIZED_STATUS,
    _combine_component_attestation,
    _posture,
    validate_metric_source,
)
from data_api import INDEX_ASSET_PARQUET  # noqa: E402
from sweep_overlay import _spec_without_weight, format_markdown, parse_weight_grid, sweep  # noqa: E402

FABLE15_NAV = REPO_ROOT / "results" / "prior_research" / "navs" / "fable15_nav_full.csv"
FABLE15_VCP = REPO_ROOT / "results" / "prior_research" / "navs" / "fable15_nav_stack_vcp_full.csv"
GOLDBEES = REPO_ROOT / "data" / "overlays" / "GOLDBEES.csv"
SILVERBEES = REPO_ROOT / "data" / "overlays" / "SILVERBEES.csv"
NIFTY500 = REPO_ROOT / "data" / "indices" / "NIFTY500.csv"

SESSIONS = ["2024-01-30", "2024-01-31", "2024-02-01", "2024-02-02"]
CONTRACT_FILES = ("equity_curve.csv", "summary.json", "config.json", "components.csv",
                  "attribution.csv", "artifact_manifest.json")
SUMMARY_KEYS = (*SHARED_SUMMARY_KEYS, "total_return_pct", "ann_vol_pct", "n_sessions",
                "weights", "rebalance")

_failures: list[str] = []


# Standalone, a failed check is recorded and the run continues so that one
# invocation reports every failure. Under pytest that would be silent success —
# the suite would collect and always pass — so there we raise on the spot.
_STRICT: bool = "pytest" in sys.modules


def legacy_config(**kwargs) -> CombineConfig:
    """Existing fixture CSVs are intentional legacy inputs and must say so."""
    return CombineConfig(allow_legacy_sources=True, **kwargs)


def test_component_contract_is_strict_by_default_and_legacy_is_labelled(tmp_path: Path) -> None:
    legacy = tmp_path / "legacy.csv"
    write_series(legacy, ["2024-01-01", "2024-01-02"], [1.0, 1.1], "date,nav")
    expect_error(
        lambda: load_nav(legacy),
        "--allow-legacy-components",
        "bare CSV is rejected without explicit legacy posture",
    )
    accepted = load_nav(legacy, allow_legacy=True)
    assert accepted.source_posture == "explicit-legacy-override"

    run = tmp_path / "strict_run"
    run.mkdir()
    (run / "equity_curve.csv").write_text("date,nav\n2024-01-01,1\n2024-01-02,1.1\n")
    (run / "folds.csv").write_text(
        "fold,test_start,test_end\n1,2024-01-01,2024-01-02\n"
    )
    (run / "summary.json").write_text(json.dumps({
        "artifact_contract_version": 2,
        "run_type": "walkforward",
        "strategy": "fixture",
        "mode": "portfolio-walkforward",
        "start": "2024-01-01",
        "end": "2024-01-02",
        "universe": "fixture",
        "cagr_pct": 10.0,
        "sharpe": 1.0,
        "max_drawdown_pct": -1.0,
        "n_folds": 1,
    }))
    (run / "config.json").write_text(json.dumps({
        "artifact_contract_version": 2,
        "run_type": "walkforward",
    }))
    write_artifact_manifest(run, "walkforward", producer="test/strict_component")
    loaded = load_nav(run)
    assert loaded.source_posture == "strict-v2"
    assert loaded.artifact_contract_version == 2
    assert loaded.producer == "test/strict_component"
    assert loaded.source_artifact_id == "run:strict_run/equity_curve.csv"
    assert len(loaded.source_artifact_sha256 or "") == 64
    assert len(loaded.source_manifest_sha256 or "") == 64

    (run / "equity_curve.csv").write_text(
        "date,nav\n2024-01-01,1\n2024-01-02,9.9\n"
    )
    expect_error(
        lambda: load_nav(run),
        "manifest_",
        "tampered strict component is rejected",
    )
    expect_error(
        lambda: load_nav(run, allow_legacy=True),
        "cannot bypass v2 integrity",
        "legacy override cannot admit a tampered declared-v2 component",
    )


def test_fixed_gold_comparator_posture_is_in_every_v2_artifact(tmp_path: Path) -> None:
    """A fixed 40% gold result can never masquerade as blind/nested/WF evidence."""
    dates = ["2024-01-01", "2024-01-02", "2024-01-03"]
    calendar = tmp_path / "calendar.csv"
    equity = tmp_path / "equity.csv"
    gold = tmp_path / "gold.csv"
    synthetic_calendar(calendar, dates)
    write_series(equity, dates, [1.0, 1.1, 1.2], "date,nav")
    write_series(gold, dates, [1.0, 1.0, 1.1], "date,nav")
    result = blend(
        [
            parse_component_spec(f"MOMLOWVOL:{equity}:0.6"),
            parse_component_spec(f"GOLD:{gold}:0.4"),
        ],
        legacy_config(
            rebalance="monthly",
            cost_bps=10.0,
            calendar_path=calendar,
            research_posture=FIXED_RESEARCH_SELECTED_COMPARATOR,
        ),
    )
    out = tmp_path / "published"
    write_outputs(result, out, argv=["combine.py", "--research-posture",
                                     FIXED_RESEARCH_SELECTED_COMPARATOR])

    expected = "fixed research-selected comparator; not blind, nested, or walk-forward"
    summary = json.loads((out / "summary.json").read_text())
    config = json.loads((out / "config.json").read_text())
    manifest = json.loads((out / "artifact_manifest.json").read_text())
    for payload in (summary, config, manifest["metadata"]):
        assert payload["research_posture_id"] == FIXED_RESEARCH_SELECTED_COMPARATOR
        assert payload["research_posture"] == expected
        assert payload["blend_is_blind"] is False
        assert payload["blend_is_nested"] is False
        assert payload["blend_is_walkforward"] is False

    default_label = CombineConfig().research_posture_label
    assert "not blind, nested, or walk-forward" in default_label
    try:
        CombineConfig(research_posture="blind-walkforward")
    except ValueError as exc:
        assert "research_posture must be one of" in str(exc)
    else:
        raise AssertionError("unsupported research posture was accepted")


def test_canonical_index_asset_source_and_calendar() -> None:
    spec = parse_component_spec("GOLD:index:ETF_GOLDBEES:1.0")
    loaded = load_nav(spec.path)
    assert loaded.kind == "canonical_index_asset"
    assert loaded.source == INDEX_ASSET_PARQUET
    assert loaded.source_artifact_id == "index:ETF_GOLDBEES@indices.parquet"
    assert len(loaded.source_artifact_sha256 or "") == 64
    assert loaded.nav.index.min() == pd.Timestamp("2007-03-19")
    calendar = load_calendar(Path("index:NIFTY500"))
    assert calendar.min() == pd.Timestamp("1995-01-01")
    assert calendar.max() >= loaded.nav.index.max()
    swept = _spec_without_weight("GOLD:index:ETF_GOLDBEES", None)
    assert swept.path == Path("index:ETF_GOLDBEES")
    assert swept.weight == 1.0


def test_real_lowvol_gold_blend_has_attested_component_dag(tmp_path: Path) -> None:
    lowvol = REPO_ROOT / "backtest" / "outputs" / (
        "dropin_mom_lowvol_top500_wf_g13b_fhfix_top500_2000_2026"
    )
    assert lowvol.is_dir(), "real finalized low-volatility component is required"
    result = blend(
        [
            parse_component_spec(f"MOMLOWVOL:{lowvol}:0.6"),
            parse_component_spec("GOLD:index:ETF_GOLDBEES:0.4"),
        ],
        CombineConfig(
            rebalance="monthly",
            cost_bps=10.0,
            calendar_path=Path("index:NIFTY500"),
            research_posture=FIXED_RESEARCH_SELECTED_COMPARATOR,
        ),
    )
    out = tmp_path / "real_lowvol_gold"
    write_outputs(result, out, argv=["combine.py", "real-lowvol-gold-regression"])

    attested, reason = _combine_component_attestation(out)
    assert attested, reason
    accepted, reason, status = validate_metric_source(out / "summary.json")
    assert accepted, reason
    assert status == FINALIZED_STATUS
    summary = json.loads((out / "summary.json").read_text())
    assert _posture(summary, status)["quote_eligible"] is False


def check(condition: bool, message: str) -> None:
    if condition:
        print(f"  ok   {message}")
        return
    print(f"  FAIL {message}")
    _failures.append(message)
    if _STRICT:
        raise AssertionError(message)


def check_close(actual: float, expected: float, message: str, tol: float = 1e-9) -> None:
    check(abs(actual - expected) <= tol, f"{message} (got {actual!r}, want {expected!r})")


def expect_error(fn, needle: str, message: str) -> None:
    try:
        fn()
    except (ValueError, FileNotFoundError) as exc:
        check(needle.lower() in str(exc).lower(),
              f"{message} -> raised {type(exc).__name__}: {exc}")
    else:
        check(False, f"{message} -> no error raised")


def write_series(path: Path, dates: list[str], values: list[float], header: str) -> None:
    lines = [header] + [f"{d},{v!r}" for d, v in zip(dates, values)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def synthetic_calendar(path: Path, dates: list[str]) -> None:
    lines = ["date,open,high,low,close"] + [f"{d},1,1,1,1" for d in dates]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- (a)
def test_hand_computed_blend(tmp: Path) -> None:
    """FLAT (0%/day) + GROW (+10%/day) at 50/50, drift and monthly-rebalanced."""
    print("\n(a) hand-computed blend math")
    calendar = tmp / "cal.csv"
    synthetic_calendar(calendar, SESSIONS)
    flat, grow = tmp / "flat.csv", tmp / "grow.csv"
    write_series(flat, SESSIONS, [1.0, 1.0, 1.0, 1.0], ",0")
    write_series(grow, SESSIONS, [1.0, 1.1, 1.21, 1.331], "date,nav")

    specs = [parse_component_spec(f"FLAT:{flat}:0.5"), parse_component_spec(f"GROW:{grow}:0.5")]

    drift = blend(specs, legacy_config(rebalance="none", cost_bps=0.0, calendar_path=calendar))
    # nav_t = 0.5 + 0.5 * 1.1^t with friction disabled.
    for i, expected in enumerate([1.0, 1.05, 1.105, 1.1655]):
        check_close(float(drift.nav.iloc[i]), expected, f"drift nav[{i}]", tol=1e-12)
    check(drift.rebalance_dates == [], "rebalance none -> no rebalance dates")
    check_close(float(drift.costs.sum()), 0.0, "drift incurs no cost", tol=1e-15)

    monthly = blend(specs, legacy_config(rebalance="monthly", cost_bps=10.0,
                                         calendar_path=calendar))
    # 2024-01-31 is the only interior month-end. At its close the sleeves hold
    # [0.5, 0.55] (nav 1.05); targets are [0.525, 0.525] so the traded notional is
    # 0.025 + 0.025 = 0.05. The opening acquisition also trades 1.0, so total
    # day-1 notional is 1.05 and cost is 0.00105 -> nav 1.04895.
    expected_monthly = [1.0, 1.04895, 1.1013975, 1.15908975]
    for i, expected in enumerate(expected_monthly):
        check_close(float(monthly.nav.iloc[i]), expected, f"monthly nav[{i}]", tol=1e-12)
    check([d.strftime("%Y-%m-%d") for d in monthly.rebalance_dates] == ["2024-01-31"],
          "monthly rebalance hits 2024-01-31 only (first/last session excluded)")
    check_close(float(monthly.costs.sum()), 0.00105, "opening + monthly cost total", tol=1e-15)
    check_close(float(monthly.weight_drift.loc["2024-01-31", "GROW"]), 0.55 / 1.05,
                "drifted GROW weight recorded pre-rebalance", tol=1e-12)

    # Attribution must reconcile exactly with the NAV change.
    row = monthly.attribution[monthly.attribution["period"] == "ALL"].iloc[0]
    parts = float(row["FLAT_contrib_pct"] + row["GROW_contrib_pct"] + row["cost_pct"])
    check_close(parts, float(row["total_return_pct"]), "attribution sums to total return",
                tol=1e-9)
    check_close(float(row["total_return_pct"]), (1.15908975 - 1.0) * 100.0,
                "ALL total_return_pct", tol=1e-9)
    check_close(float(row["FLAT_contrib_pct"]), 0.0, "FLAT contributes nothing", tol=1e-12)

    # Zero-cost control: rebalance to [0.525, 0.525] at 1.05, then GROW compounds twice
    # from 0.525 -> nav 0.525 + 0.525 * 1.21 = 1.16025.
    free = blend(specs, legacy_config(rebalance="monthly", cost_bps=0.0,
                                      calendar_path=calendar))
    check_close(float(free.nav.iloc[-1]), 1.16025, "cost_bps=0 rebalanced nav[-1]", tol=1e-12)
    check_close(float(free.costs.sum()), 0.0, "cost_bps=0 charges nothing", tol=1e-15)

    # All four sample sessions fall in ISO week 5 of 2024 (Tue-Fri), and that week's last
    # session is the final session, which is never a rebalance date.
    weekly_short = rebalance_sessions(pd.DatetimeIndex(pd.to_datetime(SESSIONS)), "weekly")
    check(weekly_short == [], f"weekly: single ISO week -> no interior date (got {weekly_short})")

    # A three-week sample: Fridays 2024-01-05 and 2024-01-12 are interior week ends;
    # 2024-01-19 is the final session and so is excluded.
    span = pd.bdate_range("2024-01-01", "2024-01-19")
    weekly = [d.strftime("%Y-%m-%d") for d in rebalance_sessions(span, "weekly")]
    check(weekly == ["2024-01-05", "2024-01-12"], f"weekly week-ends over 3 weeks (got {weekly})")
    monthly_span = [d.strftime("%Y-%m-%d")
                    for d in rebalance_sessions(pd.bdate_range("2024-01-01", "2024-03-15"),
                                                "monthly")]
    check(monthly_span == ["2024-01-31", "2024-02-29"],
          f"monthly month-ends over 2.5 months (got {monthly_span})")


# --------------------------------------------------------------------------- (b)
def test_validation(tmp: Path) -> None:
    print("\n(b) input validation")
    calendar = tmp / "cal.csv"
    flat, grow = tmp / "flat.csv", tmp / "grow.csv"
    cfg = legacy_config(calendar_path=calendar)

    expect_error(lambda: blend([parse_component_spec(f"A:{flat}:0.5"),
                                parse_component_spec(f"B:{grow}:0.4")], cfg),
                 "must sum to 1.0", "weights summing to 0.9")
    expect_error(lambda: blend([parse_component_spec(f"A:{flat}:60"),
                                parse_component_spec(f"B:{grow}:40")], cfg),
                 "divide by 100", "percentage-style weights get a hint")
    expect_error(lambda: blend([parse_component_spec(f"A:{flat}:0.5"),
                                parse_component_spec(f"A:{grow}:0.5")], cfg),
                 "duplicate component names", "duplicate names")
    expect_error(lambda: blend([], cfg), "at least one --component", "no components")
    expect_error(lambda: parse_component_spec(f"A:{flat}"), "NAME:path:weight", "missing weight")
    expect_error(lambda: parse_component_spec(f"A:{flat}:notanumber:alsonot"), "not a number",
                 "non-numeric weight")
    expect_error(lambda: parse_component_spec(f"A:{flat}:-0.5"), "must be positive",
                 "negative weight")
    expect_error(lambda: blend([parse_component_spec(f"A:{tmp / 'nope.csv'}:1.0")], cfg),
                 "not found", "missing file")
    expect_error(lambda: blend([parse_component_spec(f"A:{tmp}:1.0")], cfg),
                 "equity_curve.csv", "directory without equity_curve.csv")

    # A multi-column CSV with no obvious value column must ask for --nav-col.
    ambiguous = tmp / "ambiguous.csv"
    ambiguous.write_text("date,a,b\n2024-01-30,1,2\n2024-01-31,1,2\n", encoding="utf-8")
    expect_error(lambda: blend([parse_component_spec(f"A:{ambiguous}:1.0")], cfg),
                 "--nav-col", "ambiguous columns require --nav-col")
    expect_error(lambda: blend([parse_component_spec(f"A:{ambiguous}:1.0:missing")], cfg),
                 "not found", "unknown --nav-col name")

    negative = tmp / "negative.csv"
    negative.write_text("date,nav\n2024-01-30,1.0\n2024-01-31,-1.0\n", encoding="utf-8")
    expect_error(lambda: blend([parse_component_spec(f"A:{negative}:1.0")], cfg),
                 "non-positive", "negative NAV values")

    duplicated = tmp / "dupe.csv"
    duplicated.write_text("date,nav\n2024-01-30,1.0\n2024-01-30,1.1\n", encoding="utf-8")
    expect_error(lambda: blend([parse_component_spec(f"A:{duplicated}:1.0")], cfg),
                 "duplicate dates", "duplicate dates in a series")

    # Non-overlapping series -> empty window, with a pointer to --allow-late-start.
    early, late = tmp / "early.csv", tmp / "late.csv"
    write_series(early, ["2020-01-01", "2020-01-02"], [1.0, 1.0], "date,nav")
    write_series(late, ["2026-01-01", "2026-01-02"], [1.0, 1.0], "date,nav")
    expect_error(lambda: blend([parse_component_spec(f"E:{early}:0.5"),
                                parse_component_spec(f"L:{late}:0.5")], cfg),
                 "empty blend window", "non-overlapping components")


def test_opening_cost_and_bounded_forward_fill(tmp: Path) -> None:
    """Opening purchases pay once; stale component values cannot fill forever."""
    dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2024-01-01", periods=10)]
    calendar = tmp / "bounded_calendar.csv"
    synthetic_calendar(calendar, dates)
    flat = tmp / "bounded_flat.csv"
    write_series(flat, dates, [1.0] * len(dates), "date,nav")

    opened = blend(
        [parse_component_spec(f"FLAT:{flat}:1.0")],
        legacy_config(rebalance="none", cost_bps=10.0, calendar_path=calendar),
    )
    check_close(float(opened.traded.sum()), 1.0, "opening acquisition trades full NAV")
    check_close(float(opened.costs.sum()), 0.001, "opening acquisition pays one side")
    check_close(float(opened.nav.iloc[-1]), 0.999, "opening fee reduces net NAV")
    check_close(float(opened.nav_gross.iloc[-1]), 1.0, "gross NAV suppresses opening fee")
    check_close(float(opened.summary["total_cost_pct"]), 0.1,
                "terminal friction drag includes opening fee", tol=1e-12)

    gapped = tmp / "gapped.csv"
    # Six missing reference sessions between two real observations.
    write_series(gapped, [dates[0], dates[7], dates[9]], [1.0, 1.1, 1.2], "date,nav")
    expect_error(
        lambda: blend(
            [parse_component_spec(f"GAP:{gapped}:1.0")],
            legacy_config(rebalance="none", cost_bps=0.0, calendar_path=calendar,
                          max_ffill_sessions=2),
        ),
        "bounded forward-fill",
        "long internal gap is rejected",
    )
    allowed = blend(
        [parse_component_spec(f"GAP:{gapped}:1.0")],
        legacy_config(rebalance="none", cost_bps=0.0, calendar_path=calendar,
                      max_ffill_sessions=6),
    )
    check(allowed.alignment_stats["GAP"]["max_consecutive_forward_fill"] == 6,
          "deliberately raised bound is recorded in alignment evidence")

    short = tmp / "short.csv"
    write_series(short, dates[:5], [1.0] * 5, "date,nav")
    expect_error(
        lambda: blend(
            [parse_component_spec(f"SHORT:{short}:1.0")],
            legacy_config(rebalance="none", cost_bps=0.0, calendar_path=calendar,
                          end=pd.Timestamp(dates[-1])),
        ),
        "exceeds component coverage",
        "explicit end cannot silently forward-fill a truncated tail",
    )


# --------------------------------------------------------------------------- (c)
def test_real_fable15_gold(tmp: Path) -> None:
    print("\n(c) REAL: FABLE-15 70% + GOLDBEES 30%, monthly, 10bps")
    specs = [parse_component_spec(f"FABLE15:{FABLE15_NAV}:0.7"),
             parse_component_spec(f"GOLD:{GOLDBEES}:0.3")]
    result = blend(specs, legacy_config(rebalance="monthly", cost_bps=10.0,
                                        calendar_path=NIFTY500))
    out = tmp / "fable15_gold"
    write_outputs(result, out, argv=["test"])

    for name in CONTRACT_FILES:
        check((out / name).exists(), f"wrote {name}")
    curve = pd.read_csv(out / "equity_curve.csv")
    check(list(curve.columns) == ["date", "nav", "nav_gross"],
          f"equity_curve columns {list(curve.columns)}")
    check_close(float(curve["nav"].iloc[0]), 1.0, "equity curve starts at 1.0", tol=1e-12)
    check(curve["nav"].notna().all() and (curve["nav"] > 0).all(), "NAV is positive throughout")

    summary = json.loads((out / "summary.json").read_text())
    missing = [k for k in SUMMARY_KEYS if k not in summary]
    check(not missing, f"summary.json has the contract keys (missing: {missing})")
    check(summary["start"] == "2020-07-01", f"blend start {summary['start']}")
    check(summary["end"] == "2026-07-10",
          f"blend end {summary['end']} = earliest component end (FABLE-15 stops 2026-07-10)")
    check(summary["weights"] == {"FABLE15": 0.7, "GOLD": 0.3}, "weights echoed")

    manifest = json.loads((out / "artifact_manifest.json").read_text())
    check(manifest["run_type"] == "combine", "manifest identifies a combine run")
    published = {path.name for path in out.iterdir() if path.name != "artifact_manifest.json"}
    check({row["path"] for row in manifest["artifacts"]} == published,
          "manifest inventories every published artifact")

    attribution = pd.read_csv(out / "attribution.csv")
    row = attribution[attribution["period"] == "ALL"].iloc[0]
    parts = float(row["FABLE15_contrib_pct"] + row["GOLD_contrib_pct"] + row["cost_pct"])
    check_close(parts, float(row["total_return_pct"]), "real attribution reconciles", tol=1e-6)

    components = pd.read_csv(out / "components.csv")
    check_close(float(components["weight_FABLE15"].iloc[0]), 0.7, "day-0 weight is the target",
                tol=1e-12)
    check(abs(float(components[["weight_FABLE15", "weight_GOLD"]].sum(axis=1).max()) - 1.0) < 1e-9,
          "weights sum to 1 every day")

    print(f"    CAGR {summary['cagr_pct']:.2f}%  Sharpe {summary['sharpe']:.2f}  "
          f"Sortino {summary['sortino']:.2f}  MaxDD {summary['max_drawdown_pct']:.2f}%  "
          f"Calmar {summary['calmar']:.2f}  vol {summary['ann_vol_pct']:.2f}%")
    print(f"    rebalances {summary['n_rebalances']}  total cost "
          f"{summary['total_cost_pct']:.2f}%  turnover {summary['turnover_pct_per_yr']:.1f}%/yr")
    for name, stats in summary["component_metrics"].items():
        print(f"    standalone {name:<8} CAGR {stats['cagr_pct']:.2f}%  "
              f"Sharpe {stats['sharpe']:.2f}  MaxDD {stats['max_drawdown_pct']:.2f}%")


# --------------------------------------------------------------------------- (d)
def test_real_sweep(tmp: Path) -> None:
    print("\n(d) REAL sweep: FABLE-15 x GOLDBEES, 0-50% overlay, monthly, 10bps")
    table = sweep(parse_component_spec(f"FABLE15:{FABLE15_NAV}:1.0"),
                  parse_component_spec(f"GOLD:{GOLDBEES}:1.0"),
                  parse_weight_grid("0:50:5"),
                  legacy_config(rebalance="monthly", cost_bps=10.0, calendar_path=NIFTY500),
                  out_dir=tmp / "sweep")
    check(len(table) == 11, f"11 rows for 0:50:5 (got {len(table)})")
    check(table["overlay_weight_pct"].tolist() == [0.0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50],
          "weight grid")
    check_close(float(table.loc[0, "total_cost_pct"]), 0.1,
                "0% overlay still pays the base sleeve's opening acquisition", tol=1e-9)
    check(table["cagr_pct"].notna().all() and table["sharpe"].notna().all(),
          "every row scored")
    print()
    print(table.to_string(index=False, float_format=lambda v: f"{v:.2f}"))
    (tmp / "sweep").mkdir(parents=True, exist_ok=True)
    (tmp / "sweep" / "overlay_sweep.md").write_text(format_markdown(table), encoding="utf-8")
    check((tmp / "sweep" / "overlay_sweep.md").exists(), "markdown summary renders")


# --------------------------------------------------------------------------- (e)
def test_late_start_silver(tmp: Path) -> None:
    print("\n(e) REAL late start: FABLE-15 50% + GOLD 30% + SILVER 20% (silver lists 2022-02)")
    specs = [parse_component_spec(f"FABLE15:{FABLE15_NAV}:0.5"),
             parse_component_spec(f"GOLD:{GOLDBEES}:0.3"),
             parse_component_spec(f"SILVER:{SILVERBEES}:0.2")]
    strict = blend(specs, legacy_config(rebalance="monthly", cost_bps=10.0,
                                        calendar_path=NIFTY500))
    check(strict.summary["start"] == "2022-02-07",
          f"default starts when all three exist: {strict.summary['start']}")
    check(strict.late_components == {}, "no late components under the default rule")

    # Bare --allow-late-start runs back to the *earliest* component (GOLDBEES), which
    # means years of a largely uninvested portfolio. That must be visible, not silent.
    bare = blend(specs, legacy_config(rebalance="monthly", cost_bps=10.0,
                                      allow_late_start=True, calendar_path=NIFTY500))
    expected_start = load_nav(GOLDBEES, allow_legacy=True).nav.index.min().strftime("%Y-%m-%d")
    check(bare.summary["start"] == expected_start,
          f"bare --allow-late-start reaches the earliest component: {bare.summary['start']}")
    check_close(bare.invested_weight_at_start, 0.3,
                "only GOLD's 30% is invested on day 1", tol=1e-12)
    in_cash = bare.summary["pct_sessions_in_cash"]
    check(in_cash["FABLE15"] > 25.0 and in_cash["SILVER"] > 25.0,
          f"cash-drag is reported per component: {in_cash}")

    # The useful form: allow the late sleeve but pin the start to the base strategy.
    lenient = blend(specs, legacy_config(rebalance="monthly", cost_bps=10.0,
                                        allow_late_start=True, start=pd.Timestamp("2020-07-01"),
                                        calendar_path=NIFTY500))
    check(lenient.summary["start"] == "2020-07-01",
          f"--allow-late-start --start 2020-07-01: {lenient.summary['start']}")
    check("SILVER" in lenient.late_components, "SILVER flagged as late")
    silver_nav = lenient.component_nav["SILVER"]
    check(silver_nav.loc[:"2022-02-04"].isna().all(),
          "SILVER component nav is NaN before it lists")
    early_weight = float(lenient.weight_drift.loc["2020-07-02", "SILVER"])
    check(abs(early_weight - 0.2) < 0.02,
          f"SILVER weight sits near 0.20 in cash pre-listing (got {early_weight:.4f})")
    check(float(lenient.nav.iloc[0]) == 1.0, "late-start blend still starts at 1.0")
    check_close(lenient.invested_weight_at_start, 0.8,
                "80% invested on day 1, silver's 20% in cash", tol=1e-12)
    for label, result in (("strict ", strict), ("bare   ", bare), ("pinned ", lenient)):
        print(f"    {label} {result.summary['start']}..{result.summary['end']}  "
              f"CAGR {result.summary['cagr_pct']:.2f}%  "
              f"Sharpe {result.summary['sharpe']:.2f}  "
              f"MaxDD {result.summary['max_drawdown_pct']:.2f}%  "
              f"invested@start {result.invested_weight_at_start:.0%}")


# --------------------------------------------------------------------------- (f)
def test_loader_forms(tmp: Path) -> None:
    print("\n(f) component path forms")
    # Run-directory form: equity_curve.csv inside a directory.
    run_dir = tmp / "run"
    run_dir.mkdir()
    write_series(run_dir / "equity_curve.csv", SESSIONS, [1.0, 1.01, 1.02, 1.03], "date,nav")
    calendar = tmp / "cal.csv"
    synthetic_calendar(calendar, SESSIONS)
    result = blend([parse_component_spec(f"RUN:{run_dir}:1.0")],
                   legacy_config(rebalance="none", cost_bps=0.0, calendar_path=calendar))
    check_close(float(result.nav.iloc[-1]), 1.03, "run-dir form reads equity_curve.csv", tol=1e-12)

    # Unnamed-index form (header ",0") as written by the real strategy files.
    two_col = blend([parse_component_spec(f"NAV:{FABLE15_NAV}:1.0")],
                    legacy_config(rebalance="none", cost_bps=0.0, calendar_path=NIFTY500))
    check_close(float(two_col.nav.iloc[-1]), 8.508223224822652,
                "unnamed-index CSV passes NAV through unchanged", tol=1e-9)

    # OHLCV form picks close; --nav-col overrides it on the same real file.
    on_close = blend([parse_component_spec(f"G:{GOLDBEES}:1.0")],
                     legacy_config(rebalance="none", cost_bps=0.0, calendar_path=NIFTY500))
    on_open = blend([parse_component_spec(f"G:{GOLDBEES}:1.0:open")],
                    legacy_config(rebalance="none", cost_bps=0.0, calendar_path=NIFTY500))
    check(abs(float(on_close.nav.iloc[-1]) - float(on_open.nav.iloc[-1])) > 1e-6,
          "OHLCV defaults to close and --nav-col switches to open")
    legacy_gold = load_nav(GOLDBEES, allow_legacy=True).nav
    check_close(float(on_close.nav.iloc[-1]), float(legacy_gold.iloc[-1] / legacy_gold.iloc[0]),
                "GOLDBEES close-to-close total growth", tol=1e-6)

    # A path containing a colon still parses (weight is the trailing float).
    odd = tmp / "od:d"
    odd.mkdir()
    write_series(odd / "equity_curve.csv", SESSIONS, [1.0, 1.0, 1.0, 1.0], "date,nav")
    spec = parse_component_spec(f"ODD:{odd}:0.5:nav")
    check(spec.path == odd and spec.weight == 0.5 and spec.nav_col == "nav",
          f"colon in path parses (path={spec.path}, w={spec.weight}, col={spec.nav_col})")

    # Two strategy sleeves blended together (no overlay asset involved).
    sleeves = blend([parse_component_spec(f"MOM:{FABLE15_NAV}:0.5"),
                     parse_component_spec(f"VCP:{FABLE15_VCP}:0.5")],
                    legacy_config(rebalance="monthly", cost_bps=10.0, calendar_path=NIFTY500))
    check(sleeves.summary["n_components"] == 2, "strategy+strategy blend runs")
    print(f"    FABLE15 50% + VCP 50%: CAGR {sleeves.summary['cagr_pct']:.2f}%  "
          f"Sharpe {sleeves.summary['sharpe']:.2f}  "
          f"MaxDD {sleeves.summary['max_drawdown_pct']:.2f}%")


# --------------------------------------------------------------------------- (g)
def test_sortino_matches_visualiser(tmp: Path) -> None:
    """Sortino must equal visualiser/metrics.py exactly (Bawa-Lindenberg)."""
    print("\n(g) metric agreement with visualiser/metrics.py")
    visualiser = REPO_ROOT / "results" / "app" / "visualiser"
    if not (visualiser / "metrics.py").exists():
        check(False, f"visualiser/metrics.py not found at {visualiser}")
        return
    sys.path.insert(0, str(visualiser))
    import metrics as vis_metrics  # visualiser/metrics.py — importable only because

    # this package's own module is `blend_metrics`, not a second bare `metrics`.
    rng = np.random.default_rng(7)
    index = pd.bdate_range("2015-01-01", periods=1500)
    rets = rng.normal(0.0006, 0.011, len(index))
    rets[0] = 0.0
    nav = pd.Series(np.cumprod(1.0 + rets), index=index, name="nav")

    mine = performance_metrics(nav)
    theirs = vis_metrics.curve_metrics(nav, "x").to_dict()
    for ours_key, theirs_key in (("sortino", "sortino"), ("sharpe", "sharpe"),
                                 ("cagr_pct", "cagr_pct"), ("ann_vol_pct", "ann_volatility_pct"),
                                 ("calmar", "calmar")):
        check_close(mine[ours_key], theirs[theirs_key],
                    f"{ours_key} matches visualiser", tol=1e-12)

    # Deliberate divergence: we (and engine.py) report max drawdown NEGATIVE,
    # the visualiser reports the same number positive. Magnitudes must agree.
    check_close(abs(mine["max_drawdown_pct"]), abs(theirs["max_drawdown_pct"]),
                "max drawdown magnitude matches visualiser", tol=1e-12)
    check(mine["max_drawdown_pct"] < 0.0,
          f"our max_drawdown_pct stays negative ({mine['max_drawdown_pct']:.4f}) while "
          f"visualiser reports {theirs['max_drawdown_pct']:+.4f}")

    # Bawa-Lindenberg averages squared shortfalls over ALL observations. The
    # demeaned std of just the losing days is a different (larger Sortino) number.
    daily = nav.pct_change().dropna()
    losses_only = float(daily.mean() / daily[daily < 0].std(ddof=1) * np.sqrt(252))
    relative_gap = abs(losses_only - mine["sortino"]) / abs(mine["sortino"])
    check(relative_gap > 0.05,
          f"the old losses-only formula is materially different "
          f"({losses_only:.4f} vs correct {mine['sortino']:.4f}, "
          f"{relative_gap:.1%} apart)")
    check_close(downside_deviation(daily),
                float(np.sqrt(np.mean(np.minimum(daily.to_numpy(), 0.0) ** 2)) * np.sqrt(252)),
                "downside deviation is RMS shortfall over all observations", tol=1e-15)
    print(f"    sortino {mine['sortino']:.6f} (visualiser {theirs['sortino']:.6f}); "
          f"losses-only formula would have said {losses_only:.6f}")


# --------------------------------------------------------------------------- (h)
def test_cost_normalisation(tmp: Path) -> None:
    """Cost must be normalised per day, not divided by the day-1 NAV."""
    print("\n(h) cost normalisation")
    specs = [parse_component_spec(f"FABLE15:{FABLE15_NAV}:0.7"),
             parse_component_spec(f"GOLD:{GOLDBEES}:0.3")]
    config = legacy_config(rebalance="monthly", cost_bps=10.0, calendar_path=NIFTY500)
    result = blend(specs, config)
    summary = result.summary

    per_day = float((result.costs / result.nav).sum() * 100.0)
    check_close(summary["explicit_cost_rate_pct"], per_day,
                "explicit_cost_rate_pct is sum(cost_t / nav_t)", tol=1e-9)
    terminal_drag = (1.0 - float(result.nav.iloc[-1] / result.nav_gross.iloc[-1])) * 100.0
    check_close(summary["total_cost_pct"], terminal_drag,
                "total_cost_pct is terminal net-vs-gross drag", tol=1e-12)
    years = (result.nav.index[-1] - result.nav.index[0]).days / 365.25
    check_close(summary["cost_drag_pct_per_yr"], terminal_drag / years,
                "cost_drag_pct_per_yr annualises terminal drag", tol=1e-9)

    naive = float(result.costs.sum() / result.nav.iloc[0] * 100.0)
    growth = float(result.nav.iloc[-1] / result.nav.iloc[0])
    check(naive > per_day * 2.0,
          f"the nav[0] base overstates cost on a {growth:.2f}x run "
          f"({naive:.4f}% vs honest {per_day:.4f}%)")

    # The exact CAGR cost: same blend with costs switched off.
    free = blend(specs, legacy_config(rebalance="monthly", cost_bps=0.0,
                                      calendar_path=NIFTY500))
    true_drag = free.summary["cagr_pct"] - summary["cagr_pct"]
    check(true_drag > 0.0, f"turning costs off raises CAGR (true drag {true_drag:.4f} pp/yr)")
    check(summary["cost_drag_pct_per_yr"] < naive / years,
          "reported drag no longer inflated by the nav[0] base")

    # attribution.csv keeps the window-opening NAV as its base on purpose: that is
    # what makes its columns add up. It is a different number, and must stay exact.
    row = result.attribution[result.attribution["period"] == "ALL"].iloc[0]
    parts = float(row["FABLE15_contrib_pct"] + row["GOLD_contrib_pct"] + row["cost_pct"])
    check_close(parts, float(row["total_return_pct"]),
                "attribution still reconciles exactly", tol=1e-6)
    print(f"    total_cost_pct {summary['total_cost_pct']:.4f}% (naive nav[0] base would say "
          f"{naive:.4f}%)  drag {summary['cost_drag_pct_per_yr']:.4f}%/yr  "
          f"exact CAGR drag {true_drag:.4f} pp/yr")


# --------------------------------------------------------------------------- (i)
def test_calendar_guard_and_timezones(tmp: Path) -> None:
    """A too-coarse calendar must hard-error; tz-aware dates must just work."""
    print("\n(i) calendar-density guard and timezone handling")
    # Month-end-only calendar against a daily component: ~95% of its sessions vanish.
    sessions = pd.DatetimeIndex(pd.to_datetime(pd.read_csv(NIFTY500)["date"]))
    monthly = sorted({(d.year, d.month): d for d in sessions}.values())
    sparse = tmp / "sparse_cal.csv"
    sparse.write_text("date,open,high,low,close\n"
                      + "".join(f"{d.date()},1,1,1,1\n" for d in monthly), encoding="utf-8")
    specs = [parse_component_spec(f"FABLE15:{FABLE15_NAV}:1.0")]
    expect_error(lambda: blend(specs, legacy_config(rebalance="none", calendar_path=sparse)),
                 "missing from the reference calendar", "coarse calendar is refused")
    expect_error(lambda: blend(specs, legacy_config(rebalance="none", calendar_path=sparse)),
                 "FABLE15", "the error names the offending component")

    loose = blend(specs, legacy_config(rebalance="none", calendar_path=sparse,
                                       allow_sparse_calendar=True))
    dense = blend(specs, legacy_config(rebalance="none", calendar_path=NIFTY500))
    check(loose.summary["n_sessions"] < dense.summary["n_sessions"] / 10,
          "--allow-sparse-calendar overrides the guard")
    check(abs(loose.summary["sharpe"] - dense.summary["sharpe"]) > 1.0,
          f"and this is why the guard exists: Sharpe {dense.summary['sharpe']:.2f} -> "
          f"{loose.summary['sharpe']:.2f} on the same strategy")

    # tz-aware dates: identical series, one written with +05:30 offsets.
    dates = [d.strftime("%Y-%m-%d") for d in sessions[:40]]
    values = [1.0 + 0.01 * i for i in range(40)]
    naive_csv, aware_csv = tmp / "tz_naive.csv", tmp / "tz_aware.csv"
    write_series(naive_csv, dates, values, "date,nav")
    aware_csv.write_text("date,nav\n" + "".join(
        f"{d}T00:00:00+05:30,{v!r}\n" for d, v in zip(dates, values)), encoding="utf-8")
    config = legacy_config(rebalance="none", cost_bps=0.0, calendar_path=NIFTY500)
    naive_run = blend([parse_component_spec(f"N:{naive_csv}:1.0")], config)
    aware_run = blend([parse_component_spec(f"A:{aware_csv}:1.0")], config)
    check_close(float(aware_run.nav.iloc[-1]), float(naive_run.nav.iloc[-1]),
                "tz-aware series matches its tz-naive twin", tol=1e-12)
    mixed = blend([parse_component_spec(f"A:{aware_csv}:0.5"),
                   parse_component_spec(f"N:{naive_csv}:0.5")], config)
    check_close(float(mixed.nav.iloc[-1]), float(naive_run.nav.iloc[-1]),
                "tz-aware and tz-naive components blend together", tol=1e-12)
    print(f"    dense Sharpe {dense.summary['sharpe']:.2f} vs sparse-calendar "
          f"{loose.summary['sharpe']:.2f} ({dense.summary['n_sessions']} -> "
          f"{loose.summary['n_sessions']} sessions)")


def main() -> int:
    for path in (FABLE15_NAV, GOLDBEES, SILVERBEES, NIFTY500):
        if not path.exists():
            print(f"missing required input: {path}")
            return 2
    tmp = Path(tempfile.mkdtemp(prefix="combine_tests_"))
    try:
        test_hand_computed_blend(tmp)
        test_validation(tmp)
        test_opening_cost_and_bounded_forward_fill(tmp)
        test_real_fable15_gold(tmp)
        test_real_sweep(tmp)
        test_late_start_silver(tmp)
        test_loader_forms(tmp)
        test_sortino_matches_visualiser(tmp)
        test_cost_normalisation(tmp)
        test_calendar_guard_and_timezones(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n" + "=" * 70)
    if _failures:
        print(f"{len(_failures)} FAILURE(S):")
        for message in _failures:
            print(f"  - {message}")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
