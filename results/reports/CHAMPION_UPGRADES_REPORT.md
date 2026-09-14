# Two upgrades to the champion equity book, both walked forward blind — and both rejected

_Added 2026-08-01. Driver: [`backtest/studies/wf_champion_upgrades.py`](../../backtest/studies/wf_champion_upgrades.py).
Tests: [`backtest/tests/test_wf_champion_upgrades.py`](../../backtest/tests/test_wf_champion_upgrades.py) — 25 passed.
Runs: `backtest/outputs/wf_champ_{buffer,buffer_control,buffer_fixed,blend,blend_goldonly,blend_fixed}/`._

> **Evidence-generation note.** These runs use the retained legacy PIT package. The
> published `blend_momlowvol_gold40` bar is a fixed-40 hindsight comparator, not a
> fully nested blind allocation. `wf_champ_blend` selects the defensive mix inside
> each fold but freezes the equity sleeve. A corrected entity-aware run that jointly
> selects equity parameters and defensive mix is a separately named `*_v2` result.

The leaderboard's best honest equity row is [`wf_mom_lowvol`](../record/WALKFORWARD_LEADERBOARD.md) —
12-1 momentum ranked inside the low-volatility half of each date's eligible
cross-section, eight names, monthly — at **28.89% / 1.44 / −35.6%** blind. Two
components already validated elsewhere in this repo had never been pointed at
it, and this study points them at it under the house protocol: expanding train
from 2014-01-01, ten 12-month blind test folds from 2017-01-01, parameters
locked on train Sharpe before each window opens, out-of-sample pieces
chain-linked. Costs are Groww + 10 bps + 5 bps slippage, monthly.

**Both upgrades were rejected by blind selection, and in the folds where
selection took one it lost money in every single one.** The four-asset blend
does not beat the hand-fixed gold blend it was built to improve on, and the one
apparent way in which it does turns out to be a single year doing all the work.

---

## The headline table

Blind out-of-sample, 2017-01-02 → 2026-07-24, all rows on the same panel, same
costs, same folds:

| Row | CAGR | **Sharpe** | MaxDD | Calmar | Fold hits | Run |
|---|---:|---:|---:|---:|---:|---|
| **Frozen top-8, no upgrade on the menu** | **30.83%** | **1.48** | −38.5% | 0.80 | 9/10 | `wf_champ_buffer_control` |
| Study 1 — buffer × weighting, 8 combos searched | 29.67% | 1.43 | −40.8% | 0.73 | 9/10 | `wf_champ_buffer` |
| Study 2 — four-asset blend, 19 combos searched | 25.68% | 1.63 | −27.0% | 0.95 | 9/10 | `wf_champ_blend` |
| Study 2 ablation — gold-only menu, 4 combos | 25.89% | **1.65** | −27.0% | 0.96 | 9/10 | `wf_champ_blend_goldonly` |
| *`wf_mom_lowvol` — the published equity bar* | *28.89%* | *1.44* | *−35.6%* | *0.81* | *9/10* | `wf_mom_lowvol` |
| *`blend_momlowvol_gold40` — the published blend bar* | *25.24%* | ***1.77*** | *−24.6%* | ***1.03*** | — | `blend_momlowvol_gold40` |
| *NIFTY500 buy & hold* | *13.21%* | *0.86* | *−38.3%* | *0.34* | — | — |

Read the first two rows against each other, not against the published bar. The
equity sleeve here is **frozen** at `top_n=8, vol_split=median` — the modal
winner of `wf_mom_lowvol`'s own per-fold search, which chose it in eight of ten
folds — so that the buffer cannot win by quietly re-tuning book width. Freezing
means the control is not numerically identical to the published 28.89%, and the
`wf_champ_buffer_control` run exists precisely so the upgrades have a same-run
baseline to be measured against.

---

## The control is the champion book, verified rather than asserted

Every number in Study 1 is a difference against `exit_rank=8, equal`, so if that
point is not the published `mom_lowvol` book at width 8, the study measures
nothing. It was checked two ways rather than argued for.

