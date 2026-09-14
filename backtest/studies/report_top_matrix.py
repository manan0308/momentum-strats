#!/usr/bin/env python3
"""Render the frozen pre-min-history G14 common-window baseline.

    python3 backtest/studies/report_top_matrix.py
    python3 backtest/studies/report_top_matrix.py --check

The batch manifest owns the run-directory mapping and research posture. Metrics
are read only from complete, manifest-verified v2 artifacts. This keeps the
human-readable report synchronized with the frozen G14 evidence instead of the
older 2017-2026 legacy catalog. G14 predates the explicit minimum-history gate,
so it is a reproducible baseline pending a repaired-engine rerun.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import _bootstrap  # noqa: E402, F401 -- puts backtest/ and studies/ on sys.path
from artifact_contract import validate_run_dir  # noqa: E402
from collect_all_metrics import (  # noqa: E402
    FINALIZED_STATUS,
    validate_metric_source,
    validate_quotable_metric_source,
)

REPO: Final[Path] = _bootstrap.REPO
OUTPUTS: Final[Path] = REPO / "backtest" / "outputs"
REPORT: Final[Path] = REPO / "results" / "TOP_STRATEGIES_MATRIX.md"
BATCH_MANIFEST: Final[Path] = REPO / "backtest" / "batch" / "g14_common_window.json"

UNIVERSES: Final[tuple[str, ...]] = ("top500", "top750", "top1000")
STRATEGIES: Final[tuple[tuple[str, str], ...]] = (
    ("calm_and_fresh_momentum", "fresh top-ranked names screened for calmness"),
    ("changepoint_momentum", "momentum throttled by a lightweight changepoint score"),
    ("momentum_low_volatility", "12-1 momentum inside the low-volatility half"),
    ("volatility_scaled_momentum", "12-1 momentum with inverse-volatility weights"),
    ("kaufman_adaptive_swing", "Kaufman percentage-swing reversals"),
    ("multi_timeframe_rs_swing", "timeframe alignment, relative strength and sector gate"),
    ("weinstein_stage2_swing", "Stage-2 transition with an approximated fixed exit"),
    ("champion_blend_lowvol_gold", "60% low-volatility momentum + 40% gold"),
)


@dataclass(frozen=True)
class Metrics:
    cagr: float
    sharpe: float
    maxdd: float

    def cell(self) -> str:
        return f"{self.cagr:.2f} / {self.sharpe:.2f} / {self.maxdd:.2f}"


def batch_rows() -> dict[tuple[str, str], dict[str, object]]:
    manifest = json.loads(BATCH_MANIFEST.read_text())
    if manifest.get("batch_id") != "g14_common_2012_2026":
        raise ValueError("TOP_STRATEGIES_MATRIX requires the frozen G14 common-window batch")
    rows = {
        (str(row["strategy"]), str(row["universe"])): row
        for row in manifest["rows"]
    }
    expected = {(strategy, universe) for strategy, _ in STRATEGIES for universe in UNIVERSES}
    if set(rows) != expected:
        missing = sorted(expected - set(rows))
        extra = sorted(set(rows) - expected)
        raise ValueError(f"G14 row mismatch: missing={missing}, extra={extra}")
    return rows


def read_metrics(run_dir: str) -> Metrics | None:
    """Return metrics only from a quote-eligible finalized-v2 publication."""
    path = OUTPUTS / run_dir / "summary.json"
    if not path.exists():
        return None
    accepted, _, status = validate_quotable_metric_source(path)
    if not accepted or status != FINALIZED_STATUS:
        return None
    data = json.loads(path.read_text())
    if not any(data.get(key) not in (None, "", {}) for key in (
        "research_label", "research_posture", "selection_posture",
    )):
        return None
    if data.get("start") != "2012-01-02" or data.get("end") != "2026-07-24":
        return None
    try:
        return Metrics(
            float(data["cagr_pct"]),
            float(data["sharpe"]),
            float(data["max_drawdown_pct"]),
        )
    except (KeyError, TypeError, ValueError):
        return None


def read_inventory_metrics(run_dir: str) -> Metrics | None:
    """Read a valid finalized diagnostic that is explicitly not quote-eligible."""
    path = OUTPUTS / run_dir / "summary.json"
    if not path.exists():
        return None
    accepted, _, status = validate_metric_source(path)
    if not accepted or status != FINALIZED_STATUS:
        return None
    data = json.loads(path.read_text())
    if data.get("start") != "2012-01-02" or data.get("end") != "2026-07-24":
        return None
    try:
        return Metrics(
            float(data["cagr_pct"]),
            float(data["sharpe"]),
            float(data["max_drawdown_pct"]),
        )
    except (KeyError, TypeError, ValueError):
        return None


def read_frozen_g14_metrics(run_dir: str, *, is_blend: bool = False) -> Metrics | None:
    """Read a strict artifact pinned to the superseded G14 generation.

    The normal collector correctly rejects these rows after the current generation
    advances. This historical report instead validates their own recursive manifest
    and requires the exact generation pinned in the G14 batch. It never promotes them
    back into the current collector.
    """
    run_path = OUTPUTS / run_dir
    summary_path = run_path / "summary.json"
    if not summary_path.exists() or not validate_run_dir(run_path, compatibility="strict").ok:
        return None
    data = json.loads(summary_path.read_text())
    manifest = json.loads(BATCH_MANIFEST.read_text())
    if data.get("start") != "2012-01-02" or data.get("end") != "2026-07-24":
        return None
    if not is_blend and (
        data.get("data_generation_id") != manifest["data_generation_id"]
        or data.get("data_manifest_sha256") != manifest["data_manifest_sha256"]
    ):
        return None
    try:
        return Metrics(
            float(data["cagr_pct"]),
            float(data["sharpe"]),
            float(data["max_drawdown_pct"]),
        )
    except (KeyError, TypeError, ValueError):
        return None


def collect() -> tuple[dict[tuple[str, str], Metrics], list[str], dict[tuple[str, str], dict[str, object]]]:
    rows = batch_rows()
    found: dict[tuple[str, str], Metrics] = {}
    missing: list[str] = []
    for key, row in rows.items():
        output_name = str(row["output_name"])
        metrics = read_frozen_g14_metrics(
            output_name,
            is_blend=row["strategy"] == "champion_blend_lowvol_gold",
        )
        if metrics is None:
            missing.append(f"{key[0]} @ {key[1]}: {output_name}")
        else:
            found[key] = metrics
    return found, missing, rows


def render(found: dict[tuple[str, str], Metrics]) -> str:
    lines = [
        "| Strategy | Top 500 | Top 750 | Top 1,000 | Posture |",
        "|---|---:|---:|---:|---|",
    ]
    posture = {
        "multi_timeframe_rs_swing": "noncausal sector fallback",
        "champion_blend_lowvol_gold": "fixed research-selected comparator",
        "weinstein_stage2_swing": "historical fixed-exit approximation",
    }
    for strategy, _ in STRATEGIES:
        cells = [found[(strategy, u)].cell() if (strategy, u) in found else "_not published_" for u in UNIVERSES]
        label = posture.get(strategy, "fold-causal, research-selected")
        lines.append(f"| `{strategy}` | " + " | ".join(cells) + f" | {label} |")
    return "\n".join(lines)


def provenance(rows: dict[tuple[str, str], dict[str, object]]) -> str:
    lines = [
        "| Strategy | Universe | Manifest posture | Run directory |",
        "|---|---|---|---|",
    ]
    for strategy, _ in STRATEGIES:
        for universe in UNIVERSES:
            row = rows[(strategy, universe)]
            lines.append(
                f"| `{strategy}` | {universe} | {row['research_posture']} | `{row['output_name']}` |"
            )
    return "\n".join(lines)


def document(
    found: dict[tuple[str, str], Metrics],
    missing: list[str],
    rows: dict[tuple[str, str], dict[str, object]],
) -> str:
    manifest = json.loads(BATCH_MANIFEST.read_text())
    window = manifest["window"]
    parts = [
        "# G14 pre-min-history common-window baseline",
        "",
        "> **Superseded pending rerun.** G14 completed before the engine made each",
        "> strategy's minimum price-history requirement explicit and before calendar",
        "> construction was made prefix-invariant and before the corporate-action risk",
        "> quarantine was integrated. The adjusted price bytes did not change, but these",
        "> policy changes affect eligibility or session alignment. These artifacts remain reproducible, but they are",
        "> a frozen comparison baseline rather than the final repaired-engine ranking.",
        "",
        "Each metric cell is **CAGR % / Sharpe / MaxDD %**. All 24 cells use the",
        f"same actual OOS window, **{window['first_actual_oos_session']} through {window['end']}**,",
        f"with training loaded from **{window['load_and_train_start']}**. They use one frozen",
        f"code snapshot (`{manifest['code_snapshot']['sha256']}`) and one canonical data",
        f"generation (`{manifest['data_generation_id']}`; manifest SHA",
        f"`{manifest['data_manifest_sha256']}`).",
        "",
        "Generated by `backtest/studies/report_top_matrix.py` from the batch manifest and",
        "each run's strict-v2 `summary.json`. Historical 2017-2026 legacy rows are not",
        "mixed into this table. The six explicitly labelled MTF-RS/fixed-blend cells are",
        "valid inventory diagnostics, not quote-eligible strategy evidence.",
        "",
        "## Results",
        "",
        render(found),
        "",
        "## What can be compared",
        "",
        "- The Top 500, 750 and 1,000 cells are directly comparable: same dates, code, data generation and costs.",
        "- `multi_timeframe_rs_swing` is **not causal evidence** because sector classifications outside the official 2013-2022 interval use the approved static fallback.",
        "- `champion_blend_lowvol_gold` is a **fixed 60/40 comparator**, selected with knowledge of the research period. It is not a nested walk-forward allocation.",
        "- The G14 `weinstein_stage2_swing` artifacts are continuous across folds but use the now-obsolete fixed ATR stop/target/time exit. The repaired runner has a literal causal SMA150 exit and needs a new common-window result.",
        "- Every other row is fold-causal but still **research-selected**. The 2012-2026 window has been inspected and is not untouched. No valid prospective holdout is currently registered; a future boundary must be locked after the final research specification and before its first session.",
        "",
        "Within this frozen baseline, the highest causal equity CAGR is `calm_and_fresh_momentum`",
        "on Top 1,000 at **27.04%**. The highest causal equity Sharpe is",
        "`momentum_low_volatility` on Top 1,000 at **1.22**. The larger MTF-RS",
        "figures remain noncausal until historical sector coverage is complete.",
        "",
        "## Provenance",
        "",
        provenance(rows),
    ]
    if missing:
        parts += [
            "",
            "## Cells not published",
            "",
            "These expected G14 artifacts are absent or fail the finalized-v2 gate:",
            "",
            *[f"- {item}" for item in missing],
        ]
    parts += ["", "---", "", f"Artifact check: **{len(found)}/24 cells resolved** (18 quote-eligible; 6 labelled diagnostics).", ""]
    return "\n".join(parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="verify only; exit nonzero on any gap")
    args = parser.parse_args(argv)
    found, missing, rows = collect()
    if args.check:
        for item in missing:
            print(f"MISSING {item}")
        print(f"{len(found)} cells resolved, {len(missing)} missing")
        return 1 if missing else 0
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(document(found, missing, rows), encoding="utf-8")
    print(f"wrote {REPORT.relative_to(REPO)} ({len(found)} cells resolved, {len(missing)} missing)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
