# The seven podcast swing methods, walked forward

_Added 2026-07-31. Code: `backtest/wf_swing_methods.py`. Runs:
`backtest/outputs/wf_swingm_<method>_{leaderboard,native}/`._

`strategies/swing_methods/` replicated seven swing methods from a podcast
transcript and scored them full-period on several universes
(`strategies/swing_methods/out/REPORT.md`). Only method 6 was ever walked
forward, and then through a different driver (`wf_mtf_trend`, a monthly
portfolio book). The coverage ledger in
[`CLASSICAL_OVERLAYS_REPORT.md`](CLASSICAL_OVERLAYS_REPORT.md) therefore listed
methods **1-5 and 7** as six of the last seven genuinely open rows in the
strategy catalog, with the reason stated: they need an event-replay driver with
entry *and* exit signal panels, which is a different machine from the
monthly-rebalance portfolio driver every other row uses.

This report closes those six, and runs method 6 through the same new driver as a
cross-check so all seven sit in one table.

**Protocol, identical to every other family in
[`results/record/WALKFORWARD_LEADERBOARD.md`](../record/WALKFORWARD_LEADERBOARD.md):** PIT Nifty-500 price
panel with the delisted names kept, ≥ ₹1 cr / 63-day median turnover filter,
expanding train from 2014-01-01, ten 12-month blind folds 2017-01-02 →
2026-07-24, parameters locked by train Sharpe before each window opens, ₹10 lakh
capital. Execution is the original study's: signal at day-t close, fill at day-t+1
open, ten equal-weight 10% slots, candidates ranked by score, membership gating
new entries only.

---

## The headline table

Blind out-of-sample, 2017-01-02 → 2026-07-24, both cost conventions. Benchmarks
interleaved, because the benchmark is the bar.

| # | Method | **Blind CAGR** (Groww+5bps) | **Sharpe** | MaxDD | Blind CAGR (0.2%/side) | Hindsight best | Published full-period | Trades/yr |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| — | *NIFTY_MIDCAP150 buy & hold* | *17.70%* | *1.03* | *-44.2%* | — | — | — | — |
| 5 | **Donchian breakout** (`strat_breakout`) | **15.05%** | **0.74** | -54.6% | 15.09% | 18.77% | +15.0% | 70 |
| — | *NIFTY500 buy & hold* | *13.21%* | *0.86* | *-38.3%* | — | — | — | — |
| 6 | Multi-timeframe trend (`strat_mtf`) † | 11.78% | 0.63 | -45.7% | 11.80% | 20.33% | +16.5% | 45 |
| 3 | Taylor pullback (`strat_taylor`) | 8.55% | 0.52 | -46.9% | 8.23% | 16.33% | −0.5% | **495** |
| 7 | MTF + RS + sector (`strat_mtfrs`) | 6.22% | 0.41 | -43.9% | 6.23% | **24.35%** | +8.9% | 47 |
| 2 | Gann 3-day swing (`strat_gann`) | 4.51% | 0.32 | -43.5% | 4.43% | 11.10% | +4.9% | 199 |
| 1 | Kaufman %-swing (`strat_kaufman`) | 4.10% | 0.30 | **-61.8%** | 4.09% | 12.42% | −0.0% | 103 |
| 4 | Flag / pennant proxy (`strat_flag`) | **0.42%** | **0.10** | -43.3% | 0.39% | 2.08% | +1.0% | 64 |

† Method 6 already has a leaderboard row at **13.84% / 0.70 / −56.5%**
(`wf_mtf_trend`), reached through a monthly portfolio driver rather than this
event-replay one. The two constructions of the same idea land 2 points apart and
reach the same verdict; neither beats the index.

"Hindsight best" is the best single parameter set over the whole blind span,
chosen with full knowledge of it — the honesty gap, not a result.

### Sub-slice, 2020-07-01 → 2026-07-24

| Method | CAGR | **Sharpe** | MaxDD |
|---|---:|---:|---:|
| Donchian breakout | 23.62% | **1.02** | -43.3% |
| Multi-timeframe trend | 18.00% | 0.84 | -45.0% |
| Taylor pullback | 16.96% | 0.86 | -35.5% |
| MTF + RS + sector | 13.72% | 0.72 | -38.0% |
| Kaufman %-swing | 10.79% | 0.61 | -39.2% |
| Gann 3-day swing | 7.19% | 0.45 | -43.2% |
| Flag / pennant proxy | 2.96% | 0.27 | -30.8% |

### The verdict in one line

**The original study's headline survives the walk-forward, and gets stronger.**
On truthful point-in-time data, six of seven methods lose to NIFTY500
buy-and-hold blind, and the seventh (Donchian breakout, 15.05%) clears the index
by under two points while carrying a −54.6% drawdown against the index's −38.3%.
Not one of the seven beats NIFTY_MIDCAP150. Re-choosing parameters ten times from
prior data did not rescue any of them.

