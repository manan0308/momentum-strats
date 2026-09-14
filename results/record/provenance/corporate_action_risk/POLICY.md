# Corporate-action and delisting uncertainty policy

This ledger is an **exclusion ledger, not an adjustment ledger**. No price,
corporate-action factor, settlement value or delisting recovery is invented.

## Policy

- The six manually reviewed but unresolved events are quarantined by default
  from the event session through 252 exchange sessions. This prevents the
  unexplained scale step contaminating the longest standard momentum lookback.
- The broader pre-2010 residual >40% population is flagged but not excluded by
  default. It contains genuine crashes and low-price limit moves as well as
  possible missed actions; treating all of them as actions would erase real
  losses. It is available for a conservative sensitivity run.
- Every block begins on the event date. Earlier history is never removed by a
  future event.
- The event session's close is when the risk becomes known. New entries are
  blocked on that date; a position already held is liquidated on the next
  executable session (event mode at the open, close-executed portfolio mode at
  that session's close). Missing bars keep the exit pending and never create a
  stale-price sale.
- A held security that stops printing is governed separately by the engine's
  bounded stale-price rule: after five missing market sessions its value is
  written down to the configured recovery (zero by default). A missing bar is
  never treated as a sale at the last quote.
- Exchange delisting/suspension records before 2002 are incomplete. The engine
  therefore does not claim to know which missing histories are delistings, and
  never fabricates a cash settlement.

## Ledger summary

| risk_class                  | enforced_by_default   |   events |
|:----------------------------|:----------------------|---------:|
| pre2010_residual_large_move | False                 |     3113 |
| refused_official            | True                  |        3 |
| unverified_candidate        | True                  |        3 |

Source: `data/db/all_market_ca_risk_events.csv`, built deterministically from
`all_market_ca_fixes_refused.csv`, `all_market_ca_unverified.csv`,
`_residual_moves_1994_2026.csv`, the entity ledger and the canonical exchange
calendar.