Driven through the engine over 2017-01-02 → 2020-12-31 on the real PIT store,
the study's no-buffer control and `wf_csmom_variants.mom_lowvol_weights` at
`top_n=8, vol_split=median` produce **max |NAV difference| = 0.000000 on ₹10,00,000
of capital**, identical to four decimal places on CAGR, Sharpe and drawdown
(24.2964% / 1.1603 / −35.712% both), and **0 of 48 rebalance dates with a
different pick set**. The synthetic-fixture version of the same assertion is
frozen in the test suite so it runs on every commit.

That matters because the buffer is not a separate code path bolted beside the
book — it is the *same* path at `exit_rank = TOP_N`, where the survival cutoff
equals the book width so nothing survives that would not have been re-picked
anyway. One parameter, one code path, exactly as `ml_ranker_v2/book.py` produces
its own control.

There is a third check that came free, and it is the strongest of the three.
`wf_mom_lowvol` chose `top_n=8` in folds 3 through 10 and `top_n=25` in folds 1
and 2. If the frozen control is really that book, its fold returns must agree
with the published run's **exactly** in the eight folds where the published run
also held eight names, and differ in the two where it held 25. They do:

| Fold | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `wf_mom_lowvol` (top_n free) | 44.39 | −8.39 | 7.58 | 35.96 | 91.75 | 16.57 | 47.00 | 41.48 | 15.54 | 8.74 |
| this study's control (frozen 8) | **54.11** | **−0.97** | 7.58 | 35.96 | 91.75 | 16.57 | 47.00 | 41.48 | 15.54 | 8.74 |

Eight identical fold returns across two independently written weight functions,
and the two that differ are exactly the two the published run tuned away from
width 8.

---

# STUDY 1 — the holding buffer, and inverse-vol weighting

## What was tested

Enter on the top 8 of the screened pool; sell a held name only when it falls out
of a wider top `exit_rank`. Grid: `exit_rank ∈ {8, 12, 16, 24}` — where 8 is the
no-buffer control — crossed with `weighting ∈ {equal, invvol}`, eight combos.
Inverse-vol weights are capped at 2× the equal weight; `csmom_volscaled` caps at
a flat 0.15, but at width 8 the equal weight is already 0.125, so a flat cap
would collapse the tilt to nothing and make the comparison vacuous.

The motivation was `ML_RANKER_V2_REPORT` §2.2, which measured a buffer on the
plain 12-1 top-20 book and took it from 24.75% / 1.053 at 3.9× name turnover to
27.12% / 1.116 at 1.6×. The thesis — a slow, persistent characteristic re-ranks
mostly by noise month to month, so refusing to act on small changes saves
friction and loses nothing — should if anything apply *more* strongly to a
low-volatility screen, which is the slower signal. Alongside it,
inverse-volatility weighting *within* the eight, which `csmom_volscaled` already
runs on the unscreened top-N.

## The result: selection took the buffer twice and lost both times

**Blind selection chose the no-buffer point in 8 of 10 folds and equal weight in
10 of 10.** Inverse-vol was never chosen once. The two folds that did take a
buffer both chose `exit_rank=16`, and the per-fold difference against the
no-upgrade control is:

| Fold | Window | Control | Buffer search | Chosen | Difference |
|---:|---|---:|---:|---|---:|
| 1 | 2017 | +54.11% | +52.82% | `k16_equal` | **−1.29 pp** |
| 2 | 2018 | −0.97% | −8.28% | `k16_equal` | **−7.31 pp** |
| 3–10 | 2019–2026 | — | — | `nobuf_equal` | 0.00 pp |

Mean −0.86 pp, **0 wins in 10**, t = −1.18. At |t| < 2 the strict reading is
that the buffer is noise around the plain rule rather than a proven loss — but
it is noise that was never once positive, and it did all its damage in 2018, the
one down year in the blind window. The stitched drawdown goes from −38.5% to
−40.8% on the strength of those two folds alone.

## The turnover the buffer promised was delivered; it just did not pay

