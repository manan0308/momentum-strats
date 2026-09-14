# OMD ranking chains on the PIT Nifty 500 — chain-forecast scoring vs raw momentum

_Halperin, "OMD-Portfolio", arXiv 2607.27461, §2.1 and §3.1, long-only sleeve only.
Driver: [`backtest/wf_omd_chains.py`](../../backtest/wf_omd_chains.py). Pins:
[`backtest/tests/test_wf_omd_chains.py`](../../backtest/tests/test_wf_omd_chains.py) (17 tests).
Runs: `backtest/outputs/wf_omd_chains/`. Added 2026-08-03._

> **Evidence-generation note.** This report is post-dated relative to the 2026-08-01
> master snapshot, and its 28.89% `mom_lowvol` comparator is the retained unpatched
> legacy result. It is not a corrected entity-aware engine-v2 publication.

**Verdict in one line.** The paper's mechanism is real on our panel and its direction
is right — the volatility chain is the leg that carries the risk-adjusted value —
but the portfolio it builds is a **worse-executed version of a book we already own**.
The best blind chain row is **19.49% / 1.34 / −28.8%**, which beats naive 12-1
momentum on Sharpe and drawdown but loses 9.4 points of CAGR to `mom_lowvol`
(**28.89% / 1.44 / −35.6%**) and does not reach its Sharpe. Nothing here improves on
`mom_lowvol`. The one genuinely new fact is the diagnostic: **Halperin's asymmetry
does not hold in India in the form he states it.**

---

## 0. What was tested, and the one deviation that shapes the reading

The construction, straight from the paper: rank the eligible names each month by
trailing mean return over `tau_R` into deciles `c_R` (1 = best) and by trailing
realized volatility over `tau_V` into deciles `c_V` (1 = calmest); estimate two
10×10 plug-in transition matrices `P_R`, `P_V` (Laplace pseudocount) on an
expanding window ending at the fold's train boundary; read each name's
forward-rank forecast `pi_R = P(next return decile ∈ {1,2} | c_R)` and
`pi_V = P(next vol decile ∈ {1,2} | c_V)`; and score
`S = (1 − lambda) pi_R + lambda pi_V`. Equal weight the top `top_n`.

Grid: `lambda ∈ {0, 0.25, 0.5, 0.75, 1.0} × top_n ∈ {8, 15, 30} × tau_R ∈ {126, 252}
× tau_V ∈ {63, 126}` = 60 cells, plus the paper's regime switch
(`lambda = 0` when the trailing 63-session NIFTY 500 return is positive, else 0.75)
as its own 12-cell family. Standard protocol throughout: PIT Nifty-500 with
delisted names kept, expanding train from 2014-01-01, ten 12-month blind folds
2017-01-02 → 2026-07-24, Groww itemised costs + 5 bps slippage, selection by
train Sharpe.

**Not ported**, and this is why the paper's S&P 500 numbers cannot be set beside
these rows: the market-neutral long-short sleeve and the state-dependent theta that
blends it in; the covariate conditioning of Eq. (10); the distance matrix and
everything read from it; and the paper's 5 bps cost assumption.

### The tie problem, and why `lambda = 0` is a control rather than a treatment

`pi_R` depends on the return decile alone and `pi_V` on the vol decile alone, so
`S` takes at most 100 distinct values across ~450 names. **Every name in the same
`(c_R, c_V)` cell scores identically** — roughly 45 names tie for the top slot, and
"hold the top 8 by S" is not by itself a rule. The paper never meets this because
its Eq. (10) score is conditioned on a covariate state that separates them.

Ties are broken by the brief's rule (higher `pi_R`) and then by the **raw**
trailing mean return, calmest raw vol, and symbol. That is the charitable reading —
it keeps the finest information the chain's own inputs carry — and it has a
consequence that runs through everything below. Because `pi` is strictly decreasing
across the top three deciles on every chain and window measured (§1), the
`lambda = 0` cell reduces to ranking by raw trailing mean return, i.e. **plain
momentum over `tau_R`**. The blind numbers confirm the reduction empirically:
`lambda = 0` returns **19.96% / 0.92 / −53.0%** against the naive 12-1 momentum bar's
**21.10% / 0.92 / −51.6%** — the same Sharpe to two decimals and the same drawdown
shape. The `lambda = 0` column is a control. Whatever the chain contributes has to
come from the vol leg and from the coarsening.

