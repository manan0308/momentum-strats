# Swing-Trading Benchmark — 7 Methods × 8 Datasets, Independent Replication

Run date: 2026-07-10. Own data only (Dhan daily CSVs, PIT membership, NSE
snapshots, benchmark index files — nothing external). Code: `swing/`
(`data.py`, `sim.py`, `strat_*.py`, `run_bench.py`, `run_sweep.py`); all
results in `swing/out/`. Conventions everywhere: signal at day-t close, fill
at t+1 open, long-only, 10 × 10% slots, 0.2%/side, 126d-momentum tie-break,
delisting force-exits.

## 1. The table you were given does NOT reproduce

Their claimed ranking vs ours (full-window stock-universe runs):

| Strategy | Their CAGR | Ours n500full 2010–26 | Ours PIT 2014–26 |
|---|---:|---:|---:|
| Taylor pullback proxy | 77.4% | **+3.5%** | **−0.5%** |
| MTF + RS + group (S7) | 38.9% | +30.1% | +8.9% |
| Multi-timeframe (S6) | 28.9% | +33.0% | +16.5% |
| Gann 3-day swing | 24.3% | +13.0% | +4.9% |
| Kaufman 5% swing | 15.5% | +20.2% | −0.0% |
| Flag/pennant proxy | −2.2% | +10.8% | +1.0% |
| 20-day breakout | −14.4% | **+42.5%** | **+15.0%** |
| EW buy-hold benchmark | — | +21.0% | +19.0% |

Their two extremes are inverted on our data. Taylor's 77% is exactly the
shape you get from optimistic fills/no costs: it trades ~4-day holds at
enormous turnover (~2,000 trades in 3 years in our sim), so a 0.4% round
trip erases it — hit rate is fine (54%), economics aren't. Our numbers are
with realistic next-open fills and costs; theirs cannot be, or ran on a
different market/universe. **Verdict: do not trust that table.**

## 2. Which strategies actually work here

Consistent across universes: **20-day breakout ≥ MTF (S6) ≈ MTF+RS+group
(S7) ≫ Gann > Kaufman ≈ flag > Taylor.** Slow trend-capture beats fast
swing-capture on Indian dailies after costs — the podcast's instinct that
methods 6 & 7 are the serious ones is directionally right (they are top-3),
and its history lesson (Livermore: sit through the move) is what the numbers
say too.

But the universe matters more than the strategy:

| CAGR, full window | n500full | PIT (honest) | mid150 | small250 | micro250 | n100 |
|---|---:|---:|---:|---:|---:|---:|
| breakout | 42.5 | 15.0 | 36.4 | 38.3 | 44.6 | 14.3 |
| mtf | 33.0 | 16.5 | 29.1 | 32.6 | 40.2 | 15.1 |
| mtfrs | 30.1 | 8.9 | 27.3 | 33.9 | 21.5 | 13.9 |
| EW benchmark | 21.0 | 19.0 | 26.0 | 19.7 | 22.8 | 18.5 |

- **PIT 2014–26 is the only honest column** (entries gated by actual
  point-in-time Nifty-500 membership, delisted names included). There,
  every default-parameter strategy LOSES to EW buy-hold (19.0%).
- n500full/mid150/small250/micro250 are inflated by inclusion/survivorship
  bias — you "buy" future index entrants before their inclusion. The
  breakout's 42.5% → 15.0% collapse from n500full to PIT is that bias
  measured: ~2/3 of the apparent edge.
- all-NSE dataset: EW "benchmark" of 113% CAGR = pure survivorship garbage
  (currently-listed names only); ignore that column for conclusions
  (`bench_allnse.csv` kept for the record).
- **Indices/sectors as instruments** (`bench_indices.csv`): every timing
  method loses to buy-hold on nearly all 11 index series (Taylor negative on
  all). Whatever edge exists is stock-selection, not index timing.

## 3. Tuning S6/S7 (720 configs each universe, all cells saved)

Sweep: entry {breakout20, fresh_align, pullback20, pullback50} × exit
{sma50, sma100, sma200, lo20, slope50neg, align_off} × RS lookback
{63,126,252} × top-k sectors {2,3,5} × regime {none, soft, hard}.
Files: `sweep_s6_pit.csv`, `sweep_s7_pit.csv`, + n500full versions.

On PIT, tuned honestly (IS 2014–21 AND OOS 2022+ both above the 17.3–19.7%
benchmark), only **4 of 648 S7 cells** survive — and **zero S6 cells**:

| entry | exit | rs_lb | top_k | regime | full | IS | OOS | MaxDD |
|---|---|---|---|---|---:|---:|---:|---:|
| fresh_align | sma100 | 63 | 5 | none | 20.8% | 20.2% | **21.7%** | −36% |
| pullback50 | sma200 | 126 | 3 | none | 20.6% | 22.3% | 17.7% | −46% |
| pullback20 | sma200 | 252 | 2 | soft | 22.2% | 25.1% | 17.5% | −40% |
| pullback50 | sma200 | 252 | 5 | none | 19.8% | 21.3% | 17.1% | −36% |

4 survivors out of 648 is close to what luck alone would produce — treat the
best cell as "plausibly real, monitor live", not proven. The max-CAGR cells
(24.9% full) all decay to ~10% OOS: classic overfit, listed but not
recommended. Patterns that ARE stable across the sweep: slow exits
(sma100/sma200) beat fast ones, top-5 sectors beats top-2 (looser gate =
more candidates), and fresh-alignment entries transfer best OOS.

## 4. Regime filter (NIFTY500 < 200d SMA → cash) — CAGR vs drawdown

Mean across all 216 S7 configs on PIT: hard regime exit costs ~nothing on
full CAGR (+0.4pp, beats "none" in 57% of configs), ADDS +2.5pp OOS CAGR on
average, and cuts mean MaxDD from −39% to −30%. On the bull-tilted n500full
it costs ~3pp CAGR in 82% of configs (biased universes recover too fast to
leave). For the recommended stable cell specifically the filter is NOT free:

| fresh_align/sma100/63/5 | full CAGR | OOS CAGR | MaxDD |
|---|---:|---:|---:|
| none | 20.8% | 21.7% | −35.8% |
| soft | 15.1% | 9.4% | −26.2% |
| hard | 14.0% | 9.0% | −23.0% |

Given the stated preference (max CAGR, drawdown tolerated): run it with
**regime = none** and accept the −36%. The hard filter is the right dial
only if a sub −25% drawdown ever becomes a requirement.

## 5. Bottom line

1. The 77%-CAGR table is not reproducible under honest fills and costs;
   its ranking inverts on our data.
2. On truthful point-in-time data, default swing systems — all seven —
   lose to equal-weight buy-hold. India 2014–26 paid you to hold, not to
   swing.
3. The only configuration that beats buy-hold in-sample AND out-of-sample
   is tuned S7: **multi-timeframe alignment freshly turning on + 63d RS in
   the top quartile + top-5 sector momentum, exit below the 100d SMA, no
   regime filter — ~21% CAGR both windows vs 17–19% benchmark,
   −36% MaxDD** — a modest, plausibly-real edge resting on 305 trades and
   4-in-648 sweep survivorship. Position it as an overlay on the same
   capital you'd otherwise index, not as a discovery.
4. The apparent 30–45% CAGRs on non-PIT universes are inclusion bias, worth
   nothing live. Any strategy you consider must be re-run on `pit` before
   believing it.
