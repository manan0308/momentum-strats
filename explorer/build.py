"""Extract only the validated, comparable strategy NAVs for the browser."""
import csv
import hashlib
import json
import math
import statistics
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "backtest" / "outputs"
GENERATION = "20260812T115652.406683Z-cc4c723088b1"
CONTRACT = "20fad9f7322a63a7fa3dda212eb2486ba2e22282546b22d632f4bd8aecb236cf"

# Deliberate allowlist. New runs require a review of window, data and evidence.
FAMILIES = [
    ("Calm & fresh", "dropin_calm_fresh_top{}_wf_g15_clean_2012_2026", "matrix",
     "Rebuilds an equal-weight portfolio monthly from the highest rotation scores."),
    ("Low-volatility momentum", "dropin_mom_lowvol_top{}_wf_g15_clean_2012_2026", "matrix",
     "Ranks momentum within a lower-volatility subset and skips the most recent month."),
    ("Changepoint momentum", "dropin_cpd_lite_top{}_wf_g15_clean_2012_2026", "matrix",
     "Screens out stocks showing a change in trading regime over 63 sessions."),
    ("Volatility-scaled momentum", "dropin_csmom_volscaled_top{}_wf_g15_clean_2012_2026", "matrix",
     "Weights momentum stocks by inverse volatility with a 15% cap per holding."),
    ("Kaufman adaptive swing", "canonical_g15_clean_kaufman_adaptive_swing_top{}_wf_2012_2026", "matrix",
     "Runs adaptive swing entries and exits across one continuous portfolio."),
    ("Weinstein Stage 2", "canonical_g15_weinstein_literal_sma_top{}_wf_2012_2026", "repair",
     "Compares relative strength to the eligible universe and uses a 150-day moving-average exit."),
    ("Nested equity + gold", "canonical_g16_champion_nested_parallel_top{}_wf_2012_2026", "allocation",
     "The separate G16 study chose equity parameters and gold weights together. It selected zero gold in 14 of 15 folds."),
    ("Multi-timeframe strength", "canonical_g15_clean_multi_timeframe_rs_swing_top{}_wf_2012_2026", "diagnostic",
     "Noncausal diagnostic. Static sector labels outside the historical coverage introduce hindsight."),
]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate(directory):
    manifest = json.loads((directory / "artifact_manifest.json").read_text())
    require(manifest["artifact_contract_version"] == 2, "Expected v2 artifact")
    indexed = {row["path"]: row for row in manifest["artifacts"]}
    for file in ("summary.json", "equity_curve.csv"):
        digest = hashlib.sha256((directory / file).read_bytes()).hexdigest()
        require(indexed[file]["sha256"] == digest, f"Checksum mismatch for {directory.name}/{file}")
    summary = json.loads((directory / "summary.json").read_text())
    expected = {
        "data_generation_id": GENERATION, "data_manifest_sha256": CONTRACT,
        "start": "2012-01-02", "end": "2026-07-24", "cost_model": "groww",
        "slippage_bps": 5, "n_folds": 15, "oos_execution": "continuous-live",
    }
    for key, value in expected.items():
        require(summary[key] == value, f"Unexpected {key} for {directory.name}")
    return summary


def check_metrics(dates, values, summary):
    years = (date.fromisoformat(dates[-1])-date.fromisoformat(dates[0])).days/365.25
    rets = [b/a-1 for a, b in zip(values, values[1:])]
    high, worst = 0, 0
    for value in values:
        high = max(high, value)
        worst = min(worst, value/high-1)
    calculated = {
        "cagr_pct": 100*((values[-1]/values[0])**(1/years)-1),
        "sharpe": statistics.mean(rets)/statistics.stdev(rets)*math.sqrt(252),
        "max_drawdown_pct": 100*worst,
    }
    for field, actual in calculated.items():
        require(abs(actual-summary[field]) < 0.000051, f"Reported and computed {field} differ")


def extract():
    dates, runs = [], []
    for title, pattern, kind, description in FAMILIES:
        for size in ([500] if kind == "allocation" else [500, 750, 1000]):
            directory = OUT / pattern.format(size)
            report = validate(directory)
            require(report["universe_name"] == f"top{size}", "Universe mismatch")
            expected = "noncausal-research" if kind == "diagnostic" else "canonical"
            require(report["data_posture"] == expected, "Evidence classification changed")
            with (directory / "equity_curve.csv").open(newline="") as file:
                rows = list(csv.DictReader(file))
            sessions = [row["date"] for row in rows]
            nav = [round(float(row["nav"]), 10) for row in rows]
            if not dates:
                dates = sessions
                require(dates == sorted(set(dates)), "Session dates must increase")
                require(dates[0] == report["start"] and dates[-1] == report["end"], "Wrong endpoints")
            require(sessions == dates, "Calendars differ")
            require(all(math.isfinite(v) and v > 0 for v in nav), "Invalid NAV")
            check_metrics(dates, nav, report)
            runs.append(dict(name=title, size=size, kind=kind, description=description,
                             directory=directory.name, nav=nav))
    return {"dates": dates, "runs": runs}


def script():
    payload = json.dumps(extract(), separators=(",", ":"), allow_nan=False)
    return f"const HISTORY = {payload};\n"


if __name__ == "__main__":
    target = HERE / "site" / "history.js"
    target.write_text(script(), encoding="utf-8")
    print(f"Wrote {target} ({target.stat().st_size:,} bytes)")
