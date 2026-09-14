#!/usr/bin/env python3
"""Diff every completed rerun against its original and write results/record/RERUN_DELTAS.md.

    python3 backtest/rerun/report_deltas.py

Reads each manifest job's original run dir and its ``_rerun3`` twin, pulls
CAGR / Sharpe / MaxDD out of both ``summary.json`` files, and tables the
differences sorted by |delta CAGR|.

This writes ONE file, ``results/record/RERUN_DELTAS.md``. It never touches
MASTER_TABLE_ALL_STRATEGIES.md or WALKFORWARD_LEADERBOARD.md -- deciding whether
a delta is large enough to restate the canon is a human call.

Summary schemas in outputs/ are not uniform. Five shapes are handled explicitly
and anything unrecognised is listed in an "unreadable" section rather than
silently dropped.
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
MANIFEST_JSON = HERE / "manifest.json"
OUT_MD = REPO_ROOT / "results" / "record" / "RERUN_DELTAS.md"

# The bar, quoted once in MASTER_TABLE_ALL_STRATEGIES.md §1. There is no run dir
# for the index, so this is the one set of numbers read from prose, not artefact.
NIFTY500_CAGR, NIFTY500_SHARPE = 13.21, 0.858

# Canon claims under test, with where each is asserted.
CANON_BEST_EQUITY = "wf_mom_lowvol"
CANON_ROTATION = "wf_rotate3"
CANON_ROTATION_GOLD = "wf_gold_overlay"
CANON_CHAMPION_BLEND = "blend_momlowvol_gold40"
# Blends/overlays are not equity books; excluded from the "best equity row" pool.
NON_EQUITY_FAMILIES = {"combine"}


class Metrics:
    __slots__ = ("cagr", "sharpe", "maxdd", "source", "label")

    def __init__(self, cagr: float, sharpe: float, maxdd: float | None,
                 source: str, label: str | None = None):
        self.cagr, self.sharpe, self.maxdd = cagr, sharpe, maxdd
        self.source, self.label = source, label


def _num(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None


def _from_block(block: dict, source: str, label: str | None = None) -> Metrics | None:
    if not isinstance(block, dict):
        return None
    cagr, sharpe = _num(block.get("cagr_pct")), _num(block.get("sharpe"))
    if cagr is None or sharpe is None:
        return None
    return Metrics(cagr, sharpe, _num(block.get("max_drawdown_pct")), source, label)


def read_metrics(path: Path, prefer_label: str | None = None) -> Metrics | None:
    """Pull headline CAGR/Sharpe/MaxDD out of a summary.json of any known shape.

    ``prefer_label`` lets the rerun be read at the same row/variant the original
    was read at, so a diagnostic table is never compared row-to-different-row.
    """
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None

    # 1. The common shape: metrics at the top level.
    hit = _from_block(data, "top-level")
    if hit:
        return hit

    # 2. wf_cpd_throttle: the overlay's own curve is the headline; the
    #    unthrottled book sits alongside it as a control.
    hit = _from_block(data.get("throttled", {}), "throttled")
    if hit:
        return hit

    # 3. wf_champ_*_fixed: a diagnostic table of rows, no single headline.
    #    Pick the best row by Sharpe, then pin that label for the twin.
    rows = data.get("rows")
    if isinstance(rows, list) and rows:
        keyed = {}
        for row in rows:
            if isinstance(row, dict):
                name = row.get("rule") or row.get("blend")
                if name is not None and _num(row.get("sharpe")) is not None:
                    keyed[str(name)] = row
        if keyed:
            if prefer_label and prefer_label in keyed:
                chosen = prefer_label
            else:
                chosen = max(keyed, key=lambda k: _num(keyed[k]["sharpe"]))
            return _from_block(keyed[chosen], f"rows[{chosen}]", chosen)

    # 4. leap_voltarget: a dict of variants, each with a "blind" sub-block.
    #    baseline_L1 is the unlevered reference every variant is measured against.
    for key in ("baseline_L1", "wf_futures_monthly"):
        hit = _from_block((data.get(key) or {}).get("blind", {}), f"{key}.blind", key)
        if hit:
            return hit

    # 5. Report-style dirs carry a `strategies` list and no single headline curve.
    return None


def pct(new: float | None, old: float | None) -> str:
    if new is None or old is None:
        return "—"
    delta = new - old
    return f"{delta:+.2f}"


def build_rows(jobs: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """Return (compared, pending, unreadable)."""
    compared, pending, unreadable = [], [], []
    for job in jobs:
        old_path = REPO_ROOT / job["orig_dir"] / "summary.json"
        new_path = REPO_ROOT / job["rerun_dir"] / "summary.json"
        if not new_path.is_file():
            pending.append(job)
            continue
        old = read_metrics(old_path)
        new = read_metrics(new_path, prefer_label=old.label if old else None)
        if old is None or new is None:
            unreadable.append({
                "job": job,
                "why": ("original summary.json unreadable" if old is None
                        else "rerun summary.json unreadable"),
                "path": str(old_path if old is None else new_path),
            })
            continue
        compared.append({"job": job, "old": old, "new": new})
    return compared, pending, unreadable


def rank_by_sharpe(entries: list[dict], which: str) -> dict[str, int]:
    ordered = sorted(entries, key=lambda e: -e[which].sharpe)
    return {e["job"]["name"]: i + 1 for i, e in enumerate(ordered)}


def delta_table(compared: list[dict]) -> str:
    old_rank = rank_by_sharpe(compared, "old")
    new_rank = rank_by_sharpe(compared, "new")

    rows = sorted(compared, key=lambda e: -abs(e["new"].cagr - e["old"].cagr))
    lines = [
        "| Job | CAGR old→new | ΔCAGR | Sharpe old→new | ΔSharpe | MaxDD old→new | ΔMaxDD | Sharpe rank | Flag |",
        "|---|---|---:|---|---:|---|---:|---|---|",
    ]
    for entry in rows:
        job, old, new = entry["job"], entry["old"], entry["new"]
        name = job["name"]
        moved = new_rank[name] - old_rank[name]
        rank_cell = f"{old_rank[name]}→{new_rank[name]}"
        flags = []
        if moved != 0:
            flags.append(f"**rank {moved:+d}**")
        if abs(new.cagr - old.cagr) >= 1.0:
            flags.append("ΔCAGR≥1pp")
        if old.source != "top-level":
            flags.append(f"read from `{old.source}`")
        dd_old = f"{old.maxdd:.2f}" if old.maxdd is not None else "—"
        dd_new = f"{new.maxdd:.2f}" if new.maxdd is not None else "—"
        lines.append(
            f"| `{name}` | {old.cagr:.2f} → {new.cagr:.2f} | {pct(new.cagr, old.cagr)} "
            f"| {old.sharpe:.3f} → {new.sharpe:.3f} | {pct(new.sharpe, old.sharpe)} "
            f"| {dd_old} → {dd_new} | {pct(new.maxdd, old.maxdd)} "
            f"| {rank_cell} | {' '.join(flags) if flags else '—'} |"
        )
    return "\n".join(lines)


def canon_check(compared: list[dict]) -> str:
    by_name = {e["job"]["name"]: e for e in compared}
    out: list[str] = []

    def line(ok: bool | None, text: str) -> str:
        mark = "HOLDS" if ok else ("BROKEN" if ok is False else "NOT YET TESTABLE")
        return f"- **{mark}** — {text}"

    # --- Canon 1: mom_lowvol is the best single-decade equity row.
    out.append("### Canon 1 — `mom_lowvol` is the best honest equity row\n")
    out.append("> *\"The best honest equity row in the repo. 12-1 momentum inside the "
               "low-volatility half, top 8. Nothing beats it blind on a Sharpe-and-"
               "drawdown basis.\"* — MASTER_TABLE §1 row 2 (28.89% / 1.44 / −35.6%)\n")
    equity = [e for e in compared if e["job"]["family"] not in NON_EQUITY_FAMILIES]
    if CANON_BEST_EQUITY not in by_name:
        out.append(line(None, f"`{CANON_BEST_EQUITY}` has not been rerun yet."))
    elif not equity:
        out.append(line(None, "no equity rows rerun yet."))
    else:
        target = by_name[CANON_BEST_EQUITY]
        beats_sharpe = [e for e in equity
                        if e["new"].sharpe > target["new"].sharpe
                        and e["job"]["name"] != CANON_BEST_EQUITY]
        out.append(line(
            not beats_sharpe,
            f"`{CANON_BEST_EQUITY}` on the new panel is "
            f"**{target['new'].cagr:.2f}% / {target['new'].sharpe:.3f}** "
            f"(was {target['old'].cagr:.2f}% / {target['old'].sharpe:.3f}). "
            + (f"Now beaten on Sharpe by {len(beats_sharpe)} equity row(s): "
               + ", ".join(f"`{e['job']['name']}` ({e['new'].sharpe:.3f})"
                           for e in sorted(beats_sharpe,
                                           key=lambda e: -e["new"].sharpe)[:5])
               if beats_sharpe else
               f"Still the top Sharpe of {len(equity)} rerun equity rows.")))
        top = sorted(equity, key=lambda e: -e["new"].sharpe)[:5]
        out.append("\n  Top 5 rerun equity rows by new Sharpe:\n")
        for i, e in enumerate(top, 1):
            out.append(f"  {i}. `{e['job']['name']}` — {e['new'].cagr:.2f}% / "
                       f"{e['new'].sharpe:.3f} (was {e['old'].cagr:.2f}% / "
                       f"{e['old'].sharpe:.3f})")

    # --- Canon 2: rotation+gold is the two-decade champion's modern leg.
    out.append("\n### Canon 2 — rotation + gold is the two-decade champion's modern leg\n")
    out.append("> *\"Keep-Winners Rotation is the only rule that wins in BOTH decades "
               "(22.5% then, 18.5% now — it earned MORE on unseen history).\"* — "
               "MASTER_TABLE two-decade caveat. Its modern leg is `wf_rotate3`; "
               "`wf_gold_overlay` is that book with the blind-selected 40% gold weight "
               "(equity sleeve frozen at wf_rotate3's walk-forward winner).\n")
    rot = by_name.get(CANON_ROTATION)
    gold = by_name.get(CANON_ROTATION_GOLD)
    if rot is None:
        out.append(line(None, f"`{CANON_ROTATION}` has not been rerun yet."))
    else:
        clears = rot["new"].cagr > NIFTY500_CAGR and rot["new"].sharpe > NIFTY500_SHARPE
        out.append(line(
            clears,
            f"`{CANON_ROTATION}` new: **{rot['new'].cagr:.2f}% / "
            f"{rot['new'].sharpe:.3f}** (was {rot['old'].cagr:.2f}% / "
            f"{rot['old'].sharpe:.3f}) against the NIFTY500 bar "
            f"{NIFTY500_CAGR}% / {NIFTY500_SHARPE}. "
            + ("Still clears the index on both." if clears
               else "**No longer clears the index on both measures** — the "
                    "two-decade claim rests on this leg.")))
    if gold is None:
        out.append(line(None, f"`{CANON_ROTATION_GOLD}` has not been rerun yet."))
    elif rot is not None:
        helps = gold["new"].sharpe > rot["new"].sharpe
        helped_before = gold["old"].sharpe > rot["old"].sharpe
        out.append(line(
            helps if helped_before else None,
            f"`{CANON_ROTATION_GOLD}` new: **{gold['new'].cagr:.2f}% / "
            f"{gold['new'].sharpe:.3f} / {gold['new'].maxdd:.2f}%** "
            f"(was {gold['old'].cagr:.2f}% / {gold['old'].sharpe:.3f}). "
            f"Gold leg {'still ' if helps else 'no longer '}lifts rotation's Sharpe "
            f"({gold['new'].sharpe:.3f} vs {rot['new'].sharpe:.3f}); "
            f"it {'did' if helped_before else 'did not'} before."))
    champ = by_name.get(CANON_CHAMPION_BLEND)
    if champ is not None:
        out.append(line(
            None,
            f"Context — `{CANON_CHAMPION_BLEND}` (the highest-Sharpe row in the old "
            f"table) new: **{champ['new'].cagr:.2f}% / {champ['new'].sharpe:.3f} / "
            f"{champ['new'].maxdd:.2f}%** (was {champ['old'].cagr:.2f}% / "
            f"{champ['old'].sharpe:.3f} / {champ['old'].maxdd:.2f}%)."))
    return "\n".join(out)


def main() -> int:
    manifest = json.loads(MANIFEST_JSON.read_text())
    jobs = manifest["jobs"]
    compared, pending, unreadable = build_rows(jobs)

    parts = [
        "# RERUN DELTAS — catalog reruns vs their originals",
        "",
        f"_Machine-generated by [`backtest/rerun/report_deltas.py`]"
        f"(../backtest/rerun/report_deltas.py) from {len(jobs)} manifest jobs._",
        "",
        f"**{len(compared)} compared · {len(pending)} not yet rerun · "
        f"{len(unreadable)} unreadable.**",
        "",
        "Every number is read from a `summary.json` on disk — the original run dir "
        "and its `_rerun3` twin. Nothing here is transcribed from a report. This "
        "file does **not** amend `MASTER_TABLE_ALL_STRATEGIES.md` or "
        "`WALKFORWARD_LEADERBOARD.md`; whether a delta is big enough to restate the "
        "canon is a human call.",
        "",
        "**Sharpe rank** is the row's position among the compared rows here, before "
        "and after. It is a rank within this file, not within the master table — a "
        "move means the reruns reordered relative to each other.",
        "",
        "---",
        "",
        "## Deltas, sorted by |ΔCAGR|",
        "",
    ]
    parts.append(delta_table(compared) if compared
                 else "_No pairs to compare yet — run `run_batch.py` first._")
    parts += ["", "---", "", "## Canon check", ""]
    parts.append(canon_check(compared) if compared
                 else "_Nothing rerun yet._")

    if unreadable:
        parts += ["", "---", "", "## Unreadable summaries", "",
                  "These pairs exist but no headline CAGR/Sharpe could be read from "
                  "one side. Listed rather than dropped so the count reconciles.", ""]
        for item in unreadable:
            parts.append(f"- `{item['job']['name']}` — {item['why']} (`{item['path']}`)")

    if pending:
        parts += ["", "---", "", f"## Not yet rerun ({len(pending)})", ""]
        preview = ", ".join(f"`{j['name']}`" for j in pending[:40])
        parts.append(preview + (f" … and {len(pending) - 40} more." if len(pending) > 40 else ""))

    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text("\n".join(parts) + "\n")
    print(f"wrote {OUT_MD}")
    print(f"  {len(compared)} compared, {len(pending)} pending, "
          f"{len(unreadable)} unreadable")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
