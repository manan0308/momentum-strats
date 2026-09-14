#!/usr/bin/env bash
# Blend the study's best unlevered books with a static 40% GOLDBEES sleeve.
#
#   bash leap_cagrfirst/blend_gold.sh
#
# The equity leg is a walk-forward's *continuous blind* curve: parameters are
# chosen before each window opens while holdings persist across folds. The gold weight is NOT
# tuned — 40% is the weight `wf_gold_overlay` selected blind in eight of its ten
# folds, taken here as a given rather than re-searched, which is what makes this
# one combine run and not a second study.
#
# Two books are blended, not one, because the CAGR winner and the risk winner
# are different portfolios and the whole question is what the drawdown costs:
#   - momentum+conc, Calmar-selected: the highest blind CAGR in the study
#   - rotation+conc book=8:           the highest blind Calmar, and the only
#                                     config whose ten folds all chose one combo
#   - 12-1 top-20, pinned:            the best Sharpe and drawdown of any
#                                     momentum book here, and the only equity leg
#                                     with NO parameter search behind it at all
set -euo pipefail
cd "$(dirname "$0")/.."

GOLD=../data/overlays/GOLDBEES.csv
OUT=outputs

blend() {  # blend <name> <equity run dir>
  local name="$1" equity="$2"
  echo "=== $name ==="
  python3 combine/combine.py \
    --component "EQUITY:$(pwd)/$equity/equity_curve.csv:0.6" \
    --component "GOLD:$(pwd)/$GOLD:0.4" \
    --rebalance monthly --cost-bps 10 \
    --out "$OUT/wf_leap_cagrfirst_blend_$name"
}

blend momconc_calmar_gold40  "$OUT/wf_leap_cagrfirst_momconc_calmar"
blend rotconc_book8_gold40   "$OUT/wf_leap_cagrfirst_rotconc_sharpe"
blend mom121_gold40          "$OUT/wf_leap_cagrfirst_mom121_fixed"
