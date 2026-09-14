
---

# Widening the universe — top-500 / 750 / 1000 on the all-market database

_Added 2026-07-28. Runs: `backtest/outputs/wf_<family>_<universe>/`._

The four families above are all measured inside the Nifty 500. The obvious
question is whether the momentum edge is bigger outside it — more small
names, more dispersion, more momentum to harvest — or whether widening the
net just buys drawdown and illiquidity. The survivorship-free all-market
database (`data/db/`) makes that testable for the first time: it keeps the
613 symbols that stopped trading, which is precisely the population a
microcap backtest on a survivor-only source silently deletes.

## Protocol

|  |  |
|---|---|
| Price panel | `data/db/all_market_adjusted.parquet` — the unadjusted all-market tape back-adjusted for the 707 curated corporate actions (`data/94-26 backtest data/pipeline/build_all_market_adjusted.py`, validated in `results/record/provenance/all_market_adjusted/REPORT.md`) |
| Universe | month-end liquidity bands from `db/all_market_universes.parquet`, forward-filled causally; **top500** = band top500, **top750** = + 501_750, **top1000** = + 751_1000. Non-ETF, EQ/BE only (baked into the bands file), ≥ ₹1 cr median turnover over 63 sessions on top |
| Train | expanding window from 2016-01-01 (the database starts there) |
| Test | 12-month blind folds, 2018-01-01 → 2026-07-24 (9 folds) |
| Selection | highest train Sharpe, locked before the window opens |
| Costs | Groww itemised delivery charges + 5 bps slippage, ₹10 lakh capital |
| Grids | identical to the Nifty-500 runs of the same family |

### The window caveat, stated once and meant throughout

The all-market database begins 2016-01-01, so this study trains from 2016 and
tests **2018-2026**. The Nifty-500 leaderboard above trains from 2014 and tests
**2017-2026**. Those are different windows, and 2017 was a strong year for
Indian mid- and small-caps, so the Nifty-500 rows are flattered relative to
everything in this section. **Do not read the nifty500 column as a like-for-like
comparison.** The `top500` column is the control that matters: it is the same
panel, the same window and the same code as `top750`/`top1000`, differing only
in how wide the net is thrown. Universe-width conclusions are drawn from that
column across, never from the nifty500 column.

## Blind out-of-sample, 2018-01-01 → 2026-07-24

| Family / universe | CAGR | **Sharpe** | MaxDD | Calmar | Fold hits |
|---|---:|---:|---:|---:|---:|
| *NIFTY500 buy & hold* | *10.92%* | ***0.71*** | *-38.3%* | *0.29* | *—* |
| *NIFTY_MIDCAP150 buy & hold* | *14.16%* | ***0.83*** | *-44.2%* | *0.32* | *—* |
| *NIFTY_SMALLCAP250 buy & hold* | *10.88%* | ***0.63*** | *-60.8%* | *0.18* | *—* |
| *NIFTY_MICROCAP250 buy & hold* | *14.51%* | ***0.74*** | *-71.2%* | *0.20* | *—* |
| Naive momentum — **top500** | 16.05% | **0.70** | -51.4% | 0.31 | 5/9 |
| Naive momentum — **top750** | 22.12% | **0.90** | -50.2% | 0.44 | 6/9 |
| Naive momentum — **top1000** | 11.41% | **0.55** | -65.7% | 0.17 | 6/9 |
| RAM-15 risk-adjusted momentum — **top500** | 17.03% | **0.78** | -49.1% | 0.35 | 5/9 |
| RAM-15 risk-adjusted momentum — **top750** | 12.89% | **0.64** | -47.7% | 0.27 | 6/9 |
| RAM-15 risk-adjusted momentum — **top1000** | 10.07% | **0.54** | -48.4% | 0.21 | 6/9 |
| Keep-Winners Rotation — **top500** | 17.34% | **0.84** | -41.7% | 0.42 | 7/9 |
| Keep-Winners Rotation — **top750** | 16.14% | **0.79** | -44.6% | 0.36 | 6/9 |
| Keep-Winners Rotation — **top1000** | 20.40% | **0.93** | -38.8% | 0.53 | 6/9 |

