# prior_research/

Curated results carried over from the source projects during consolidation. They are kept
because they are **not reproducible from this repo's code alone** — the drivers, caches or input
universes stayed behind in the original projects.

**No blind protocol applies to anything in here.** Nothing in this folder appears in
[`../record/MASTER_TABLE_ALL_STRATEGIES.md`](../record/MASTER_TABLE_ALL_STRATEGIES.md) as a strategy row, and
none of it should be quoted as a forward-looking number. It is evidence about *what was already
tried*, which is worth keeping so nobody tries it again by accident.

| Folder | What it holds |
|---|---|
| `exit_rules/` | The 18 exit policies, head to head on identical trades. Four CSVs: the daily and weekly rule matrices and the two event-sequence summaries. |
| `ssr_maverick/` | A behavioural-clone reconstruction of a third-party product from its disclosed holdings — evidence contract, best observed rule, and a deep reconstruction write-up. |
| `adaptive_momentum/` | Weekly adaptive scanner selection, with a 2026 out-of-sample comparison. |
| `meta_intelligence/` | A walk-forward meta-model over pole-base / prebreak trade plans, each test quarter scored using only prior trades. |
| `portfolio_sims/` | Seven multi-engine daily portfolio simulations (Dhan ₹1500cr and Yahoo top-50 universes), each with its own `report.md`. |
| `swing_methods/` | Raw cache output from the swing-method benchmark (23 MB). |
| `universes/` | The universe and scanner-inventory CSVs the studies drew on. |

## The one finding here worth carrying forward

`exit_rules/` produced the clearest verdict anywhere in the repo, and unlike most of this folder
it is a comparison on **identical trades**, so the confound is small. Slower exits earn far more
per trade and win less often:

- `w_20ema_cross_40ema` — **+44.2% average return over 3,989 trades**, at a 28.0% win rate
- `prev_week_low_stop` — the tightest and most intuitive trail — **+0.86% over 9,745 trades**

The intuition that a tight trail protects gains is, on this evidence, backwards: it converts a
small number of large winners into a large number of small ones. `../../results/record/provenance/GUIDE.md` and
`../../scanners/README.md` both cite this.

## Two caveats on reading the rest

**`adaptive_momentum/`** reports a best 2026 model at 1.92 Sharpe. Its own verdict line refuses
to promote it: *"No validated upgrade yet: the model selected only from 2025 did not beat the
simple 252-day Sharpe baseline in untouched 2026."* The 1.92 is the post-hoc candidate; the
model actually selected from training was `low_risk_persistent_momentum`, at 1.47.

**`portfolio_sims/`** are intraday-timestamped multi-engine simulations on universes this repo
does not carry. The 2026 out-of-sample run returned **−9.20%** at a 38.14% win rate over 97
executed trades — a small sample, on a universe definition that no longer exists here.
