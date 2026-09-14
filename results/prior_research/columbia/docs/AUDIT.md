# Adversarial Audit: Columbia Momentum

_Method: code inspection of every module in the stack plus direct computation on the
merged panel (`_panel_cache_merged.pkl`, 4092×1038), the membership ledger, and every
`*_grid.csv` / `*_oos2026.csv` result file. No project file was modified other than this
report._

## Verdict up front

No lookahead bug and no survivorship leak that inflates the headline numbers. The engines
are one-day-shifted correctly and index exits are handled with a charged, redistributed
sale. The real distortion is **framing, not fabrication**: the flattering Sharpes come from
`rf=0` on low-vol books and from promoting the best of ~300+ correlated configs. The
equal-weight momentum books survive an honest re-scoring; the vol-scaled "high-Sharpe"
books and the DMN gross-Sharpe headline do not.

---

## CRITICAL

None. I specifically hunted for (a) a lookahead in the trickier modules and (b) a
delisted position silently evaporating with no loss booked, the lead's stated top
worry, and neither exists in a form that moves the reported numbers. See M3.

---

## MATERIAL

### M1: `rf=0` inflates every vol-scaled / low-vol Sharpe (Indian cash rf ≈ 6.5%)
`backtest.py:66`, `sharpe = sqrt(252)*mean/std`, no risk-free deduction anywhere.
Excess-of-cash Sharpe = reported − rf/AnnVol. Recomputed on the actual result grids:

| Book (net) | Reported Sharpe | AnnVol | rf/vol | **Excess Sharpe** |
|---|---|---|---|---|
| #1 mom_lowvol Q **equal-weight** | 1.43 | 17.5% | 0.37 | **1.06** |
| #3 csmom top-50 Q EW | 1.09 | ~19% | 0.34 | **~0.75** |
| #2 mom_lowvol M **vol-scaled** | 1.52 | 7.9% | 0.82 | **0.70** |
| #6 52-wk-high M vol-scaled | 1.26 | 7.2% | 0.90 | **0.36** |
| NIFTY500 TRI benchmark | 0.92 | 16% | 0.41 | **0.51** |