`--tie-break symbol` runs the uncharitable alternative and is reported in §4.

---

## 1. Diagnostics: does Halperin's asymmetry hold in India?

Pooled monthly decile transitions, PIT Nifty-500. `train_only` uses only transitions
completing before the first blind fold (2014-01-31 → 2016-12-30, ~12k
name-transitions); `full_sample` uses all ~66k and is a description of the data
rather than something a book could have known. Under independence the diagonal mass
and argmax accuracy would both be 0.100 and top-2 retention 0.200.

| window | chain | tau | N | diagonal mass | P(stay top-2) | argmax accuracy | entropy prod. |
|---|---|---:|---:|---:|---:|---:|---:|
| train only | **return** | 126 | 12,600 | 0.339 | 0.717 | 0.339 | 0.0067 |
| train only | **return** | 252 | 11,618 | 0.436 | 0.804 | 0.436 | 0.0055 |
| train only | **vol** | 63 | 13,113 | 0.424 | 0.772 | 0.424 | 0.0102 |
| train only | **vol** | 126 | 12,600 | **0.585** | **0.873** | **0.585** | 0.0048 |
| full sample | return | 126 | 66,040 | 0.331 | 0.705 | 0.331 | 0.0016 |
| full sample | return | 252 | 63,839 | 0.430 | 0.800 | 0.430 | 0.0027 |
| full sample | vol | 63 | 66,831 | 0.410 | 0.762 | 0.410 | 0.0038 |
| full sample | vol | 126 | 66,040 | **0.575** | **0.867** | **0.575** | 0.0025 |
| _uniform_ | — | — | — | _0.100_ | _0.200_ | _0.100_ | _0.0000_ |

**The asymmetry holds in direction and fails in magnitude.** At a matched window
(126 sessions) the vol chain is decisively the more persistent of the two: diagonal
mass 0.585 vs 0.339, top-2 retention 0.873 vs 0.717. That is Halperin's ordering and
it reproduces cleanly, in both windows, on a market his study never touched.

But the second half of his claim — that "the return ranking stays close to
unforecastable" — is **false here**. The return chain's one-step argmax accuracy is
0.339 at `tau_R = 126` and 0.436 at 252, against a 0.100 uniform baseline: three to
four times better than chance, and at `tau_R = 252` the return chain (0.436) is
*more* persistent than the vol chain at `tau_V = 63` (0.424). On our panel the return
ranking is emphatically forecastable. Both chains are persistent; vol is simply more
so.

Two caveats worth stating so the table is not over-read. First, most of this
persistence is mechanical: a 252-session trailing statistic sampled monthly shares
about 92% of its window with the previous month's, so a name cannot move far. That
inflates both chains, which is exactly why the comparison that matters is between
chains **at equal tau**, and there the vol chain wins. Second, the entropy production
is tiny everywhere (0.002–0.010 nats against a 2.30-nat scale for the ten classes),
so the ranking's arrow of time is weak — the persistence is nearly reversible
stickiness, not a directional circulation the way the paper's S&P 500 reading
suggests.

### Memory beyond a single step: not found

The paper claims the vol chain "carries memory beyond a single step". Comparing the
empirical k-step top-2 retention against what the fitted one-step matrix predicts by
`P^k` (train-only estimates):

| chain | tau | 1 step (emp/Markov) | 2 steps | 3 steps |
|---|---:|---|---|---|
| return | 126 | 0.717 / 0.714 | 0.599 / 0.588 | 0.492 / 0.500 |
| return | 252 | 0.804 / 0.800 | 0.716 / 0.694 | **0.651 / 0.619** |
| vol | 63 | 0.772 / 0.768 | 0.664 / 0.654 | 0.580 / 0.573 |
| vol | 126 | 0.873 / 0.868 | 0.796 / 0.785 | **0.743 / 0.724** |