This is the part worth keeping. The buffer's mechanism works exactly as
advertised — name turnover falls monotonically as the cutoff widens — and the
return does not follow it:

| Rule | CAGR | Sharpe | MaxDD | Calmar | Name turnover / yr |
|---|---:|---:|---:|---:|---:|
| `nobuf_equal` | 29.84% | **1.389** | −35.7% | 0.84 | **6.97×** |
| `nobuf_invvol` | 29.51% | 1.387 | −36.2% | 0.82 | 6.97× |
| `k12_equal` | 26.52% | 1.252 | −42.1% | 0.63 | 5.86× |
| `k12_invvol` | 26.47% | 1.262 | −41.6% | 0.64 | 5.86× |
| `k16_equal` | **29.91%** | 1.380 | **−45.4%** | 0.66 | 5.14× |
| `k16_invvol` | 29.61% | 1.379 | −45.5% | 0.65 | 5.14× |
| `k24_equal` | 28.88% | 1.358 | −40.7% | 0.71 | **4.43×** |
| `k24_invvol` | 28.27% | 1.345 | −41.3% | 0.68 | 4.43× |

_`--study fixed`: every rule held continuously across the blind window. **In-sample
by construction and not quotable as a blind row** — picking a line out of this
table is picking with knowledge of the window it trades. It exists because the
walk-forward restarts each fold with an empty book, which is the one state a
buffer has nothing to hold on to, so ten annual restarts understate what a buffer
does; a continuous run does not._

Widening the cutoff from 8 to 24 cuts name turnover by **36%** — a real, monotone
saving in friction — and costs 0.96 pp of CAGR anyway. **What the buffer saves in
cost it more than loses in stale holdings.** And the response is not even
monotone: `k12` is far the worst rule in the table at 26.52%, `k16` is a hair
above the control on CAGR while carrying the deepest drawdown of the eight
(−45.4%), and `k24` is below it again. A real effect would order itself in the
cutoff; this one does not, which is the signature of noise.

The most likely mechanism for the sign flip against `ml_ranker_v2` is position
size. On a 20-name book a stale holding is 5% of capital; on this 8-name book it
is 12.5%. The same staleness costs 2.5× as much. On top of that the
low-volatility screen is *already* a stability filter, so a name that has fallen
out of the top 8 by momentum *within the calm half* has genuinely deteriorated
rather than merely jittered — there is less noise for the buffer to refuse to
act on, and more signal.

**Even with full hindsight the buffer is a bad trade.** The best single rule over
the whole span is `k16_equal` at 31.90% / 1.475 / **−45.3%** against the
control's `nobuf_equal` at 31.50% / 1.466 / **−35.6%**: 0.40 pp of CAGR bought
with 9.7 more points of drawdown, Calmar 0.70 against 0.88. There is no honest
parameter choice, and no dishonest one either, that makes the buffer worth
holding here.

## Inverse-vol weighting is a clean, small, consistent negative

It was chosen in 0 of 10 folds, and the fixed table says why: it is worse than
equal weight at every one of the four cutoffs on CAGR (−0.33, −0.05, −0.30,
−0.62 pp) and at three of four on Sharpe. Because weighting does not change
which names are picked, turnover is identical within each cutoff pair — so this
is a pure weighting effect with no confound. Tilting an already
volatility-screened book further toward its calmest members subtracts a little
return and buys no risk reduction, because the screen has already taken the risk
out.

---

# STUDY 2 — the four-asset blind blend

## What was tested, and why it is stricter than the published blend

The repo's headline blend, `blend_momlowvol_gold40` (25.24% / 1.77 / −24.6%), is
the champion equity curve at 60% and GOLDBEES at 40%. Two things about it are
weaker than they look: the 40% was **fixed by hand over the whole window**, not
chosen per fold, and the row is a NAV-level combine of two finished curves rather
than a portfolio that was traded.

