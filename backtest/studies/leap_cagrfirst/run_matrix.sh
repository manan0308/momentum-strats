#!/usr/bin/env bash
# The Leap-3 run matrix. Every run is blind: PIT panel, expanding train from
# 2014, ten 12-month folds 2017 -> 2026-07-24, Groww costs + 5 bps slippage.
#
#   bash leap_cagrfirst/run_matrix.sh [group]  # group in {A,B,C,D,E,F,all}
#
# Group A  objective sweep on the base grids (Sharpe baselines already exist as
#          outputs/wf_rotate3 and outputs/wf_momentum_pit, so only Calmar and
#          CAGR-with-guard are run here).
# Group B  the same two families with concentrated books added to the grid.
# Group C  idle cash paid a 6.5%/yr liquid-fund rate.
# Group D  weekly cadence (rotation weekly already exists as wf_regime_stack's
#          control, so only momentum is run).
# Group E  guard sensitivity — a looser drawdown cap, for the family where the
#          declared one turned out to be unreachable after 2020.
# Group F  the skip-the-last-month (12-1) axis, which no grid in this repo could
#          express before, crossed with the concentration axis. MONTHLY ONLY:
#          group D already showed weekly costs naive momentum ~12 points of CAGR,
#          so there is no case for spending compute on weekly variants of it.
set -euo pipefail
cd "$(dirname "$0")/.."

GROUP="${1:-all}"
OUT=outputs
RUN="python3 leap_cagrfirst/run_leap.py"

# Concentrated books need their keep rule scaled with them: a book of 5 that may
# retain 7 incumbents is not a portfolio. keep_rank/max_keep are scaled from the
# 40/5/10 winner in proportion to the book.
ROT_EXTRA="20:3:5,32:4:8"
MOM_EXT_GRID="lookback=63,126,252;top_n=5,8,10,15,25"
# Nests MOM_EXT_GRID (skip_recent=0 is the published ranker exactly) and adds the
# classic 12-1 skip plus top_n=20, so the ML-ranker study's 24.75% control is a
# reachable point rather than an outside comparison.
MOM_SKIP_GRID="lookback=63,126,252;skip_recent=0,21;top_n=5,8,10,15,20,25"

# Runs are independent processes over the same read-only panel; four at a time
# keeps the machine busy without thrashing four copies of the price store.
JOBS=4
declare -a PIDS=()
launch() {  # launch <name> <args...>
  local name="$1"; shift
  while (( ${#PIDS[@]} >= JOBS )); do
    wait -n || true
    local alive=(); for p in "${PIDS[@]}"; do kill -0 "$p" 2>/dev/null && alive+=("$p"); done
    PIDS=("${alive[@]+"${alive[@]}"}")
  done
  echo "-> $name"
  ( $RUN "$@" --out "$OUT/wf_leap_cagrfirst_$name" > "$OUT/wf_leap_cagrfirst_$name.log" 2>&1 \
    && echo "   done $name" || echo "   FAILED $name (see $OUT/wf_leap_cagrfirst_$name.log)" ) &
  PIDS+=($!)
}

if [[ "$GROUP" == "A" || "$GROUP" == "all" ]]; then
  launch rot_calmar     --family rotation --objective calmar
  launch rot_cagrguard  --family rotation --objective cagr_guard
  launch mom_calmar     --family momentum --objective calmar
  launch mom_cagrguard  --family momentum --objective cagr_guard
fi

if [[ "$GROUP" == "B" || "$GROUP" == "all" ]]; then
  launch rotconc_sharpe     --family rotation --objective sharpe     --extra-combos "$ROT_EXTRA"
  launch rotconc_calmar     --family rotation --objective calmar     --extra-combos "$ROT_EXTRA"
  launch rotconc_cagrguard  --family rotation --objective cagr_guard --extra-combos "$ROT_EXTRA"
  launch momconc_sharpe     --family momentum --objective sharpe     --grid "$MOM_EXT_GRID"
  launch momconc_calmar     --family momentum --objective calmar     --grid "$MOM_EXT_GRID"
  launch momconc_cagrguard  --family momentum --objective cagr_guard --grid "$MOM_EXT_GRID"
fi

if [[ "$GROUP" == "C" || "$GROUP" == "all" ]]; then
  # The Bull-Score family is the one the 0% cash assumption hurt most: its books
  # averaged 63% invested, so a third of the portfolio compounded at nothing.
  launch bull_sharpe_cash --family bullscore --objective sharpe --cash-yield 0.065
  # --verify pins the 0% control to the published Bull-Score row, so the CAGR
  # delta below is attributable to the cash rate and to nothing else.
  launch bull_sharpe_nocash --family bullscore --objective sharpe --cash-yield 0.0 --verify
  # The two equity grids, repriced with a liquid fund behind the idle fraction.
  launch rotconc_cagrguard_cash --family rotation --objective cagr_guard \
    --extra-combos "$ROT_EXTRA" --cash-yield 0.065
  launch momconc_cagrguard_cash --family momentum --objective cagr_guard \
    --grid "$MOM_EXT_GRID" --cash-yield 0.065
fi

if [[ "$GROUP" == "D" || "$GROUP" == "all" ]]; then
  # Rotation weekly is NOT rerun: wf_regime_stack's control is exactly that book
  # on a weekly cadence (19.6% / 0.97 / -42.5%) and rerunning it would only
  # reproduce it at the cost of two minutes.
  launch momconc_cagrguard_weekly --family momentum --objective cagr_guard \
    --grid "$MOM_EXT_GRID" --rebalance weekly
  launch momconc_sharpe_weekly --family momentum --objective sharpe \
    --grid "$MOM_EXT_GRID" --rebalance weekly
fi

if [[ "$GROUP" == "E" || "$GROUP" == "all" ]]; then
  # Guard sensitivity. Group A showed the -45% train drawdown cap is not a
  # formality: once the March 2020 crash sits inside the train window, NO naive
  # momentum combo clears it, so cagr_guard silently degenerates to its Sharpe
  # fallback for folds 5-10. A -60% cap is attainable post-Covid, so these runs
  # are the ones that actually test a CAGR-first objective on that family.
  launch momconc_cagrguard60 --family momentum --objective cagr_guard \
    --grid "$MOM_EXT_GRID" --guard-max-dd -60
  launch rotconc_cagrguard60 --family rotation --objective cagr_guard \
    --extra-combos "$ROT_EXTRA" --guard-max-dd -60
fi

if [[ "$GROUP" == "F" || "$GROUP" == "all" ]]; then
  launch momskip_sharpe    --family momentum --objective sharpe     --grid "$MOM_SKIP_GRID"
  launch momskip_calmar    --family momentum --objective calmar     --grid "$MOM_SKIP_GRID"
  launch momskip_cagrguard --family momentum --objective cagr_guard --grid "$MOM_SKIP_GRID" \
    --guard-max-dd -60
  # The 12-1 config itself, pinned rather than searched: it is a named strategy
  # from the ML-ranker study, not something this walk-forward gets to choose.
  launch mom121_fixed      --family momentum --objective sharpe \
    --grid "lookback=252;skip_recent=21;top_n=20"
fi

wait
echo "matrix group $GROUP complete"
