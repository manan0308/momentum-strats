# Hitpicks Trade Log Validation

- Trade source: `data/hitpicks_og/Hitpicks - Full Trade History.csv`
- Timeline source: `data/hitpicks_og/hitpicks historical index values.csv`
- Constituent weight source: `data/hitpicks_og/Timeline and stocks rebalance.csv`
- Rows: 140 total, 118 stock rows, 22 liquid/cash-proxy rows
- Scoreable stock rows: 102
- Missing from current universe: UJJIVAN
- Rows matched to timeline constituent weights: 140/140
- `portfolio_weight_pct` uses constituent timeline weights when available; otherwise it falls back to equal-active-position estimate.

## Entry Signal Coverage

- score >= 6: 96/102 = 94.1%
- score >= 7: 90/102 = 88.2%
- score >= 8: 75/102 = 73.5%
- score == 9: 40/102 = 39.2%
- experimental sector top 10: 46/102 = 45.1%
- score >= 7 and experimental sector top 10: 39/102 = 38.2%

## Active Exposure

- Mean active stock positions at entries: 6.83
- Median active stock positions at entries: 7
- Entries with a liquid/cash proxy active: 71.2%
- Mean timeline cash/liquid weight at stock entries: 25.8%
- Median timeline cash/liquid weight at stock entries: 21.4%

## Cash Regime

- `nifty_cash_fraction_pct` is the current model's NIFTY-vs-SMA200 regime, not an observed Hitpicks weight.
- `timeline_cash_weight_pct` comes from the supplied constituent/weight timeline.
- `estimated_cash_proxy_weight_pct` is retained only as a rough fallback from active liquid rows.

## Top Actual Buy Sectors

- NBFC: 13
- Capgoods: 10
- Banks: 9
- Chemicals: 7
- Power: 7
- FMCG: 6
- Energy: 5
- AutoAnc: 5
- Pharma: 4
- Realty: 4
- Infra: 4
- Defense: 3

## Score >= 8 But Outside Experimental Top 10 Sector

- 2021-09-01 TDPOWERSYS: score 9, sector rank 14
- 2021-09-06 LT: score 8, sector rank 11
- 2021-09-16 JTEKTINDIA: score 8, sector rank 13
- 2021-10-01 CANFINHOME: score 9, sector rank 19
- 2021-11-15 HINDPETRO: score 9, sector rank 22
- 2022-01-03 GUFICBIO: score 9, sector rank 18
- 2022-03-10 HINDOILEXP: score 9, sector rank 15
- 2022-03-17 ITC: score 9, sector rank 15
- 2022-04-04 DELTACORP: score 9, sector rank 14
- 2022-05-04 TIMETECHNO: score 8, sector rank 16
- 2022-09-06 TATACONSUM: score 8, sector rank 11
- 2022-09-14 ABCAPITAL: score 9, sector rank 13
- 2022-11-17 EXIDEIND: score 9, sector rank 11
- 2023-04-05 GPPL: score 9, sector rank 20
- 2023-05-04 NTPC: score 8, sector rank 12
- 2023-05-08 LTF: score 8, sector rank 15
- 2023-07-06 UNIONBANK: score 8, sector rank 20
- 2023-08-02 FINPIPE: score 8, sector rank 13
- 2023-08-21 EIHOTEL: score 8, sector rank 27
- 2023-10-03 LICHSGFIN: score 9, sector rank 15
