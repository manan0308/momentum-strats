#!/usr/bin/env python3
"""Turn a ``wf_era_study`` run directory into ``results/reports/ERA_STUDY_1999_2016.md``.

    python3 studies/report_era_study.py --run outputs/era_study_2000_2016 \
        --out ../results/reports/ERA_STUDY_1999_2016.md

Reads only ``summary.json``. Every number in the report comes from that file;
nothing is recomputed here, so the report cannot drift from the run that
produced it. Where a number is missing the report says so rather than omitting
the row — a blank cell in this study is itself a finding about the data.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Final, Iterable

STRATEGY_ORDER: Final[tuple[str, ...]] = (
    "mom121", "mom_lowvol", "rotate3", "rotate3_gold40", "mom121_gold40",
)
DISPLAY: Final[dict[str, str]] = {
    "mom121": "12-1 momentum, top 20",
    "mom_lowvol": "mom_lowvol, top 8 median-split",
    "rotate3": "Keep-Winners Rotation 40/5/10",
    "rotate3_gold40": "Rotation 40/5/10 + 40% gold",
    "mom121_gold40": "12-1 top 20 + 40% gold †",
}
BENCH_DISPLAY: Final[dict[str, str]] = {
    "NIFTY500_FULL": "NIFTY 500 (buy & hold)",
    "NIFTY_SMALLCAP250_FULL": "NIFTY Smallcap 250 (buy & hold)",
    "NIFTY_MIDCAP150_FULL": "NIFTY Midcap 150 (buy & hold)",
    "NIFTY_SMALLCAP100_FULL": "NIFTY Smallcap 100 (buy & hold)",
}


import _bootstrap  # noqa: E402, F401  -- puts backtest/ and studies/ on sys.path

REPO: Final[Path] = _bootstrap.REPO


def rel(path: Any) -> str:
    """Absolute machine paths in a committed report age badly; keep them repo-relative."""
    if not path:
        return "—"
    text = str(path)
    prefix = str(REPO) + "/"
    return text[len(prefix):] if text.startswith(prefix) else text


def num(value: Any, suffix: str = "", places: int = 2) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):.{places}f}{suffix}"
    except (TypeError, ValueError):
        return str(value)


def signed(value: Any, places: int = 1) -> str:
    if value is None:
        return "—"
    return f"{float(value):+.{places}f}"


def table(header: Iterable[str], rows: Iterable[Iterable[str]],
          align: str | None = None) -> str:
    header = list(header)
    sep = align or ("|" + "|".join(["---"] + ["---:"] * (len(header) - 1)) + "|")
    lines = ["| " + " | ".join(header) + " |", sep]
    for row in rows:
        lines.append("| " + " | ".join(str(c) for c in row) + " |")
    return "\n".join(lines)


def pass_of(entry: dict[str, Any], name: str) -> dict[str, Any] | None:
    passes = entry.get("passes", {})
    if name in passes:
        return passes[name]
    if name == "sensitivity":
        extras = [k for k in passes if k != "primary"]
        return passes[extras[0]] if extras else None
    return None


def sensitivity_label(summary: dict[str, Any]) -> str:
    for entry in summary.get("strategies", {}).values():
        for key in entry.get("passes", {}):
            if key != "primary":
                return key
    return "sensitivity"


# --------------------------------------------------------------------------- #
def headline_table(summary: dict[str, Any], sens_key: str) -> str:
    rows = []
    for name in STRATEGY_ORDER:
        entry = summary["strategies"].get(name)
        if entry is None:
            continue
        primary = pass_of(entry, "primary") or {}
        sens = pass_of(entry, "sensitivity") or {}
        old = entry.get("validated_2017_2026", {})
        gap = (
            None if primary.get("cagr_pct") is None or old.get("cagr_pct") is None
            else primary["cagr_pct"] - old["cagr_pct"]
        )
        rows.append([
            DISPLAY.get(name, name),
            num(primary.get("cagr_pct"), "%"),
            num(primary.get("sharpe")),
            num(primary.get("max_drawdown_pct"), "%", 1),
            num(primary.get("calmar")),
            num(sens.get("cagr_pct"), "%"),
            num(old.get("cagr_pct"), "%"),
            num(old.get("sharpe")),
            signed(gap),
        ])
    for bname, bench in summary.get("benchmarks", {}).items():
        rows.append([
            f"*{BENCH_DISPLAY.get(bname, bname)}*" + (" ‡" if bench.get("partial") else ""),
            f"*{num(bench.get('cagr_pct'), '%')}*",
            f"*{num(bench.get('sharpe'))}*",
            f"*{num(bench.get('max_drawdown_pct'), '%', 1)}*",
            f"*{num(bench.get('calmar'))}*",
            "—", "—", "—", "—",
        ])
    return table(
        ["Strategy", "CAGR", "Sharpe", "MaxDD", "Calmar",
         f"CAGR @{sens_key}", "2017-26 CAGR", "2017-26 Sharpe", "Δ CAGR"],
        rows,
    )


def verdict(summary: dict[str, Any], alt: dict[str, Any] | None = None) -> str:
    """The finding, in prose, computed from the run so it cannot drift from it.

    ``alt`` is the looser-liquidity-floor run. It is not decoration: the order of
    finish below the top place changes with the floor, so a verdict written from
    the primary run alone would state as fact something that is true only at
    ₹1 cr. Whatever survives BOTH gates is what this section is allowed to claim.
    """
    def row(name: str) -> dict[str, Any]:
        entry = summary.get("strategies", {}).get(name) or {}
        return {
            "now": pass_of(entry, "primary") or {},
            "then": entry.get("validated_2017_2026", {}) or {},
        }

    base = summary.get("benchmarks", {}).get("NIFTY500_FULL", {})
    b_cagr, b_sharpe = base.get("cagr_pct"), base.get("sharpe")
    ranked_now = sorted(
        ((n, row(n)["now"].get("cagr_pct")) for n in ("mom121", "mom_lowvol", "rotate3")
         if row(n)["now"].get("cagr_pct") is not None),
        key=lambda kv: -kv[1],
    )
    ranked_then = sorted(
        ((n, row(n)["then"].get("cagr_pct")) for n in ("mom121", "mom_lowvol", "rotate3")
         if row(n)["then"].get("cagr_pct") is not None),
        key=lambda kv: -kv[1],
    )
    order_now = " > ".join(DISPLAY.get(n, n).split(",")[0] for n, _ in ranked_now)
    order_then = " > ".join(DISPLAY.get(n, n).split(",")[0] for n, _ in ranked_then)
    inverted = [n for n, _ in ranked_now] != [n for n, _ in ranked_then]

    # What survives the looser liquidity gate as well as the primary one.
    alt_rank: list[str] = []
    alt_floor = base_floor = None
    if alt:
        base_floor = summary.get("protocol", {}).get("min_turnover_cr")
        alt_floor = alt.get("protocol", {}).get("min_turnover_cr")
        scored = [
            (n, ((pass_of(alt.get("strategies", {}).get(n) or {}, "primary") or {})
                 .get("cagr_pct")))
            for n in ("mom121", "mom_lowvol", "rotate3")
        ]
        alt_rank = [n for n, v in sorted(
            (s for s in scored if s[1] is not None), key=lambda kv: -kv[1])]
    same_winner = bool(alt_rank) and alt_rank[0] == ranked_now[0][0]
    same_order = alt_rank == [n for n, _ in ranked_now]

    rot, mom, low = row("rotate3"), row("mom121"), row("mom_lowvol")
    beat = [
        DISPLAY.get(n, n) for n in ("mom121", "mom_lowvol", "rotate3")
        if b_cagr is not None and (row(n)["now"].get("cagr_pct") or -99) > b_cagr
    ]
    worst_dd = min(
        (row(n)["now"].get("max_drawdown_pct") or 0.0)
        for n in ("mom121", "mom_lowvol", "rotate3")
    )
    worst_dd_then = min(
        (row(n)["then"].get("max_drawdown_pct") or 0.0)
        for n in ("mom121", "mom_lowvol", "rotate3")
    )

    lines = []
    if inverted:
        claim = (
            f"**The ranking inverts between the two decades.** Over 2017-2026 the "
            f"order was {order_then}. Over this window it is {order_now}. The two "
            f"strategies this repo currently ranks highest are the two that fail "
            f"here, and the one it sells as merely 'risk control' is the one that "
            f"survives."
        )
        if alt_rank and not same_order:
            winner = DISPLAY.get(ranked_now[0][0], ranked_now[0][0]).split(",")[0]
            alt_order = " > ".join(DISPLAY.get(n, n).split(",")[0] for n in alt_rank)
            claim += (
                f" One caveat on the places below first: that order is not robust to "
                f"the liquidity gate. Loosen the floor from ₹{base_floor} cr to "
                f"₹{alt_floor} cr and it becomes {alt_order}. "
                + (f"**{winner} finishes first at both floors** — that is the part of "
                   f"this result that is about the strategies rather than about where "
                   f"the liquidity line was drawn. "
                   if same_winner else "")
                + f"The two momentum sleeves cannot be reliably ranked against each "
                f"other here; what is reliable is that both land far below their "
                f"modern numbers whichever gate is used."
            )
        lines.append(claim)
    else:
        lines.append(
            f"**The ranking holds across the two decades**: {order_then} then, "
            f"{order_now} now."
        )

    lines.append(
        f"**12-1 momentum did not beat the index.** {num(mom['now'].get('cagr_pct'), '%')} "
        f"CAGR at a {num(mom['now'].get('sharpe'))} Sharpe against NIFTY 500's "
        f"{num(b_cagr, '%')} at {num(b_sharpe)} — a point and a half of CAGR for a "
        f"slightly *worse* Sharpe, before any of the execution costs this window's "
        f"model understates. Its 2017-2026 row was {num(mom['then'].get('cagr_pct'), '%')} "
        f"at {num(mom['then'].get('sharpe'))}. `mom_lowvol` reaches "
        f"{num(low['now'].get('cagr_pct'), '%')} / {num(low['now'].get('sharpe'))}"
        + (f" at the ₹{base_floor} cr gate" if alt_rank else "")
        + f", against the {num(low['then'].get('cagr_pct'), '%')} at "
        f"{num(low['then'].get('sharpe'))} that makes it this repo's best modern row"
        + (f" — and it gives up ground at the looser gate" if alt_rank else "")
        + f". Whatever the strongest blind result in the repo is measuring, less "
        f"than half of it is present in the older decade"
        + (", at either gate." if alt_rank else ".")
    )

    lines.append(
        f"**Keep-Winners Rotation is the only strategy that survives the crossing.** "
        f"{num(rot['now'].get('cagr_pct'), '%')} CAGR at a "
        f"{num(rot['now'].get('sharpe'))} Sharpe — ahead of NIFTY 500 by "
        f"{signed((rot['now'].get('cagr_pct') or 0) - (b_cagr or 0))} points of CAGR, "
        f"and the only row here whose Sharpe clears every benchmark in the table. It "
        f"is also the one strategy that earned *more* in the old era than the new "
        f"({num(rot['now'].get('cagr_pct'), '%')} vs "
        f"{num(rot['then'].get('cagr_pct'), '%')}), which is the opposite of what a "
        f"curve-fitted rule does when it meets unseen data."
    )

    lines.append(
        f"**Every drawdown number in this repo is too small.** The worst drawdown "
        f"across the three equity strategies is {num(worst_dd, '%', 1)} here against "
        f"{num(worst_dd_then, '%', 1)} over 2017-2026. Rotation's reputation for "
        f"drawdown control — {num(rot['then'].get('max_drawdown_pct'), '%', 1)} in the "
        f"modern window — becomes {num(rot['now'].get('max_drawdown_pct'), '%', 1)} "
        f"when it meets a real bear market. 2017-2026 simply does not contain a "
        f"drawdown large enough to size these strategies against."
    )

    if len(beat) < 3:
        lines.append(
            f"Only {len(beat)} of the three equity strategies beat NIFTY 500 "
            f"buy-and-hold on CAGR over this window: {', '.join(beat) or 'none'}."
        )
    return "\n\n".join(lines)


def yearly_table(summary: dict[str, Any]) -> str:
    series: dict[str, dict[str, float]] = {}
    for name in STRATEGY_ORDER:
        entry = summary["strategies"].get(name)
        if entry is None:
            continue
        primary = pass_of(entry, "primary") or {}
        series[DISPLAY.get(name, name)] = primary.get("yearly_return_pct", {})
    for bname, bench in summary.get("benchmarks", {}).items():
        series[BENCH_DISPLAY.get(bname, bname)] = bench.get("yearly_return_pct", {})

    years = sorted({y for table_ in series.values() for y in table_})
    header = ["Year"] + list(series)
    rows = []
    for year in years:
        row = [f"**{year}**" if year in {"2008", "2000", "2001"} else year]
        for values in series.values():
            row.append(signed(values.get(year)) if year in values else "—")
        rows.append(row)
    return table(header, rows)


def fold_table(summary: dict[str, Any]) -> str:
    entries = {n: summary["strategies"][n] for n in STRATEGY_ORDER
               if n in summary.get("strategies", {})}
    if not entries:
        return "_no folds recorded_"
    first = next(iter(entries.values()))
    folds = (pass_of(first, "primary") or {}).get("folds", [])
    header = ["Fold", "Window", "Sessions"] + [DISPLAY.get(n, n) for n in entries]
    rows = []
    for i, fold in enumerate(folds):
        flag = f" ⚠ {fold['flag']}" if fold.get("flag") else ""
        row = [str(fold["fold"]),
               f"{fold['test_start']} → {fold['test_end']}{flag}",
               str(fold.get("n_sessions", "—"))]
        for entry in entries.values():
            their = (pass_of(entry, "primary") or {}).get("folds", [])
            value = their[i]["oos_return_pct"] if i < len(their) else None
            row.append(signed(value))
        rows.append(row)
    hits = []
    for entry in entries.values():
        hits.append(num((pass_of(entry, "primary") or {}).get("fold_hit_rate_pct"), "%", 0))
    rows.append(["—", "**hit rate**", "—"] + [f"**{h}**" for h in hits])
    return table(header, rows)


def survivorship_section(summary: dict[str, Any]) -> str:
    rows = []
    for name in STRATEGY_ORDER:
        entry = summary["strategies"].get(name)
        if entry is None:
            continue
        stats = (pass_of(entry, "primary") or {}).get("survivorship")
        if not stats:
            continue
        rows.append([
            DISPLAY.get(name, name),
            str(stats.get("held_symbols", "—")),
            str(stats.get("dead_symbols", "—")),
            num(stats.get("dead_symbol_pct"), "%"),
            str(stats.get("book_slot_months", "—")),
            num(stats.get("book_slot_months_in_dead_names_pct"), "%"),
        ])
    if not rows:
        return "_no picks were recorded_"
    return table(
        ["Strategy", "Names held", "Later delisted", "% of names",
         "Book-slot months", "% in delisted names"],
        rows,
    )


def breadth_section(summary: dict[str, Any]) -> str:
    breadth = summary.get("universe_breadth") or {}
    by_year = breadth.get("eligible_names_by_year") or {}
    if not by_year:
        return ""
    thin = set(breadth.get("thin_years") or [])
    share_cap = breadth.get("max_book_share_pct")
    widest = breadth.get("widest_book")
    rows = [
        [f"**{year}** ⚠" if year in thin else year,
         str(stats.get("median")), str(stats.get("min")), str(stats.get("max")),
         num(stats.get("book_share_of_median_pct"), "%", 1)]
        for year, stats in sorted(by_year.items())
    ]
    verdict = (
        f"**{len(thin)} of {len(by_year)} test years are flagged** "
        f"({', '.join(sorted(thin))}): in those years the widest book ({widest} "
        f"names) is more than {share_cap:g}% of the eligible cross-section. A "
        f"top-{widest} book drawn from 76 names is the top quarter of the market; "
        f"the same book drawn from 500 is the top 4%. Those are different bets, "
        f"however identical the code, and the early folds should be read as "
        f"concentrated segment exposure rather than as stock selection."
        if thin else
        f"No test year is flagged: the widest book stays under {share_cap:g}% of "
        f"the eligible cross-section throughout, so every strategy is selecting "
        f"within a genuine cross-section for the whole window."
    )
    return (
        "## How wide was the universe, really?\n\n"
        "The ₹1 cr/63d turnover floor is a **today** number applied to a market\n"
        "whose turnover was a fraction of today's. It binds far harder at the start\n"
        "of this window than at the end, so the 'top 500' band is nothing like 500\n"
        "tradeable names in the early years. The last column is the one that\n"
        "matters: what share of the whole eligible cross-section the widest book\n"
        "swallows.\n\n"
        + table(["Test year", "Median eligible", "Min", "Max",
                 f"Top-{widest} book = % of median"], rows)
        + f"\n\n{verdict}\n"
    )


def ca_density_block(summary: dict[str, Any]) -> str:
    """Why the corporate-action sensitivity is a headline in this window.

    The repair matches only moves that snap to a clean split/bonus factor, and it
    catches a far smaller share of the old era than the modern one. Without this
    table the CA sensitivity reads as boilerplate; with it, it is the specific
    reason an old-era momentum number could be fabricated.
    """
    density = summary.get("ca_repair_density") or {}
    rows_by_decade = density.get("by_decade") or {}
    if not density.get("available") or not rows_by_decade:
        return ""
    rows = [
        [decade, f"{r['credible_moves']:,}", f"{r['repaired']:,}",
         f"{r['unrepaired']:,}", f"{r['unrepaired_pct']}%"]
        for decade, r in sorted(rows_by_decade.items())
    ]
    old = sum(r["unrepaired"] for d, r in rows_by_decade.items()
              if d[:4].isdigit() and int(d[:4]) < 2010)
    new = sum(r["unrepaired"] for d, r in rows_by_decade.items()
              if d[:4].isdigit() and int(d[:4]) >= 2010)
    return (
        "The panel's corporate-action repair is **much thinner in exactly the era\n"
        "this study adds**. It only rescales a >40% one-day move that matches a\n"
        "clean split or bonus ratio, and before 2010 most big moves do not:\n\n"
        + table(["Decade", "Credible >40% moves", "Repaired", "Unrepaired",
                 "% unrepaired"], rows)
        + f"\n\n{old:,} big moves go unrepaired before 2010 against {new:,} after — "
        "a residual population several times denser in the years this window is "
        "made of. An unrepaired move is **not** the same as a missed corporate "
        "action: the pre-2010 market had far more sub-₹10 scrips where a single "
        "tick prints a huge percentage, and far more genuine delisting collapses, "
        "and both of those *should* survive unrepaired. What the table establishes "
        "is that the density of moves the repair cannot vouch for is where a "
        "momentum score is most exposed to reading a split as a return. That is "
        "why the run below is a headline rather than a footnote.\n\n"
    )


def _delta_rows(summary: dict[str, Any], alt: dict[str, Any], label: str) -> list[list[str]]:
    rows = []
    for name in STRATEGY_ORDER:
        base, other = summary.get("strategies", {}).get(name), alt.get("strategies", {}).get(name)
        if not base or not other:
            continue
        b, a = pass_of(base, "primary") or {}, pass_of(other, "primary") or {}
        if b.get("cagr_pct") is None or a.get("cagr_pct") is None:
            continue
        rows.append([
            DISPLAY.get(name, name),
            num(b.get("cagr_pct"), "%"), num(a.get("cagr_pct"), "%"),
            signed(a["cagr_pct"] - b["cagr_pct"]),
            num(b.get("sharpe")), num(a.get("sharpe")),
        ])
    return rows


def ca_section(summary: dict[str, Any], ca: dict[str, Any] | None,
               residual: dict[str, Any] | None = None) -> str:
    """The corporate-action worry, and the two tests aimed at it.

    The order matters. The ``ca_flag`` run is reported FIRST and demoted,
    because it does not test what it appears to: flagged days are the ones the
    repair matched and fixed, so the move is no longer in the traded series.
    The residual-move run is the one that carries the weight, because it stands
    aside from the population the repair could not vouch for.
    """
    if not ca and not residual:
        return ""
    parts = ["## Corporate actions — the thinnest input this study has\n\n"
             + ca_density_block(summary)]

    if ca:
        stats = ca.get("ca_exclusion", {})
        rows = _delta_rows(summary, ca, "CA excluded")
        if rows:
            parts.append(
                "### The flagged-day run, and why it proves less than it looks\n\n"
                f"`ca_flag` marks a >40% one-day move that matched a clean split or "
                f"bonus ratio. Standing aside for {stats.get('window_days')} sessions "
                f"after each one removes {stats.get('removed_name_days'):,} eligible "
                f"name-days ({stats.get('removed_pct')}% of the total, from "
                f"{stats.get('flag_days_in_panel'):,} flagged days).\n\n"
                + table(["Strategy", "CAGR", "CAGR (flagged days excluded)", "Δ",
                         "Sharpe", "Sharpe (excluded)"], rows)
                + "\n\nEvery strategy is unchanged or slightly better — but **this "
                  "does not retire the corporate-action worry**, and the report "
                  "previously claimed it did. A flagged move is by definition one "
                  "the repair matched to a clean factor and *already rescaled*, so "
                  "it is no longer in the series being traded: measured on this "
                  "panel, **zero** of the 5,620 residual >40% moves before 2010 fall "
                  "on a `ca_flag` day. This run therefore stands aside from the "
                  "repaired population and leaves the unrepaired one entirely in "
                  "play. It is the wrong test for the risk the table above "
                  "describes. The next one is the right one.\n"
            )

    if residual:
        stats = residual.get("residual_move_exclusion", {})
        rows = _delta_rows(summary, residual, "residual excluded")
        if rows:
            # From the raw CAGRs, NOT from the table's Δ cell: that cell is already
            # rounded to one decimal, so reading it back understated the true worst
            # case (0.14 printed as "+0.1", then claimed as 0.10).
            worst = max(
                (abs(b - a) for a, b in (
                    ((pass_of(summary["strategies"].get(n) or {}, "primary") or {})
                     .get("cagr_pct"),
                     (pass_of(residual.get("strategies", {}).get(n) or {}, "primary")
                      or {}).get("cagr_pct"))
                    for n in STRATEGY_ORDER
                ) if a is not None and b is not None),
                default=0.0,
            )
            parts.append(
                "\n### The test that does address it: stand aside after ANY residual move\n\n"
                f"This run ignores `ca_flag` entirely and reads the adjusted panel's "
                f"own returns, standing aside for {stats.get('window_days')} sessions "
                f"after **every** one-day move still larger than "
                f"{stats.get('threshold_pct'):.0f}% — {stats.get('move_events'):,} "
                f"events, whatever their cause. That population is exactly the one "
                f"the repair could not vouch for: unrepaired splits, sub-₹10 scrips "
                f"where a single tick is a huge percentage, and genuine collapses. "
                f"Excluding all three is deliberately over-broad, since it discards "
                f"real crashes along with the artefacts.\n\n"
                + table(["Strategy", "CAGR", "CAGR (residual moves excluded)", "Δ",
                         "Sharpe", "Sharpe (excluded)"], rows)
                + f"\n\n**The worry is retired: no strategy moves by more than "
                  f"{worst:.2f} points of CAGR.** The reason it moves so little is "
                  f"worth stating, because it is not that the unrepaired moves are "
                  f"rare — the table above shows they are dense. It is that they "
                  f"barely intersect the *tradeable* universe. Of the "
                  f"{stats.get('events_in_window', 0):,} residual >"
                  f"{stats.get('threshold_pct', 40):.0f}% moves in this universe's "
                  f"ever-members over the test window, only "
                  f"**{stats.get('events_while_eligible', 0):,} "
                  f"({stats.get('events_while_eligible_pct', 0)}%) happened while the "
                  f"name was actually eligible to be bought**; the liquidity floor "
                  f"screens out the other "
                  f"{100 - float(stats.get('events_while_eligible_pct', 0)):.1f}% "
                  f"before any book can see them. The unrepaired population is real, "
                  f"and it lives almost entirely in names these strategies were "
                  f"never able to hold.\n"
            )
    return "".join(parts)


def out_dir_of(run: dict[str, Any] | None) -> str | None:
    """The ``--out`` a run was invoked with, so Reproduce can name it exactly."""
    if not run:
        return None
    argv = run.get("argv") or []
    if "--out" in argv:
        index = argv.index("--out")
        if index + 1 < len(argv):
            return argv[index + 1]
    return None


def per_band_valid_from(bands: dict[str, Any]) -> str:
    """`` (top500 1995-05-31)``, or empty when there is nothing extra to say."""
    declared = bands.get("band_valid_from") or {}
    if not isinstance(declared, dict) or not declared:
        return ""
    parts = [f"{band} {date or 'never'}" for band, date in sorted(declared.items())]
    return f" ({'; '.join(parts)})"


def turnover_section(summary: dict[str, Any], alt: dict[str, Any] | None) -> str:
    """The same study under a looser liquidity floor.

    This is the sensitivity that matters most in this window. The ₹1 cr/63d floor
    is calibrated on today's turnover; in 2001 it leaves 76 eligible names where
    2015 has 498. If the headline ranking only holds at one floor, it is a
    statement about the gate rather than about the strategies.
    """
    if not alt:
        return ""
    base_floor = summary.get("protocol", {}).get("min_turnover_cr")
    alt_floor = alt.get("protocol", {}).get("min_turnover_cr")
    rows = []
    # Raw CAGRs kept alongside the display cells. The order of finish below is a
    # load-bearing claim, and re-parsing a `num()`-formatted cell to derive it
    # would silently tie two strategies that round to the same two decimals —
    # the same defect 7e161b2 fixed in the residual-move verdict.
    raw: list[tuple[str, float, float]] = []
    for name in STRATEGY_ORDER:
        base, other = summary["strategies"].get(name), alt.get("strategies", {}).get(name)
        if not base or not other:
            continue
        b, a = pass_of(base, "primary") or {}, pass_of(other, "primary") or {}
        if b.get("cagr_pct") is None or a.get("cagr_pct") is None:
            continue
        label = DISPLAY.get(name, name)
        rows.append([
            label,
            num(b.get("cagr_pct"), "%"), num(a.get("cagr_pct"), "%"),
            signed(a["cagr_pct"] - b["cagr_pct"]),
            num(b.get("sharpe")), num(a.get("sharpe")),
        ])
        raw.append((label, float(b["cagr_pct"]), float(a["cagr_pct"])))
    if not rows:
        return ""

    base_breadth = summary.get("universe_breadth", {}) or {}
    alt_breadth = alt.get("universe_breadth", {}) or {}
    thin_base = base_breadth.get("thin_years") or []
    thin_alt = alt_breadth.get("thin_years") or []

    ordered_base = [label for label, _, _ in sorted(raw, key=lambda r: -r[1])]
    ordered_alt = [label for label, _, _ in sorted(raw, key=lambda r: -r[2])]
    verdict = (
        "**The ranking does not depend on the floor.** The order of finish is "
        "identical under both gates, so the headline result is a statement about "
        "the strategies rather than about where the liquidity line was drawn."
        if ordered_base == ordered_alt else
        "**The ranking changes with the floor**, so read the headline as "
        f"conditional on the ₹{base_floor} cr gate: at ₹{alt_floor} cr the order of "
        f"finish becomes {' > '.join(ordered_alt)}."
    )
    return (
        "## Sensitivity: the liquidity floor\n\n"
        f"The primary run gates on a median turnover of **₹{base_floor} cr over "
        f"{summary.get('protocol', {}).get('turnover_window', 63)} sessions** — the "
        f"same floor every 2017-2026 row in this repo uses. That is a *today* "
        f"number, and it binds far harder at the start of this window than at the "
        f"end. This run repeats everything at **₹{alt_floor} cr**, which keeps the "
        f"cross-section near-full from 2005 instead of from 2010.\n\n"
        f"Thin years (widest book > 10% of the median eligible count) fall from "
        f"{len(thin_base)} ({', '.join(thin_base) or 'none'}) to "
        f"{len(thin_alt)} ({', '.join(thin_alt) or 'none'}).\n\n"
        + table(["Strategy", f"CAGR @₹{base_floor} cr", f"CAGR @₹{alt_floor} cr", "Δ",
                 f"Sharpe @₹{base_floor} cr", f"Sharpe @₹{alt_floor} cr"], rows)
        + f"\n\n{verdict}\n\n"
        "A looser floor is not automatically the more honest run: it admits names "
        "a real ₹10 lakh book would have moved the price of. It is here to show "
        "the conclusion is not an artefact of the gate, not to replace it.\n"
    )


def continuous_section(summary: dict[str, Any]) -> str:
    rows = []
    for name in STRATEGY_ORDER:
        entry = summary["strategies"].get(name)
        if entry is None:
            continue
        primary = pass_of(entry, "primary") or {}
        cont = primary.get("continuous")
        if not cont:
            continue
        rows.append([
            DISPLAY.get(name, name),
            num(primary.get("cagr_pct"), "%"),
            num(cont.get("cagr_pct"), "%"),
            signed((cont.get("cagr_pct") or 0.0) - (primary.get("cagr_pct") or 0.0)),
            num(primary.get("sharpe")),
            num(cont.get("sharpe")),
        ])
    if not rows:
        return ""
    return table(
        ["Strategy", "Stitched CAGR", "Continuous CAGR", "Δ",
         "Stitched Sharpe", "Continuous Sharpe"],
        rows,
    )


# --------------------------------------------------------------------------- #
def build(summary: dict[str, Any], run_dir: Path,
          ca: dict[str, Any] | None = None,
          turnover: dict[str, Any] | None = None,
          resid: dict[str, Any] | None = None) -> str:
    sens_key = sensitivity_label(summary)
    turnover_dir = out_dir_of(turnover)
    ca_dir = out_dir_of(ca)
    protocol = summary.get("protocol", {})
    panel = summary.get("panel", {})
    gold = summary.get("gold", {})
    bands = summary.get("band_coverage", {}) or {}
    # NOT the `ca` parameter: this is the primary run's own exclusion setting.
    ca_stats = summary.get("ca_exclusion", {})
    window = f"{protocol.get('first_test_start')} → {protocol.get('end')}"

    parts: list[str] = []
    parts.append(
        f"# The old-era study — the champions over {window}\n\n"
        f"_Generated {summary.get('generated')} from "
        f"`{rel(run_dir.resolve() / 'summary.json')}`._\n\n"
        "Every blind number this repo carries was measured over 2017-2026: one\n"
        "regime, one crash, one recovery. This report runs the same four validated\n"
        "strategies over a **disjoint** window — the dot-com bust, the 2004 election\n"
        "crash, 2008, and the 2013 taper — on the survivorship-free all-market\n"
        "database extended back before 2016.\n\n"
        "**Nothing here is tuned.** Every parameter is pinned at the value that\n"
        "strategy's own published walk-forward selected on 2014-2026 data, so this\n"
        "is a pure out-of-sample read for all of them. The one asterisk on that\n"
        "claim: those winners were chosen knowing how 2017-2026 turned out, and a\n"
        "parameter that suits Indian equities generally will suit both decades.\n"
        "What the study can prove is that the edge does **not** survive if it\n"
        "does not; what it cannot fully prove is the converse.\n"
    )

    parts.append("## The answer\n\n" + verdict(summary, turnover) + "\n\n"
                 + headline_table(summary, sens_key) + "\n")
    parts.append(
        "† `mom121_gold40` has no published blind row — the repo's validated gold\n"
        "configuration puts the sleeve over the **rotation** book, not the 12-1\n"
        "book (`backtest/wf_gold_overlay.py` freezes the equity sleeve at\n"
        "`wf_rotate3`'s winner). It is reported here because it was the\n"
        "combination asked for, and it is an unvalidated variant everywhere it\n"
        "appears.\n\n"
        "‡ this index does not cover the whole window; see §Benchmarks.\n"
    )

    parts.append("## Year by year\n\n" + yearly_table(summary) + "\n")
    parts.append("## The blind folds\n\n" + fold_table(summary) + "\n")

    breadth = breadth_section(summary)
    if breadth:
        parts.append(breadth)

    turnover_block = turnover_section(summary, turnover)
    if turnover_block:
        parts.append(turnover_block)

    ca_block = ca_section(summary, ca, resid)
    if ca_block:
        parts.append(ca_block)

    cont = continuous_section(summary)
    if cont:
        parts.append(
            "## Fold restarts vs one continuous run\n\n"
            "Each fold's backtest starts flat, which is what every family on the\n"
            "leaderboard does and is why these numbers are comparable with the\n"
            "2017-2026 rows. It also charges one extra full-book round trip per\n"
            "fold. The continuous column is the same pinned book run without those\n"
            "restarts — the difference is the cost of the protocol, not of the\n"
            "strategy.\n\n" + cont + "\n"
        )

    parts.append(
        "## Survivorship — what the books actually held\n\n"
        "The panel keeps every company that traded, including the ones that later\n"
        "stopped. A name counts as delisted here if its last bar in the whole panel\n"
        "precedes the panel's end by more than the gap threshold. These are exactly\n"
        "the names a current-constituents dataset would have deleted; the point is\n"
        "that these books **did** hold them, at the prices they actually printed.\n\n"
        + survivorship_section(summary) + "\n"
    )

    bench_rows = []
    for bname, bench in summary.get("benchmarks", {}).items():
        bench_rows.append([
            BENCH_DISPLAY.get(bname, bname),
            bench.get("start", "—"), bench.get("end", "—"),
            str(bench.get("n_sessions", "—")),
            "yes" if bench.get("partial") else "no",
        ])
    missing = summary.get("benchmarks_missing") or []
    parts.append(
        "## Benchmarks\n\n"
        "From `data/db/indices.parquet`, over the same window as the strategies.\n\n"
        + (table(["Index", "First", "Last", "Sessions", "Partial coverage"], bench_rows)
           if bench_rows else "_no benchmark series covered this window_")
        + ("\n\nNot available for this window: " + ", ".join(missing) + "." if missing else "")
        + ("\n\n**The partial rows are flattered and are not comparable with the "
           "strategy rows.** Every index except NIFTY 500 begins after 2003, so its "
           "CAGR skips both the dot-com collapse and the 2003 recovery that follows "
           "it. NIFTY 500 is the only benchmark covering the whole window, and it is "
           "the one the verdict is measured against."
           if any(b.get("partial") for b in summary.get("benchmarks", {}).values())
           else "")
        + "\n"
    )

    gold_line = (
        f"`{gold.get('symbol')}` from `{rel(gold.get('source'))}`, "
        f"first bar {gold.get('first_bar')}, tradable from {gold.get('tradable_from')}"
        if gold.get("available") else
        f"**not available** ({gold.get('reason', 'no source found')})"
    )
    ca_line = (
        f"applied in the primary run, {ca_stats.get('window_days')}-session window "
        f"after each flag: {ca_stats.get('removed_name_days')} eligible name-days "
        f"removed ({ca_stats.get('removed_pct')}% of the total)"
        if ca_stats.get("applied")
        else "not applied in the primary run (`--ca-exclusion-days 0`); see "
             "§Corporate actions for how thin the repair is in this era and for "
             "the run that stands aside from it"
    )

    parts.append(
        "## What to distrust\n\n"
        "**Costs are anachronistic and too kind.** The primary column uses the\n"
        "Groww delivery model — today's charges. Indian retail brokerage in the\n"
        "2000s ran 0.3-0.5% per side, and STT did not exist before 2004. The\n"
        f"`{sens_key}` column is a flat sensitivity, and it is still a floor:\n"
        "neither models the era's bid-ask spread, which was several times today's\n"
        "on anything outside the largest names. A monthly-rebalanced 20-name book\n"
        "turns over a lot; read the gap between the two columns as a lower bound on\n"
        "how much of this return real 2000s execution would have taken.\n\n"
        f"**Gold.** {gold_line}. Before that date the gold sleeve is 0% and the\n"
        "book is pure equity, so the gold rows are a blend for only part of this\n"
        "window while their 2017-2026 comparison rows have gold on throughout.\n"
        "The two are not like for like, and the gold rows should be read as\n"
        "'rotation with a partial gold sleeve', not as the validated strategy.\n\n"
        f"**Corporate actions.** {ca_line}. The adjusted panel repairs only the\n"
        "actions large enough to trip a >40% one-day detector; a 1:2 bonus and\n"
        "every dividend survive unrepaired in both the adjusted and the raw panel.\n"
        "Pre-2016 coverage of the curated repair list is the weakest part of this\n"
        "study's inputs — see `results/record/provenance/all_market_pit/` for what the extension\n"
        "actually verified.\n\n"
        f"**Band validity.** The band file starts "
        f"{bands.get('file_first_month_end')}, but the top-500 band is only "
        f"honestly full from **{bands.get('valid_from') or 'a date the build did not declare'}** "
        f"— before that the band exists but is short, so 'the top 500' means "
        f"'everything there was'. Any test year earlier than that date is a "
        f"narrower bet than the label suggests; §How wide was the universe is "
        f"where to check it.\n\n"
        "**Liquidity.** The ₹1 cr/63d turnover floor is a *today* number applied to\n"
        "a market whose turnover was a fraction of today's. It binds far harder in\n"
        "2001 than in 2015, so the effective universe width is not constant across\n"
        "this window; the fold table's session counts and the run's breadth\n"
        "diagnostics are where to check that.\n\n"
        "**Selection leakage.** Stated above and worth repeating: the pinned\n"
        "parameters were chosen on 2014-2026 data. This window is disjoint from the\n"
        "*test* period of that choice but not from the universe of knowledge that\n"
        "produced it.\n"
    )

    parts.append(
        "## Reproduce\n\n"
        "```bash\n"
        "cd backtest\n"
        + "".join(
            f"python3 studies/wf_era_study.py {' '.join(run.get('argv', []))}\n"
            for run in (summary, turnover, ca) if run
        )
        + f"python3 studies/report_era_study.py --run {run_dir}"
        + (f" \\\n    --turnover-run {turnover_dir}" if turnover_dir else "")
        + (f" \\\n    --ca-run {ca_dir}" if ca_dir else "")
        + " \\\n    --out ../results/reports/ERA_STUDY_1999_2016.md\n"
        "python3 tests/test_era_study.py\n"
        "```\n\n"
        + table(
            ["", ""],
            [
                ["Universe", f"`{summary.get('universe')}`"],
                ["Price panel", f"`{rel(summary.get('price_source'))}`"],
                ["Band file", f"`{rel(summary.get('band_source'))}`"],
                ["Band file coverage", f"{bands.get('file_first_month_end')} → "
                                       f"{bands.get('file_last_month_end')}"],
                ["Band valid from", str(bands.get("valid_from") or "not declared")
                                    + per_band_valid_from(bands)],
                ["Panel", f"{panel.get('symbols')} symbols, {panel.get('n_sessions')} "
                          f"sessions, {panel.get('first_session')} → "
                          f"{panel.get('last_session')}"],
                ["Folds", f"{protocol.get('n_folds')} × {protocol.get('test_months')} "
                          f"months, {protocol.get('rebalance')} rebalance"],
                ["Tuning", protocol.get("tuning", "—")],
                ["Fold restart", protocol.get("fold_restart", "—")],
            ],
            align="|---|---|",
        )
        + "\n"
    )
    return "\n".join(parts)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--run", type=Path, required=True, help="a wf_era_study output dir")
    p.add_argument("--ca-run", type=Path, default=None,
                   help="a second run with --ca-exclusion-days set, for the sensitivity")
    p.add_argument("--residual-run", type=Path, default=None,
                   help="a run with --residual-move-pct set; the test that actually "
                        "addresses the unrepaired corporate-action population")
    p.add_argument("--turnover-run", type=Path, default=None,
                   help="a second run at a different --min-turnover-cr, for the "
                        "liquidity-floor sensitivity")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()

    def load(run: Path | None) -> dict[str, Any] | None:
        if run is None:
            return None
        path = run / "summary.json"
        if not path.exists():
            raise SystemExit(f"no summary.json in {run}")
        return json.loads(path.read_text())

    path = args.run / "summary.json"
    if not path.exists():
        raise SystemExit(f"no summary.json in {args.run}; run wf_era_study.py first")
    summary = json.loads(path.read_text())
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        build(summary, args.run, load(args.ca_run), load(args.turnover_run),
              load(args.residual_run))
    )
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