Benchmarks are buy-and-hold price indices measured over the exact same dates.
NIFTY_MICROCAP250 is included because it is the honest bar for the widened
universes — beating NIFTY500 while trading microcaps proves nothing if plain
microcap beta did better.

Two readings worth taking before the detail. First, on **this** window the
momentum families do clear mid-cap beta on Sharpe, which they did not on the
2017-2026 window at the top of this file: NIFTY_MIDCAP150 returns 0.83 here
against 1.03 there, because 2018 was a mid-cap bear year and this study starts
in it. That is a statement about the window, not a new edge — read it as a
warning about how much these rankings move with the start date. Second, the
microcap index itself compounds at 14.5% with a 0.74 Sharpe and a **-71.2%**
drawdown; four of the nine strategy rows fail to beat even that Sharpe, and
they are trading the same population with more machinery and more turnover.

## The answer: does widening help?

| Family (CAGR / Sharpe / MaxDD) | top500 | top750 | top1000 | nifty500 † |
|---|---:|---:|---:|---:|
| Naive momentum | 16.1% / 0.70 / -51% | 22.1% / 0.90 / -50% | 11.4% / 0.55 / -66% | *21.1% / 0.92 / -52%* |
| RAM-15 risk-adjusted momentum | 17.0% / 0.78 / -49% | 12.9% / 0.64 / -48% | 10.1% / 0.54 / -48% | *19.1% / 0.93 / -38%* |
| Keep-Winners Rotation | 17.3% / 0.84 / -42% | 16.1% / 0.79 / -45% | 20.4% / 0.93 / -39% | *18.5% / 0.97 / -38%* |

† different panel *and* different window (2017-2026, PIT Nifty 500 prices) —
shown for continuity with the table at the top of this file, not as a
controlled comparison.

**There is no consistent direction.** Widening helps naive momentum at
top750 (+6.1 points of CAGR, +0.19 Sharpe over its own top500 control) and
destroys it at top1000 (-4.6 points, and a -65.7% drawdown). It hurts RAM-15
monotonically, costing 0.25 of Sharpe by top1000. It leaves the rotation
family roughly flat to better, dipping slightly at top750 and then producing
the best row in this whole section at top1000. Three families, three different
shapes, nine folds each: the honest reading is that universe width is not a
lever with a reliable sign, and reporting only the family that went your way
would be selecting a result rather than finding one.

Note the sign convention in the delta table below: max drawdown is negative,
so a **positive** ΔMaxDD means a shallower drawdown.

**What does generalise is the drawdown, and it explains the spread.** In the
deep band the families separate by how much junk their score lets in. Naive
momentum has no volatility control at all and takes -65.7% at top1000, 14
points worse than its own top500 run. The rotation score explicitly penalises
high realised vol, high ATR/price, wide Bollinger width and stretched
extension, and it takes **-38.8%** — its *smallest* drawdown of the three
universes. Those gates were built as return filters; what this section shows
is that their real job is surviving the low-quality tail of the market, and
that job only becomes visible once you look for names outside the liquid 500.

**And it is not that the extra names are good — it is that a selective score
can leave them alone.** The band-alone runs below are the decisive test.
Traded on their own, the added bands beat their family's own top500 control
in exactly **one of six** cases (the rotation score on 501-750, 0.91 against
0.84). The deep 751-1000 band alone manages 0.46-0.68 Sharpe against 0.70-0.84
for the same three families' top500, and for the rotation score it produces
the worst drawdown anywhere in this study, **-79.2%** — the same gates that
protect it at top1000 cannot save a book with nowhere better to go. So the
rotation family's top1000 gain is not the deep band contributing; it is a
wider pool to *choose from*, most of which the score declines. Widening the
universe is a bet on your filter, not on the names you have added.