Both chains run slightly super-Markov at three steps, and by almost the same margin
(+3.2 pp for return-252, +1.9 pp for vol-126). **The extra memory is not a
vol-specific property on this panel** — it is a mild non-Markovianity both rankings
share, and it is small enough to be a by-product of the overlapping windows.

**Finding, independent of any portfolio result:** on the PIT Nifty 500, the vol
ranking is more persistent than the return ranking at matched horizons, but the
return ranking is far from unforecastable, and the "memory beyond one step" is not
the vol chain's alone.

---

## 2. Blind results

Ten blind folds, 2017-01-02 → 2026-07-24, Groww + 5 bps, selection by train Sharpe.
The hindsight column is the best single cell over the whole span, chosen with the
same objective — the honesty gap.

| Row | Run dir | **CAGR** | **Sharpe** | MaxDD | Calmar | Folds + | Hindsight best (CAGR / Sharpe) |
|---|---|---:|---:|---:|---:|---:|---|
| **`omd_static`, full 60-cell grid** | `wf_omd_chains/static` | **19.49%** | **1.34** | **−28.8%** | 0.68 | 9/10 | 21.93 / 1.44 (λ=1, n=8, τR=252, τV=63) |
| `omd_regime` (paper's λ switch) | `wf_omd_chains/regime` | 19.03% | 0.98 | −42.8% | 0.44 | 6/10 | 22.07 / 1.06 (n=30, τR=252, τV=126) |
| `omd_static`, ties broken by symbol | `wf_omd_chains/static_tiesymbol` | 15.72% | 1.20 | −29.7% | 0.53 | 8/10 | 22.07 / 1.42 |
| — _**BAR: `mom_lowvol`**_ | `wf_mom_lowvol` | _**28.89%**_ | _**1.44**_ | _−35.6%_ | _0.81_ | _9/10_ | _31.50 / 1.47_ |
| — _**BAR: naive 12-1 momentum**_ | `wf_momentum_pit` | _21.10%_ | _0.92_ | _−51.6%_ | _0.41_ | _9/10_ | _28.38 / 1.07_ |

The honesty gap on the chain family is 2.4 points of CAGR and 0.10 of Sharpe —
about the same as `mom_lowvol`'s own gap (2.6 points, 0.03 Sharpe), so the family is
no more overfit than the bar it loses to. The walk-forward is also stable: after
fold 1 it never leaves `top_n = 8, tau_R = 252, tau_V = 63`, and only ever moves
`lambda` between 0.75 and 1.0.

**Against the secondary bar, the chain wins on risk and loses on return.** 19.49% vs
21.10% CAGR, but Sharpe 1.34 vs 0.92 and drawdown −28.8% vs −51.6%. That is a real
improvement in shape — the smallest drawdown of any row in this study — and it is
worth being clear about where it comes from: it is the vol leg, which is the
low-volatility screen, which is a factor this repo already trades.

**Against the primary bar it is not close.** `mom_lowvol` earns 9.4 more points of
CAGR at a higher Sharpe. The chain's only edge over it is drawdown (−28.8% vs
−35.6%), bought at a third of the compounding.

---

## 3. The lambda story: the vol leg is where the value is

Each row below is its own blind walk-forward over the 12 cells at that fixed lambda,
so every lambda gets an honest out-of-sample number rather than a slice of one run.

| lambda | Run dir | CAGR | Sharpe | MaxDD | Folds + | reading |
|---:|---|---:|---:|---:|---:|---|
| 0.00 | `lambda_0` | 19.96% | 0.92 | −53.0% | 7/10 | pure return leg = **plain momentum** (control) |
| 0.25 | `lambda_0.25` | **23.81%** | 1.17 | −41.3% | 9/10 | best CAGR of the ladder |
| 0.50 | `lambda_0.5` | 18.62% | 1.14 | −38.6% | 8/10 | |
| 0.75 | `lambda_0.75` | 14.94% | 1.13 | −36.3% | 8/10 | |
| 1.00 | `lambda_1.0` | 19.56% | **1.36** | **−28.8%** | 9/10 | pure vol leg; best Sharpe and drawdown |

