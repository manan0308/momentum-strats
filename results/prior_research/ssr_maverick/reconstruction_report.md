# SSR Maverick Momentum Behavioral Clone

## Evidence contract

- Label source: `/Users/mananagarwal/Downloads/SSRSFAM_0001_Timeline.xlsx`
- Portfolio size: 30, approximately equal weighted.
- Signal timestamp: last completed NSE session before each holdings effective date.
- Public disclosure: proprietary modification of Sharpe ranking, one lookback period,
  basic trend-following filters, reviewed Thursday for Friday action.
- Candidate universe: point-in-time Nifty Total Market membership with official
  semiannual and interim corporate-action replacements.

## Best observed rule

- Score: `return_vol050` over `252` trading days
- Trend gate: `sma200`
- Eligibility gate: `all`
- Entry rank ceiling: `20`
- Incumbent hold rank ceiling: `240`
- Minimum protected holding period: `4` weekly reviews
- Mean one-step overlap: `27.88` of 30
- Mean recursive overlap: `15.14` of 30
- Addition F1: `0.243`
- Exit F1: `0.355`
- Turnover MAE: `1.73` names per rebalance
- 2025 train overlap: `27.54` of 30
- 2026 test overlap: `28.21` of 30

## Interpretation

This is the closest reproducible behavioral specification in the tested family. It
must not be described as the manager's exact proprietary formula unless every weekly
selection is reproduced. Residual differences can arise from the undisclosed Sharpe
modification, exact historical Nifty 750 membership, adjusted-price/vendor differences,
corporate actions, liquidity gates, and ranking tie-breaks.

## Files

- `model_leaderboard.csv`: all tested parameter combinations.
- `best_model_weekly_fidelity.csv`: actual versus reconstructed weekly changes.
- `best_model.json`: machine-readable production configuration.
- `feature_panel.parquet`: point-in-time candidate features and labels.
- `actual_holdings.csv`: parsed source holdings.