This study asks the stricter question. GOLDBEES, SILVERBEES and LTGILTBEES are
all on the menu; the mix is chosen **blind, on train Sharpe, before each 12-month
window opens**; and the whole thing is charged through the engine as one book.
Grid: `equity_w ∈ {0.5, 0.6, 0.7}` crossed with six defensive split patterns
(gold, silver, gilt, gold+silver, gold+gilt, thirds), plus pure equity as a
nineteenth combo so the walk-forward can reject the overlay outright — which is
the point of running it. The equity sleeve is frozen at Study 1's answer,
`nobuf_equal`, since blind selection rejected both upgrades.

SILVERBEES did not trade before 2022-03-07 and LTGILTBEES before 2019-11-28, so
for roughly half the blind window a pattern naming them is a pattern with a hole
in it. **The hole is filled with gold**, never cash: cash would have handed every
pattern a free defensive discount in exactly the years (2018, 2020) that punished
equity, and pro-rata scaling would have quietly turned `thirds` into
`gold_silver` and then into `gold` — three strategies wearing one label. Filling
with gold makes every pattern *identical* to gold-only until its asset exists, so
a silver or gilt row can only diverge by trading the real thing. Ties break
toward gold for the same reason, so the fold table never reports a silver choice
in a window that traded no silver. Both properties are asserted in the tests.

## The per-fold choices: blind selection ramps into gold and almost never leaves it

| Fold | Window | Chosen | Defensive weight | OOS |
|---:|---|---|---:|---:|
| 1 | 2017 | `eq1_none` | 0% | +54.11% |
| 2 | 2018 | `eq1_none` | 0% | −0.97% |
| 3 | 2019 | `eq0.7_gold` | 30% gold | +10.95% |
| 4 | 2020 | `eq0.6_gold` | 40% gold | +32.09% |
| 5 | 2021 | `eq0.6_gold` | 40% gold | +48.13% |
| 6 | 2022 | **`eq0.6_thirds`** | **13.3% each gold / silver / gilt** | +14.10% |
| 7 | 2023 | `eq0.6_gold` | 40% gold | +30.66% |
| 8 | 2024 | `eq0.6_gold` | 40% gold | +32.92% |
| 9 | 2025 | `eq0.6_gold` | 40% gold | +31.83% |
| 10 | 2026 | `eq0.5_gold` | 50% gold | +2.61% |

**Blind selection kept a defensive sleeve in 8 of 10 folds and funded silver or
gilt exactly once.** The defensive weight ramps monotonically — 0%, 0%, 30%,
then 40% for six straight folds, then 50% — which is a genuine finding in itself:
train Sharpe wants steadily *more* gold as the window lengthens, and it converges
on almost exactly the 40% the published blend fixed by hand.

**The one time it funded silver and gilt, it cost money.** Running the identical
study with the menu restricted to gold changes exactly one fold — 2022, where
`gold` returns **+15.95%** against `thirds`' +14.10% — and improves the whole
row from 25.68% / 1.63 to **25.89% / 1.65**. Mean paired difference −0.18 pp over
ten folds, t = −1.00; one loss, no wins. **Widening the defensive menu beyond
gold bought nothing and cost a little.**

## Why silver was rejected even though silver had the higher return

The fixed-mix diagnostic makes the objective's reasoning legible. Silver blends
post *higher* CAGR than gold blends at every equity weight, and lower Sharpe at
every equity weight:

| Blend | CAGR | Sharpe | MaxDD | | Blend | CAGR | Sharpe | MaxDD |
|---|---:|---:|---:|---|---|---:|---:|---:|
| `eq0.5_gold` | 24.30% | 1.731 | −22.0% | | `eq0.6_gold` | 25.60% | **1.712** | −24.5% |
| `eq0.5_silver` | 25.83% | 1.459 | −30.9% | | `eq0.6_silver` | **26.89%** | 1.536 | −27.4% |
| `eq0.5_gilt` | 18.39% | 1.486 | −22.2% | | `eq0.6_gilt` | 20.75% | 1.507 | −24.7% |
| `eq0.5_gold_gilt` | 21.37% | **1.734** | **−20.6%** | | `eq0.6_gold_silver` | 26.29% | 1.641 | −24.5% |
| `eq0.5_thirds` | 22.92% | 1.687 | **−20.6%** | | `eq0.6_thirds` | 24.46% | 1.666 | −23.4% |
| — | | | | | `eq1_none` (pure equity) | **29.84%** | 1.389 | −35.7% |