---

## 1. The result that matters most: the cost model was never the problem

The original study charged a flat 0.2% per side. The leaderboard charges Groww
itemised delivery costs on real rupee order values plus 5 bps slippage. Those
sound far apart, and at ₹1 lakh order sizes they are not:

| Convention | Round trip at ₹1 lakh |
|---|---:|
| Groww itemised + 5 bps slippage | **29.3 bps** + 10 bps slippage ≈ 39 bps |
| flat 0.2% per side | **40.0 bps** |

Both columns are reported above and **they never differ by more than 0.32 points
of CAGR** — and that maximum is Taylor's, the method that trades 495 times a
year. This closes a live question rather than leaving it open: the
`swing_methods` numbers were not an artefact of a punitive cost assumption, and
the leaderboard numbers are not flattered by a gentle one. Whatever is wrong with
these methods, friction is not it.

That the two agree this closely on a 495-trade-a-year strategy is the strongest
form of the check, because that is where a cost-model difference would compound
hardest.

## 2. Blind selection could not find the cell the original study identified

Method 7 is the sharpest case, and it reproduces the DMA ladder's failure mode
exactly. `strategies/swing_methods/out/REPORT.md` reported that one tuned S7 cell
— fresh-align entry, SMA100 exit, top sectors — was "the only configuration in
the study that beats buy-and-hold in both windows", at 20.2% IS / 21.7% OOS, and
labelled it *4 survivors out of 648 cells, close to what luck alone produces*.

Run here, that cell is real: pinned over the blind span,
`entry_mode=fresh_align, exit_mode=sma100, top_k=3` returns **24.35% CAGR / 1.17
Sharpe / −33.6% MaxDD** — the best row anywhere in this report and comfortably
past both indices.

**Blind selection got 6.22% / 0.41.** It picked that cell in only 3 of 10 folds,
and in the other seven train Sharpe pointed at `breakout20` entries instead. An
18-point honesty gap, on a cell the original authors had already flagged as
probably luck.

This is the third independent occurrence of the same pattern in this repo — the
DMA ladder's `both, MA100` cell, the momentum-live winner-trail, and now S7 — and
the reading is the same each time: **a good cell existing inside a grid is not
the same thing as a protocol being able to find it.** The honest headline for
method 7 is 6.22%, and the 24.35% belongs in the caveats, not the summary.

Every method shows some version of this gap. The blind-to-hindsight spread runs
from 1.7 points (flag, which has no edge to find) to 18.1 points (mtfrs), and it
is never negative.

## 3. Slow methods lose money per trade; the fastest one makes it

The per-trade statistics pooled over the blind folds invert the ranking the NAVs
give, and the inversion is the interesting part:

| Method | Trades/yr | Avg hold | Win rate | Avg net/trade | Profit factor |
|---|---:|---:|---:|---:|---:|
| Taylor pullback | 495 | 4.6 sessions | **62.9%** | **+0.234%** | **1.138** |
| Gann 3-day swing | 199 | 11.6 | 37.9% | +0.169% | 1.055 |
| Kaufman %-swing | 103 | 20.7 | 33.9% | −0.084% | 0.984 |
| Flag / pennant | 64 | 19.3 | 36.9% | −0.238% | 0.952 |
| Donchian breakout | 70 | 29.8 | 30.7% | −0.402% | 0.939 |
| MTF + RS + sector | 47 | 36.2 | 28.0% | −1.219% | 0.808 |
| Multi-timeframe trend | 45 | 40.3 | 29.3% | −1.308% | 0.820 |

**Only two of the seven have a profit factor above 1, and they are the two
fastest.** Taylor's 3-day-cycle proxy wins 63% of its trades and nets +0.23% on
each — a genuinely positive per-trade edge, net of costs, over 4,728 blind
trades. It still only compounds at 8.55%, because +0.23% on a 4.6-session hold
with 10 slots simply cannot fill a year.

The methods with the best NAVs have the *worst* per-trade numbers. Donchian
breakout compounds at 15.05% while losing 0.40% on the average trade, because
30.7% of its trades are held 30 sessions and a handful run very far. That is the
standard trend-following shape and it is the correct one to have; it is recorded
here because the table looks like a contradiction until you notice that
"profitable per trade" and "profitable per year" are different questions.

**The practical reading:** Taylor's rule has a real short-horizon edge that this
book construction cannot express — ten slots and a 4.6-session hold leaves the
book in cash too often (exposure 0.92 despite 495 trades/yr). If any of these
seven deserves further work it is that one, and the work is position sizing and
slot count, not the signal.

## 4. What each method's fold choices reveal