Change versus the same family's `top500` control — the clean read on universe
width, since nothing else moves:

| Widening | ΔCAGR | ΔSharpe | ΔMaxDD |
|---|---:|---:|---:|
| Naive momentum → top750 | +6.07 pp | +0.19 | +1.2 pp |
| Naive momentum → top1000 | -4.64 pp | -0.15 | -14.3 pp |
| RAM-15 risk-adjusted momentum → top750 | -4.14 pp | -0.14 | +1.4 pp |
| RAM-15 risk-adjusted momentum → top1000 | -6.96 pp | -0.25 | +0.7 pp |
| Keep-Winners Rotation → top750 | -1.20 pp | -0.05 | -2.9 pp |
| Keep-Winners Rotation → top1000 | +3.06 pp | +0.08 | +2.9 pp |

## Trading the added band on its own

A nested universe dilutes whatever the extra names contribute — 250 new
names compete with 500 incumbents for 10-15 slots, so most of the book
stays where it was. Trading each band alone measures the marginal
population directly, and is the sharper test of "is there more momentum
juice down there?"

| Family / band | CAGR | **Sharpe** | MaxDD | Calmar | Fold hits |
|---|---:|---:|---:|---:|---:|
| *NIFTY_SMALLCAP250 buy & hold* | *10.88%* | ***0.63*** | *-60.8%* | *0.18* | *—* |
| *NIFTY_MICROCAP250 buy & hold* | *14.51%* | ***0.74*** | *-71.2%* | *0.20* | *—* |
| Naive momentum — top500 | 16.05% | **0.70** | -51.4% | 0.31 | 5/9 |
| Naive momentum — 501-750 alone | 11.70% | **0.58** | -56.1% | 0.21 | 6/9 |
| Naive momentum — 751-1000 alone | 9.99% | **0.56** | -50.1% | 0.20 | 5/9 |
| RAM-15 risk-adjusted momentum — top500 | 17.03% | **0.78** | -49.1% | 0.35 | 5/9 |
| RAM-15 risk-adjusted momentum — 501-750 alone | 11.38% | **0.59** | -50.9% | 0.22 | 5/9 |
| RAM-15 risk-adjusted momentum — 751-1000 alone | 12.03% | **0.68** | -38.9% | 0.31 | 5/9 |
| Keep-Winners Rotation — top500 | 17.34% | **0.84** | -41.7% | 0.42 | 7/9 |
| Keep-Winners Rotation — 501-750 alone | 18.92% | **0.91** | -54.3% | 0.35 | 7/9 |
| Keep-Winners Rotation — 751-1000 alone | 8.86% | **0.46** | -79.2% | 0.11 | 5/9 |

The `top500` row of each family is repeated here as its own control.

## Is the deep-band result a data artefact?

The obvious suspicion is that the microcap bands look worse because their
prices are dirtier — an unrepaired bonus prints as a fake -33% and the
momentum rank picks up the rebound. Counted directly, that is not big
enough to matter: below is every >40% one-day move that survives the
corporate-action repair, intersected with the dates each universe was
actually allowed to hold that name.

| Universe | Contaminated name-days | Eligible name-days | Share |
|---|---:|---:|---:|
| top500 | 53 | 1,283,146 | 0.413 bp |
| top750 | 71 | 1,871,440 | 0.379 bp |
| top1000 | 87 | 2,296,439 | 0.379 bp |

Under half a basis point of name-days in every universe, and *lower* in
the wide ones than in top500 — the contamination does not concentrate in
the microcap bands. Even granting that each such day can push one name to
the top of a 15-name book for a month, 87 events spread over 103 months
cannot move a nine-year CAGR by five points. The deep band underperforms
because it is a worse band, not because the file is broken. What the
repair pass genuinely bought is the *absence* of the 707 large actions it
did fix — before it, the same panel carried 878 fake ±50-90% days for a
momentum rank to chase.