_`--study blendfixed`: **in-sample by construction, not quotable.** Full 19-row
table in `outputs/wf_champ_blend_fixed/fixed_blends.csv`._

Silver brought the return and not the risk profile, and train Sharpe — the house
objective — correctly declined it. Gilt was simply bad, the worst defensive at
every weight on CAGR and never the best on Sharpe. **The three-asset menu was a
fair test that gold won on the merits**, not a test gold won by default.

## The verdict: walk-forward weighting does not beat the hand-fixed 40%

| | CAGR | **Sharpe** | MaxDD | Calmar |
|---|---:|---:|---:|---:|
| Blind four-asset blend | **25.68%** | 1.63 | −27.0% | 0.95 |
| Blind gold-only blend | **25.89%** | 1.65 | −27.0% | 0.96 |
| *`blend_momlowvol_gold40`, fixed 60/40 by hand* | *25.24%* | ***1.77*** | ***−24.6%*** | ***1.03*** |

On the face of it the blind blend wins on CAGR by 0.44 pp while losing 0.14 of
Sharpe, 2.4 points of drawdown and 0.08 of Calmar. **The CAGR win is entirely
2017.** Year by year the blind blend beats `gold40` in only **3 of 10 calendar
years**, and 2017 alone contributes **+27.76 pp** of the difference:

| Year | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Blind blend − `gold40` (pp) | **+27.76** | +1.06 | −3.38 | −2.63 | +1.59 | −1.93 | −3.15 | −0.28 | −4.47 | −6.43 |

Drop fold 1 and start both curves at 2018-01-01 and the ranking reverses on
every metric at once:

| From 2018-01-01 | CAGR | Sharpe | MaxDD | Calmar |
|---|---:|---:|---:|---:|
| Blind four-asset blend | 22.72% | 1.47 | −27.0% | 0.84 |
| Blind gold-only blend | 22.95% | 1.49 | −27.0% | 0.85 |
| *`blend_momlowvol_gold40`* | ***25.06%*** | ***1.70*** | ***−24.6%*** | ***1.02*** |

And 2017 is not even the thing this study is testing. Two differences both
happen to favour the blind blend in that one year, and neither is "choosing the
mix per fold beats fixing it": the blind blend's equity sleeve is **frozen at
top-8** where the published blend's component held top-25 in 2017 (+54.11%
against +44.39%), and blind selection happened to decline the defensive sleeve
entirely in the single best equity year of the decade. **Strip the year that
neither mechanism was on trial in, and choosing the mix blind is worse than
fixing it at 60/40 by hand, on all four metrics.**

## The one thing that does survive: the blend is not fitted

Both blind blends **beat their own hindsight reference**, which is unusual and
worth recording. The best single mix over the whole span is `eq0.6_gold` at
24.42% / 1.696 / −24.5%; walked forward blind the same machinery returns 25.68%
and 25.89%. A negative honesty gap — blind beating hindsight — is the signature
of an effect that is not fitted to its window, the same signature `stage2`
showed in the swing study. The equity sleeve's gap is small and positive as
expected (blind 30.83% against its own hindsight 31.50%, −0.67 pp), and the
buffer search's is the largest here at −2.23 pp (29.67% blind against 31.90%
hindsight) — which is another way of saying the buffer only ever looked good
with hindsight.

---

## No new champion emerges, and the reason is worth stating plainly

Neither study produced a row that should be promoted.

**Study 1 produced no upgrade** — both were rejected 8/10 and 10/10, and the two
folds that took one lost in both.

**Study 2 did not beat the incumbent blend** — `blend_momlowvol_gold40` keeps the
better Sharpe, drawdown and Calmar, and its CAGR deficit is one year of a
comparison neither mechanism was on trial in.