| Method | Chosen blind | Reading |
|---|---|---|
| Kaufman | `pct=0.08` in **10/10** | The grid edge, unanimously. Wider swings were always preferred; the published 5% default was never chosen. |
| Gann | `days=3` in 9/10, `days=4` once | The published default, confirmed — and it still returns 4.51%. |
| Taylor | `down_days=3, max_hold=8` in **10/10** | Both axes moved off the published default (2 down-days, 4-day hold), and the move is worth +9 points against the published −0.5%. |
| Flag | `flag_range=0.10` in 10/10, `pole_ret` split 5/5 | The pole threshold is noise — the selector could not tell 0.15 from 0.20. |
| Breakout | `n=20, n_exit=20` in **10/10** | The published default exactly, and the only method whose blind number matches its published one (15.05% vs 15.0%). |
| MTF | `entry_mode=breakout20` in 10/10, exit split 6/4 | Entry settled, exit never did. |
| MTF+RS | 5 distinct combos across 10 folds | **The least stable in the study**, and the one with the largest honesty gap. Instability and the gap are the same fact. |

Kaufman choosing the grid edge in all ten folds is worth naming: `pct=0.08` is
the widest swing offered, and the gradient pointed further out the whole way.
That is the same "the knob is a proxy for something else" shape the MACD clip
axis showed in the classical study — here the wider percentage simply means fewer,
longer trades, which is trend-following by another name.

## 5. Two implementation checks, both passed

**The simulator is the original one.** `wf_swing_methods.portfolio_sim` is a port
of `strategies/swing_methods/sim.py::portfolio_sim` with the cost model made
pluggable. Every run asserts equivalence before its first fold: at the native
cost profile the port and the original produce **bit-identical NAVs** (max
absolute gap `0.0`) and identical trade counts over the full 2014-2026 span —
e.g. method 7 at the default cell, 781 trades and +661.5664% total return both
ways. So the leaderboard column differs from the published numbers because of the
protocol and the universe, and provably not because the simulator was rewritten.

**The signal logic is imported, not transcribed.** Unlike `wf_fable_swings`,
which had to re-type `sw.py`'s expressions, every `build()` here is the original
function object imported from `strategies/swing_methods/`. There is no
transcription and therefore no transcription risk.

The one substitution is method 7's sector map. `swing_methods/data.py::sector_map`
reads `strategies/data/`, a directory this repo does not have, so it raises before
returning. Only that function is replaced, by the same PIT sector CSV plus
fallback parquet that `wf_hitpicks` and `wf_sectors` read. Coverage is measured
rather than assumed: **801 of 1,023 panel symbols classified (78.3%) across 11
sectors**, comfortably above the repo's own 60% bar, so the sector gate is
cleanly measurable here — unlike the classical study's final stack, which fell
below it.

---

## Caveats

- **Ten annual folds is ten observations.** None of the Sharpe differences under
  ~0.15 in this report is distinguishable from noise at that sample size.
- **Each fold's backtest starts flat**, so roughly one extra book turnover per
  year is charged against every curve here — the same handicap every leaderboard
  row carries.
- **The grids are small by design** (3 to 8 combos), and each brackets that
  method's own published default rather than searching away from it. A larger grid
  would raise the hindsight column and, on this evidence, would not raise the
  blind one.
- **The hindsight column is hindsight** and is labelled as such everywhere it
  appears. Method 7's 24.35% is the number most likely to be quoted out of
  context; it is not a blind result and the original study had already called that
  cell probable luck.
- **Method 6 now has two blind numbers** — 13.84% from `wf_mtf_trend`'s monthly
  portfolio driver and 11.78% from this event-replay one. They are different
  constructions of the same idea, not a discrepancy; both are reported and both
  lose to the index.
- **Selection is by train Sharpe throughout**, which §2 gives reason to distrust
  for these methods specifically. `--select-by calmar` and `--select-by cagr_pct`
  are supported; this report does not use them, because re-running a failed
  family under a second objective until it passes is the thing the protocol exists
  to prevent.

## Reproduce

```bash
cd backtest
for m in kaufman gann taylor flag breakout mtf mtfrs; do
  for prof in leaderboard native; do
    python3 wf_swing_methods.py --method "$m" --costs "$prof" \
      --out "outputs/wf_swingm_${m}_${prof}"
  done
done
```

Each run takes 30 s to 8 min depending on how many symbols the method's `build()`
walks in Python. Every directory carries the standard contract — `summary.json`,
`equity_curve.csv`, `folds.csv`, `config.json`,
`full_period_reference_curve.csv` — plus `trades.csv` and `trade_stats.json` with
the pooled blind per-trade statistics behind §3.

| Artefact | Path |
|---|---|
| Driver (all seven methods, both cost profiles) | `backtest/wf_swing_methods.py` |
| Runs | `backtest/outputs/wf_swingm_<method>_{leaderboard,native}/` |
| Original full-period study | `strategies/swing_methods/out/REPORT.md` |
| Method 6's other blind row | `backtest/outputs/wf_mtf_trend/` |