## Sub-slice, 2020-07-01 → 2026-07-24

The post-COVID run, on the same footing as the sub-slice table above.

| Family / universe | CAGR | **Sharpe** | MaxDD | Calmar |  |
|---|---:|---:|---:|---:|---:|
| *NIFTY500 buy & hold* | *17.65%* | ***1.20*** | *-18.8%* | *0.94* | *—* |
| *NIFTY_MIDCAP150 buy & hold* | *25.81%* | ***1.46*** | *-21.6%* | *1.20* | *—* |
| *NIFTY_SMALLCAP250 buy & hold* | *27.19%* | ***1.40*** | *-26.9%* | *1.01* | *—* |
| *NIFTY_MICROCAP250 buy & hold* | *35.94%* | ***1.58*** | *-28.5%* | *1.26* | *—* |
| Naive momentum — **top500** | 28.89% | **1.10** | -37.0% | 0.78 | — |
| Naive momentum — **top750** | 37.96% | **1.34** | -35.6% | 1.06 | — |
| Naive momentum — **top1000** | 25.63% | **1.05** | -46.4% | 0.55 | — |
| RAM-15 risk-adjusted momentum — **top500** | 28.39% | **1.14** | -27.6% | 1.03 | — |
| RAM-15 risk-adjusted momentum — **top750** | 22.67% | **1.01** | -30.2% | 0.75 | — |
| RAM-15 risk-adjusted momentum — **top1000** | 18.60% | **0.86** | -41.6% | 0.45 | — |
| Keep-Winners Rotation — **top500** | 28.10% | **1.23** | -27.4% | 1.03 | — |
| Keep-Winners Rotation — **top750** | 28.55% | **1.25** | -29.8% | 0.96 | — |
| Keep-Winners Rotation — **top1000** | 32.81% | **1.34** | -33.9% | 0.97 | — |

## Do the same parameters get chosen?

If widening the universe changed what the strategy *is*, the fold-by-fold
parameter choices would move with it. Mostly they do not.

| Family / universe | Most-chosen parameters | Folds choosing it | Distinct combos |
|---|---:|---:|---:|
| Naive momentum — top500 | lookback=252, top_n=15 | 8/9 | 2 |
| Naive momentum — top750 | lookback=252, top_n=10 | 8/9 | 2 |
| Naive momentum — top1000 | lookback=252, top_n=25 | 4/9 | 3 |
| Naive momentum — *nifty500* † | lookback=126, top_n=25 | 5/10 | 2 |
| RAM-15 risk-adjusted momentum — top500 | w6m=0.5, n_hold=20 | 4/9 | 3 |
| RAM-15 risk-adjusted momentum — top750 | w6m=0.5, n_hold=10 | 3/9 | 3 |
| RAM-15 risk-adjusted momentum — top1000 | w6m=0.5, n_hold=10 | 3/9 | 4 |
| RAM-15 risk-adjusted momentum — *nifty500* † | w6m=0.5, n_hold=20 | 4/10 | 3 |
| Keep-Winners Rotation — top500 | keep_rank=40, max_keep=5, book=10 | 7/9 | 3 |
| Keep-Winners Rotation — top750 | keep_rank=40, max_keep=5, book=10 | 4/9 | 4 |
| Keep-Winners Rotation — top1000 | keep_rank=40, max_keep=5, book=10 | 9/9 | 1 |
| Keep-Winners Rotation — *nifty500* † | keep_rank=40, max_keep=5, book=10 | 10/10 | 1 |

Two things stand out. The rotation family picks `keep_rank=40, max_keep=5,
book=10` in **9 of 9** folds at top1000 and in 10 of 10 on the Nifty 500 — the
same book rule wins on a completely different panel, universe and window,
which is about as strong a stability result as this repo has. And naive
momentum moves its lookback from 126 sessions on the Nifty 500 to **252 in
every all-market universe**: given a wider, noisier cross-section the
selector reaches for the slower signal, consistently and without being told
to. That is the one place where widening the universe visibly changed what
gets chosen rather than only what it earns.

