# Canonical adjusted-price generation

Published generation: `20260812T115652.406683Z-cc4c723088b1`

Generation manifest SHA-256:
`20fad9f7322a63a7fa3dda212eb2486ba2e22282546b22d632f4bd8aecb236cf`.
The adjusted price bytes are unchanged from the 2026-08-10 generation; this
generation additionally binds the 76,529-row sector asset, corporate-action risk
ledger and canonical equity-session calendar into one immutable inventory. It is
the current data input. The G15 clean matrix is now the current strategy comparison;
results from older generations remain superseded historical evidence.

The generation's `equity_sessions` asset contains **7,856 sessions** with SHA-256
prefix `9b44506d…`. Strategy-specific minimum-history rules are code, not a data
asset; a clean result must therefore attest both this generation and the final
post-repair code snapshot.

Inside the common 2007-2026 research span it resolves to **4,814 sessions**. The
calendar repair removed 13 zero-equity-tape Saturdays while retaining seven genuine
weekend trading sessions.

| Asset/measure | Current value |
|---|---:|
| `all_market_pit.parquet` | 11,054,059 rows; SHA-256 `37158e077072d6a24e11b5ae07ca85d65d31a719110e7fad905b7c5827c475d8` |
| `all_market_adjusted.parquet` | 11,054,059 rows; SHA-256 `6f58f1957278a0172f8cf5cdba624e2d13a058c6f90a117aec69d3e1b23f0ded` |
| Composed corporate actions | 2,356 |
| Credible residual moves over 40% | 3,214 |
| Impossible OHLC envelopes remaining | 0 |
| Explicit close-only quarantined rows | 31,136 |
| Generation assets | 12, all content-hashed |

The adjusted panel was produced with `apply_official_ca_fixes.py --stage apply`
and the audited sub-40% fix layer. The legacy 709-action builder is not an
authoritative publication path.

Validation on this generation:

- Unified strategy catalogue: 16/16 valid.
- Repository gate: 20/20 suites passed.
- Results collector: zero stale runs published.