**The paper's claim about lambda is confirmed, on risk-adjusted terms.** Moving
weight from the return leg to the vol leg takes Sharpe from 0.92 to 1.36 and cuts the
drawdown almost in half, monotonically in the risk metrics. The full-grid run
independently reaches the same place: it selects `lambda ∈ {0.75, 1.0}` in all ten
folds and never once picks 0, 0.25 or 0.5 blind. If you are ranking by Sharpe — which
the protocol does — the vol forecast is unambiguously the leg that pays.

CAGR is not monotone in lambda (it dips at 0.75 and recovers at 1.0), and the
23.81% at `lambda = 0.25` is the ladder's return peak. But that cell carries a −41.3%
drawdown and Sharpe 1.17, and it is not what train-Sharpe selection would ever have
chosen; treating it as the answer would be picking the argmax on the blind window.

The honest gloss: **`lambda = 1` is a decile-tight low-volatility screen with
momentum ranking inside it**, because the tie-break inside the calmest decile is the
raw trailing return. That is `mom_lowvol`'s hypothesis with a 10% screen instead of a
50% one — and `mom_lowvol` runs it better, at 28.89% / 1.44. The chain machinery
rediscovers the low-vol effect and then spends the discovery on a needlessly
concentrated screen.

---

## 4. Regime lambda vs static lambda: static wins, as the house law predicts

| | CAGR | Sharpe | MaxDD | Folds + |
|---|---:|---:|---:|---:|
| `omd_static` (lambda fixed per fold) | **19.49%** | **1.34** | **−28.8%** | **9/10** |
| `omd_regime` (lambda = 0 up / 0.75 down) | 19.03% | 0.98 | −42.8% | 6/10 |

**Static wins, and not narrowly.** Same CAGR to half a point, but the regime switch
costs 0.36 of Sharpe, 14 points of drawdown, and three winning folds out of ten. Its
fold path is violent where the static path is not: +60.6%, −19.1%, −2.3% in the first
three folds, then +96.4% in 2021 and −14.1% in 2022. This is the repo's regime-timing
law holding again — the timing rule adds variance, not return.

The mechanism is visible. Flipping to `lambda = 0` in a rising market means dropping
the vol screen exactly when the screen is cheap to hold, and flipping to 0.75 after a
63-session drawdown means putting it on after the damage. The switch is
*backwards* relative to what the lambda ladder in §3 says: the vol leg is the better
leg in general, so a rule that turns it off most of the time inherits the return
leg's risk profile (Sharpe 0.98 against the pure-return leg's 0.92) while adding
switching turnover on top.

## 4b. How much of the result is the chain, and how much the raw ranks?

Breaking ties by symbol instead of by the raw statistic — so that nothing survives
the decile coarsening — costs **3.8 points of CAGR and 0.14 of Sharpe**
(15.72% / 1.20 vs 19.49% / 1.34). The chain's own coarse output is materially
weaker than the continuous ranks it coarsens. Discretising 450 names into ten
buckets throws away information that the book was using, which is a straightforward
argument against the whole rank-chain representation as a *selection* device,
whatever its merits as a description of market dynamics.

---

## 5. Cost sensitivity: costs are not what separates these books