## Fold-by-fold blind returns (%)

| Family / universe | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Naive momentum — top500 | -21.4 | -4.9 | +80.6 | +57.9 | -26.9 | +85.0 | +1.5 | -6.0 | +29.9 |
| Naive momentum — top750 | -25.4 | +1.8 | +77.0 | +139.0 | -16.1 | +51.1 | +24.8 | -18.1 | +32.9 |
| Naive momentum — top1000 | +0.2 | -24.1 | +12.4 | +103.1 | -38.4 | +81.0 | +17.3 | -6.1 | +18.3 |
| RAM-15 risk-adjusted momentum — top500 | -13.8 | +5.9 | +66.3 | +55.2 | -11.6 | +49.5 | -1.8 | -6.7 | +34.8 |
| RAM-15 risk-adjusted momentum — top750 | -12.8 | +11.2 | +11.4 | +32.4 | -3.7 | +39.3 | +16.3 | -1.6 | +28.4 |
| RAM-15 risk-adjusted momentum — top1000 | -11.5 | +10.8 | +21.3 | +33.3 | -25.8 | +41.6 | +30.2 | -10.2 | +16.9 |
| Keep-Winners Rotation — top500 | -11.2 | +12.6 | +36.2 | +59.1 | +19.1 | +36.9 | -4.2 | +6.8 | +8.7 |
| Keep-Winners Rotation — top750 | -14.8 | +4.4 | +27.1 | +84.7 | -2.4 | +51.2 | -6.6 | +4.0 | +20.3 |
| Keep-Winners Rotation — top1000 | -14.0 | +16.5 | +28.3 | +89.3 | -3.8 | +63.5 | -7.8 | +7.6 | +29.1 |

The last fold is a part-year (2026-01-01 → 2026-07-24).

## Capacity — the caveat that decides whether any of this is tradable

Median daily turnover per name at the month-end, ₹ crore, by band (from `db/all_market_universes.parquet`):

| Year | top500 | 501_750 | 751_1000 |
|---|---:|---:|---:|
| 2016 | 8.59 | 0.84 | 0.30 |
| 2017 | 16.06 | 1.66 | 0.59 |
| 2018 | 16.70 | 1.33 | 0.44 |
| 2019 | 10.54 | 0.68 | 0.21 |
| 2020 | 15.85 | 1.16 | 0.29 |
| 2021 | 34.02 | 4.07 | 1.43 |
| 2022 | 34.34 | 4.32 | 1.63 |
| 2023 | 49.36 | 7.09 | 3.04 |
| 2024 | 88.06 | 13.32 | 5.70 |
| 2025 | 74.14 | 12.09 | 5.12 |
| 2026 | 101.62 | 15.65 | 6.96 |

This is the number that decides whether the wider universes are real. The
`751_1000` band traded a **median ₹0.21-0.59 crore a day in 2016-2019** — a
single name, both sides. A ₹10 lakh book spread over 15 names puts roughly
₹67,000 into each position, which is a few percent of a day's volume and is
fine. Scale that book to ₹5 crore and each position is ₹33 lakh against a
₹30 lakh median day: you are the market, and the 5 bps slippage assumption in
these runs becomes fiction. **The top750 and top1000 results are honest at ₹10
lakh-₹1 crore and meaningless above roughly ₹5 crore in the early years.** The
₹1 cr turnover floor already removes the worst of it — it is why the top1000
universe only carries a median 656-725 eligible names in 2016-2020 against
994 after 2021 — but a floor that binds on a third of the universe is itself
evidence that the deep band was not investable then.

Median eligible names per day after the ₹1 cr floor — the universe that actually gets traded, not the one on paper:

| Universe | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| top500 | 497 | 498 | 499 | 498 | 499 | 498 | 498 | 498 | 496 | 497 | 497 |
| top750 | 685 | 745 | 743 | 646 | 704 | 748 | 747 | 747 | 745 | 746 | 745 |
| top1000 | 710 | 886 | 837 | 656 | 725 | 992 | 994 | 995 | 994 | 994 | 994 |

## Runs and how to reproduce

```bash
python3 "data/94-26 backtest data/pipeline/build_all_market_adjusted.py"   # one-off: the adjusted panel
cd backtest
for fam in momentum ram15 rotate3; do
  for uni in top500 top750 top1000; do
    python3 wf_all_market.py --family $fam --universe $uni \
      --out outputs/wf_${fam}_${uni}
  done
done
cd .. && for r in backtest/outputs/wf_*_top*/; do
  python3 results/app/visualiser/plot_report.py "$r" \
    --benchmarks NIFTY500,NIFTY_MIDCAP150,NIFTY_SMALLCAP250
done
python3 backtest/studies/report_all_market.py --append results/WALKFORWARD_LEADERBOARD.md
```

| Run directory | CAGR | Sharpe | MaxDD |
|---|---:|---:|---:|
| `backtest/outputs/wf_momentum_band_501_750` | 11.70% | 0.58 | -56.1% |
| `backtest/outputs/wf_momentum_band_751_1000` | 9.99% | 0.56 | -50.1% |
| `backtest/outputs/wf_momentum_top1000` | 11.41% | 0.55 | -65.7% |
| `backtest/outputs/wf_momentum_top500` | 16.05% | 0.70 | -51.4% |
| `backtest/outputs/wf_momentum_top750` | 22.12% | 0.90 | -50.2% |
| `backtest/outputs/wf_ram15_band_501_750` | 11.38% | 0.59 | -50.9% |
| `backtest/outputs/wf_ram15_band_751_1000` | 12.03% | 0.68 | -38.9% |
| `backtest/outputs/wf_ram15_top1000` | 10.07% | 0.54 | -48.4% |
| `backtest/outputs/wf_ram15_top500` | 17.03% | 0.78 | -49.1% |
| `backtest/outputs/wf_ram15_top750` | 12.89% | 0.64 | -47.7% |
| `backtest/outputs/wf_rotate3_band_501_750` | 18.92% | 0.91 | -54.3% |
| `backtest/outputs/wf_rotate3_band_751_1000` | 8.86% | 0.46 | -79.2% |
| `backtest/outputs/wf_rotate3_top1000` | 20.40% | 0.93 | -38.8% |
| `backtest/outputs/wf_rotate3_top500` | 17.34% | 0.84 | -41.7% |
| `backtest/outputs/wf_rotate3_top750` | 16.14% | 0.79 | -44.6% |

## Known limits of this section

- **Sub-40% corporate actions are still unadjusted.** The repair pass keys off
a >40% one-day move detector, so a 1:2 bonus (-33%) survives into the panel.
`results/record/provenance/all_market_adjusted/REPORT.md` §3 quantifies it: 707 of 878 credible
suspect days repaired, 171 left (all of them cases where no clean split ratio
fit), and on a 60-symbol sample roughly 40% of corporate actions by count are
below the detection floor. In a 500-1000 name cross-section a stray bonus step
is one name's noise; it would not be acceptable for a single-name study.

- **Nine folds, one market.** 2018-2026 contains one crash and one very long
bull run. Nine annual observations cannot separate a universe effect worth 2
points of CAGR from luck, and none of the differences in the tables above clear
that bar on their own.

- **Fold boundaries still cost a round trip.** Every fold starts flat, as in
the runs above, so all rows are penalised identically.

- **The bands are liquidity, not size.** `top1000` means the 1000 most traded
non-ETF EQ/BE names, which is not the same as the 1000 largest. For true size
buckets use `db/all_market_universes_mcap.parquet` (AMFI, 2018+).