The equal-weight books (#1, #3) run at market-like vol and barely move, they still beat
the index on an excess basis. The **vol-scaled books are the misleading ones**: #2 drops
from "highest Sharpe tested (1.52)" to 0.70 (barely above the index 0.51), and **#6 falls
*below* the index (0.36 vs 0.51)**. Directional impact: the claim "#2 is the highest-Sharpe
strategy" does not survive; reframe it as a low-return drawdown damper, not a Sharpe king.

### M2: DMN gross Sharpe 1.83 is a pure `rf=0` artifact
Per the ML tier in `FINAL_REPORT.md` §4, the DMN book runs at ~1% realized vol, so rf/vol ≈ 6.8 and the
excess-of-cash Sharpe is deeply negative *before costs*. The "levered to 16% vol ⇒ ~29%
CAGR-equivalent" claim (same section) ignores that levering a 1%-vol book 16× finances
~15× notional at 6.5%, which erases the gross edge. The report is already honest that DMN is
net-negative after transaction costs; this adds that even the *gross* Sharpe headline is not
economically real. Keep DMN strictly research-tier; drop the CAGR-equivalent framing.

### M3: Survivorship / delisting: investigated, found BENIGN (numbers NOT inflated here)
This was the lead's #1 fear. Quantified with real names:
- Membership ledger: 807 exits, but only **4 tagged `delisting_or_suspension`**; the rest are
  index-reconstitution (`semi_annual_review` 616) or clean corporate actions
  (demerger/merger 83, checkpoint 38, replacement 17, …).
- Traced all 4 suspension names around their exit date, **all exit at continuous, real
  prices**: ALLCARGO (last ret −0.7/0.0/+1.2%, later re-entered), ISEC (acquired, +1.7% into
  exit at ₹896), SUPPETRO (clean exit at ₹921, one day before exit_date), VEDL (−1.9%, later
  re-entered). None is a frozen-then-crash.
- Panel-wide, only **2 symbols** have prices ending before their last membership day: GSPL
  and PEL, both alive, just github-data-ended (staleness, not loss).
- Mechanism check: the invested engine (`run_variants.py:88` → `to_long_only_invested`,
  `rebalance.py:71-78`) **re-applies membership daily** and row-renormalizes, so a name
  leaving the index is sold and its weight redistributed to survivors with turnover charged
  (`run_variants.py:95`). A departing name cannot silently keep dead weight.

Conclusion: state confidently to the user that the survivorship/delisting concern is
empirically unfounded in this dataset.

### M4: Selection / multiple-testing inflation on the promoted configs
~318 configs enumerable across the grids (true count higher with monthly/OOS variants).
Pooled **net-Sharpe distribution: median 1.11, p90 1.52, p95 1.62, max 1.99, std 0.37.**
The analytic estimation SE of a 12-year Sharpe (S≈1.3) is `sqrt((1+0.5·S²)/12) ≈ 0.39`
**essentially equal to the entire cross-config dispersion**, i.e. the ranking is
noise-dominated and the winner is upward-biased. The promoted books sit at p90–p95.

Highest selection risk: the **SMA20 index-regime overlay** (`final_stack.py`;
`dma_ladder_grid` tops at Sharpe 1.99 with short whippy L=10/20 MAs). Its benefit rests on
~2 drawdown events (2020, 2025-26) and the MA length was chosen from 10 variants, classic
"regime filter fit to two crashes." Good judgment that FINAL_REPORT headlined the EW book
(1.43), not the 1.99 dma config.

**Mitigant (important):** split-half Sharpes are **stable** for the promoted momentum books,
which is real evidence of a genuine edge (not a single-window fit):
`mom_lowvol_Q` H1 1.57 / H2 1.37 · `controlled fresh_top20` H1 1.56 / H2 1.47 ·
`csmom top50` H1 0.95 / H2 1.19. Recommended selection haircut: **−0.2 to −0.35 Sharpe**,
landing forward-expected (rf=0) Sharpe ~1.05–1.2 for the EW books.

---

## MINOR

### m1: Asymmetric bad-return filter (and it cuts *against* the strategies)
`data_layer.py:40,171` nulls returns > +300% but has **no negative floor**. Result:
152 daily returns < −50% survive, **7 on member-days**, TATACOFFEE −89.8%, CORPBANK −80.9%,
HDFC −79.4%, etc., almost all unadjusted split/bonus artifacts. A held name eating a phantom
−80–90% *understates* book returns, so this bug makes results slightly pessimistic, not
inflated. (45 returns of +200%…+300% also survive the positive side.) Fix for hygiene; it
does not threaten the headline.

### m2: Cross-engine "AnnTurnover" is not apples-to-apples
Vol-scaled books report `mean|ΔP|` over active names (`run_variants.py:122`); invested books
report `sum|Δw|` (`run_variants.py:130`). Each is costed correctly within its own engine, but
the league table places 2.9× (EW) beside 7.5× (vol-scaled) as if comparable. Net returns are
fine; only the turnover column misleads.

### m3: 6-month OOS annualization amplifies noise; promoted quarterly books were flat OOS
The one genuine OOS window (H1 2026) shows `mom_lowvol_Q_ew` net at −1.5% / Sharpe 0.03 and
`mom_lowvol_Q_vol` net −5.2% / Sharpe −0.47. Weekly variants did better (+10–14% ann.). The
report is honest this was a whipsaw half-year, but the single true OOS neither confirms nor
rejects the quarterly headline, too short.

### m4: Stale github-fallback current members held at frozen 0%
GSPL/PEL freeze at their github end date while still index members; the invested engine holds
them as dead 0%-return weight (doesn't renormalize up), mildly *understating* the tail.
Immaterial (2 names).

---

## Lookahead spot-checks: all PASS
- `sector_overlay.align_ranks_to_panel:119`, `reindex(method='ffill')`, no backfill; ranks
  computed on benchmark calendar ≤ t.
- `controlled_momentum._weekly_rsi:169-179`, weekly bars labelled at future week-end dates,
  so ffill can never reach the open week. No leak.
- `controlled_momentum:247-248`, cross-sectional ranks/percentiles are per-day among members,
  info-through-t.
- `boost.apply_regime:106` / `dma_ladder.apply_index_filter:105`, index MA state is
  close_t vs MA_t, then shifted one day before meeting returns.
- DMN walk-forward signal starts exactly 2019-01-01 (no pre-2019 leakage), values in [−1,1],
  mean +0.07 (net-long, matches the 58.5%-long claim).
- CAGR uses trading-day `years = n/252` consistently across all metrics.

---

## BOTTOM LINE

**Survives at face value:** the equal-weight concentrated momentum books
**#1 mom_lowvol Q EW (26.5% CAGR net, Sharpe 1.43 → ~1.06 excess-of-cash)** and
**#3 csmom top-50 Q EW (23.6%, 1.09 → ~0.75 excess)**. Both beat the index on an honest
excess basis, are split-half stable, run at market-like risk, and use correct
membership/cost/lookahead mechanics. The csmom↔MOM50 0.92 correlation validating the engine
is legitimate. After a ~0.2–0.35 Sharpe selection haircut and acknowledging 2014-26 was a
bull market, forward-realistic figures are **~20–23% CAGR, Sharpe ~1.0–1.1**, a genuine,
index-beating momentum edge.

**Needs a haircut / reframing:** (1) every **vol-scaled Sharpe is rf-flattered**, #2's 1.52
is really ~0.70 excess and #6's 1.26 is ~0.36 (below the index); present these as low-drawdown
dampers, not Sharpe leaders. (2) The **DMN gross Sharpe 1.83 is not economically real** at 1%
vol and is net-negative after costs, research tier only, drop the "29% CAGR-equivalent" line.
(3) The **SMA20 regime overlay and any dma_ladder ~1.9 Sharpe** are the most overfit
(best-of-10 MAs fit to two crashes), do not headline them.

**Clean and stateable with confidence:** no lookahead in any module checked, no survivorship
leak (delistings exit at real prices), correct one-day shifting everywhere, and the single
data-filter asymmetry that exists makes results *pessimistic*, not optimistic. The stack is
honestly built; the overstatement is confined to how the low-vol Sharpes and the DMN are
narrated.