The one row that looks like a promotion is the **no-upgrade control at 30.83% /
1.48 / −38.5%**, which beats the published `wf_mom_lowvol` on CAGR by 1.94 pp
and on Sharpe by 0.04. **It should not be quoted as a new champion**, for a
reason the master table's own posture vocabulary already names: `top_n=8` was
frozen here *because it was the modal winner of the published study's per-fold
search*. That is a parameter pinned with hindsight, not chosen blind. What the
row actually measures is the cost of the width search — pinning the width bought
+1.94 pp of CAGR and +2.9 points of drawdown, for Calmar 0.80 against 0.81, a
**wash on a risk-adjusted basis**. It belongs in the table as a PINNED row
alongside `wf_mom_lowvol`, not above it.

Since no new champion emerged, `plot_report` was not run: the condition for
producing a chart pack with all three benchmarks was not met.

## What this study is evidence for

1. **The `ml_ranker_v2` buffer result does not generalise to a narrow screened
   book.** It helped a 20-name unscreened 12-1 book (24.75% → 25.35% blind); it
   hurts an 8-name low-volatility book (30.83% → 29.67% blind). Position size and
   the screen's own stabilising effect are the two mechanisms that plausibly
   flip the sign, and both point the same way.
2. **Turnover reduction is not a proxy for return.** The buffer delivered a real
   36% cut in name turnover at `k24` and lost CAGR doing it. Cost saving is worth
   having only when the names refused were going to be re-picked anyway, and
   inside a volatility screen they are not.
3. **Gold's 40% weight in the published blend was not luck.** Told nothing about
   the future and offered three defensive assets and six ways to split them,
   train Sharpe converged on 40% gold in six consecutive folds and funded
   anything else exactly once, losing when it did.
4. **Choosing an allocation per fold is not free.** The stricter, blind,
   genuinely-traded blend lands *below* the hand-fixed 60/40 on every
   risk-adjusted metric once the one unrepresentative year is removed. Adaptivity
   bought variance, not edge.

## Reproducing

```bash
cd backtest

# STUDY 1 -- the buffer and inverse-vol weighting
python3 studies/wf_champion_upgrades.py --study buffer --out outputs/wf_champ_buffer
python3 studies/wf_champion_upgrades.py --study buffer \
        --grid "exit_rank=8;weighting=equal" --out outputs/wf_champ_buffer_control
python3 studies/wf_champion_upgrades.py --study fixed  --out outputs/wf_champ_buffer_fixed

# STUDY 2 -- the four-asset blend, on Study 1's answer for the equity sleeve
python3 studies/wf_champion_upgrades.py --study blend --exit-rank 8 --weighting equal \
        --out outputs/wf_champ_blend
python3 studies/wf_champion_upgrades.py --study blend \
        --grid "equity_w=0.5,0.6,0.7;pattern=gold" --out outputs/wf_champ_blend_goldonly
python3 studies/wf_champion_upgrades.py --study blendfixed --out outputs/wf_champ_blend_fixed

# the control-equivalence and late-start assertions
python3 -m pytest tests/test_wf_champion_upgrades.py -q
```

## Caveats

- **Ten folds is ten observations.** No paired difference in this study clears
  |t| = 2. The strict reading of every rejection here is "the upgrade bought
  nothing", not "the upgrade is proven harmful". What raises confidence above the
  t-statistic alone is that the losses are unanimous in direction (0 wins in 10
  for the buffer, 0 in 10 for the wider defensive menu) and that the fixed-rule
  diagnostics agree with the blind rows.
- **The equity sleeve is frozen, and that freeze uses hindsight.** Stated in full
  above. It makes the two studies clean tests of their own knobs and makes the
  control row unquotable as a blind champion.
- **`blend_momlowvol_gold40` is not a like-for-like comparator.** It blends two
  finished NAV series where this study trades one book, and its equity component
  re-tunes book width per fold where this one does not. The 2018-onward table is
  the closest to like-for-like this study can offer; the two constructions still
  differ.
- **One gold ETF, one silver, one gilt.** No currency hedging and no
  storage/lease drag beyond what each ETF's NAV already carries.