The paper assumes 5 bps round-trip; the house model is Groww itemised brokerage plus
5 bps slippage, roughly 39 bps a round trip. Re-running both books at a flat 2.5 bps
a side (≈ 5 bps round trip, the paper's assumption):

| | Groww + 5 bps (house) | flat 2.5 bps (paper-like) | cost drag |
|---|---:|---:|---:|
| `omd_static` | 19.49% / 1.34 / −28.8% | 21.92% / 1.49 / −27.3% | **2.43 pp** |
| `mom_lowvol` | 28.89% / 1.44 / −35.6% | 31.67% / 1.55 / −35.5% | **2.78 pp** |

Both books pay about the same for costs, and `mom_lowvol` actually pays slightly
more. **The gap between them is 9.4 points at house costs and 9.8 points at the
paper's** — it is not a turnover artifact, and adopting the paper's cost assumption
would widen the gap rather than rescue the chain book. This is the useful form of the note: the paper's 5 bps flatters its
own absolute numbers by roughly 2.5 points of CAGR a year on a monthly-rebalanced
book of this width, but it does not change any ranking here.

---

## 6. Verdict

**Does chain-forecast scoring beat raw momentum ranking on identical books?** On
risk-adjusted terms, yes — clearly. 19.49% / 1.34 / −28.8% against naive 12-1
momentum's 21.10% / 0.92 / −51.6%: 0.42 more Sharpe and 23 fewer points of drawdown
for 1.6 points of CAGR. But the win is not the *chain*; it is the *vol leg*. The
`lambda = 0` cell, which is the chain applied to returns alone, reproduces plain
momentum's Sharpe (0.92) and drawdown (−53.0%) almost exactly. Forecasting the
return ranking through a transition matrix buys nothing over ranking on the
statistic directly, and §4b shows the coarsening actively costs 3.8 points of CAGR
when it is not backstopped by the raw ranks.

**Does anything here improve on `mom_lowvol`?** No. The best blind chain row loses
9.4 points of CAGR and 0.10 of Sharpe to it, at every cost level tested, and the only
metric it wins is drawdown. `mom_lowvol` remains the best honest equity row in the
repo and this study does not disturb it.

**What is worth keeping.** The diagnostic, not the portfolio. Halperin's central
empirical claim — that the volatility ranking is predictable while the return ranking
is not — is **half true in India**: the vol chain is reliably the more persistent at
matched horizons, but our return chain forecasts its own next decile at three to four
times chance, nowhere near the "unforecastable" his S&P 500 reading reports. Anyone
building on the OMD framework here should not assume the return chain is noise. And
the portfolio consequence of the true half — favour the calm names — is a factor
this repo already trades, better, with a simpler rule.

---

## Reproduce

```bash
cd backtest
python3 -m pytest tests/test_wf_omd_chains.py -q                                  # 17 pins
python3 wf_omd_chains.py --diagnostics --out outputs/wf_omd_chains/diagnostics    # ~10s
python3 wf_omd_chains.py --family omd_static --out outputs/wf_omd_chains/static   # ~5m
python3 wf_omd_chains.py --family omd_regime --out outputs/wf_omd_chains/regime
python3 wf_omd_chains.py --family omd_static --tie-break symbol \
    --out outputs/wf_omd_chains/static_tiesymbol
for L in 0 0.25 0.5 0.75 1.0; do
  python3 wf_omd_chains.py --family omd_static \
      --grid "lam=$L;top_n=8,15,30;tau_r=126,252;tau_v=63,126" \
      --out "outputs/wf_omd_chains/lambda_$L"
done
python3 wf_omd_chains.py --family omd_static --cost-model flat --cost-bps 2.5 \
    --slippage-bps 0 --no-full-reference --out outputs/wf_omd_chains/static_papercost
```

## Deviations from the paper, collected

1. **Long-only only.** No market-neutral long-short sleeve, no state-dependent theta
   blending the two. Every row on this leaderboard is a fully-invested long book.
2. **Unconditioned chains.** `P_ab`, not the covariate-conditioned `P_ab(x)` of
   Eq. (10). This is the paper's own §2.1 object, and it is what forces the tie rule.
3. **Tie-break by raw statistic** (§0). The single most consequential choice in the
   port; §4b quantifies it.
4. **No distance matrix**, so no residual-distance diversification of the long
   sleeve and no transfer-entropy hub overlay.
5. **House costs** (Groww + 5 bps) rather than the paper's 5 bps; §5 reports both.
6. **Refit per fold** rather than per 12 months of calendar — identical on this fold
   layout, since the folds are 12 months.
7. **Chain sample floor.** PIT Nifty-500 membership begins 2014-01-31, so the first
   fold's matrices pool ~12k name-transitions from 2014–2016 regardless of how much
   price history is loaded. Loading a longer warm-up does not deepen the estimate.
