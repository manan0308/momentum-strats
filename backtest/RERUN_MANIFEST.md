# Rerun manifest — every catalog walk-forward job, ground-truthed from recorded argv

Compiled 2026-08-01 for the full post-round-3 rerun (task: rerun all catalog strategies
on the repaired panel). Source of truth: the `argv` key in each run dir's `config.json`
(197 read), cross-checked against every report's Reproduce block. Rerun convention:
same command, `--out` suffixed `_rerun3`. cwd is `backtest/` for everything EXCEPT the
`wf_leap_fastrev/*` family (cwd `backtest/studies/leap_fastrev/`) — see the note inline.
ML/torch studies are excluded: they are closed verdicts, not catalog strategies.

Torch check confirmed: `grep -rl "import torch" backtest/studies/leap_cagrfirst backtest/studies/leap_fastrev backtest/studies/leap_voltarget backtest/*.py` returns **nothing** — none of the three `leap_*` studies (cagrfirst, fastrev, voltarget) import torch. All three are non-ML and are included below in full, with exact flags.

Ground-truth method: every run directory under `backtest/outputs/` that has a `config.json` records its exact `argv` under the key `"argv"`. I read all 197 of these directly (not from prose) and cross-checked against every "Reproduce" bash block in the nine per-study reports plus the two master documents. Where `argv` didn't include the script name, I resolved the script from the matching "Reproduce" block or the script's own docstring/argparse (confirmed by reading source, e.g. `wf_capatch.py`'s docstring literally gives the command for the two `*_capatch` runs).

## Core leaderboard (`backtest/wf_*.py`, single-family scripts)

wf_rotate3 | python3 wf_rotate3.py --out outputs/wf_rotate3
wf_hitpicks | python3 wf_hitpicks.py --out outputs/wf_hitpicks
wf_momentum_pit | python3 wf_momentum_pit.py --out outputs/wf_momentum_pit
wf_ram15 | python3 wf_ram15.py --out outputs/wf_ram15
wf_momentum_full | python3 walkforward.py --grid "lookback=63,126,252;top_n=10,15,25" --start 2020-06-01 --end 2026-07-24 --train-years 2 --test-months 6 --pit --out outputs/wf_momentum_full
wf_relative_strength | python3 wf_relative_strength.py --out outputs/wf_relative_strength
wf_calm_fresh | python3 wf_calm_fresh.py --out outputs/wf_calm_fresh
wf_calm_fresh/ablation_n10_strict | python3 wf_calm_fresh.py --grid "n=10;gate_strict=true" --no-full-reference --no-verify-rotate3 --out outputs/wf_calm_fresh/ablation_n10_strict
wf_gold_overlay | python3 wf_gold_overlay.py --out outputs/wf_gold_overlay
wf_gold_overlay/control_nogold | python3 wf_gold_overlay.py --grid "gold_w=0.0" --no-full-reference --out outputs/wf_gold_overlay/control_nogold
wf_gold_overlay/fixed_gold0.4 | python3 wf_gold_overlay.py --grid "gold_w=0.4" --no-full-reference --out outputs/wf_gold_overlay/fixed_gold0.4
wf_gold_overlay_ext | python3 wf_gold_overlay.py --grid "gold_w=0.0,0.2,0.3,0.4,0.5,0.6" --out outputs/wf_gold_overlay_ext
wf_mtf_trend | python3 wf_mtf_trend.py --out outputs/wf_mtf_trend

## Regime-switching crash hedge (`wf_regime_stack.py`)

wf_regime_stack | python3 studies/wf_regime_stack.py --out outputs/wf_regime_stack
wf_regime_stack/control | python3 studies/wf_regime_stack.py --grid "breadth_off=0.01;gold_w=0.4;mr_dd=20;mr_frac=0.0" --no-full-reference --out outputs/wf_regime_stack/control
wf_regime_stack/ablation_mrfrac0.0 | python3 studies/wf_regime_stack.py --grid "breadth_off=0.25;gold_w=0.6;mr_dd=30;mr_frac=0.0" --no-full-reference --out outputs/wf_regime_stack/ablation_mrfrac0.0
wf_regime_stack/ablation_mrfrac0.5 | python3 studies/wf_regime_stack.py --grid "breadth_off=0.25;gold_w=0.6;mr_dd=30;mr_frac=0.5" --no-full-reference --out outputs/wf_regime_stack/ablation_mrfrac0.5

## Universe widening, all-market panel (`wf_all_market.py`)

wf_momentum_top500 | python3 wf_all_market.py --family momentum --universe top500 --out outputs/wf_momentum_top500
wf_momentum_top750 | python3 wf_all_market.py --family momentum --universe top750 --out outputs/wf_momentum_top750
wf_momentum_top1000 | python3 wf_all_market.py --family momentum --universe top1000 --out outputs/wf_momentum_top1000
wf_momentum_band_501_750 | python3 wf_all_market.py --family momentum --universe band_501_750 --out outputs/wf_momentum_band_501_750
wf_momentum_band_751_1000 | python3 wf_all_market.py --family momentum --universe band_751_1000 --out outputs/wf_momentum_band_751_1000
wf_ram15_top500 | python3 wf_all_market.py --family ram15 --universe top500 --out outputs/wf_ram15_top500
wf_ram15_top750 | python3 wf_all_market.py --family ram15 --universe top750 --out outputs/wf_ram15_top750
wf_ram15_top1000 | python3 wf_all_market.py --family ram15 --universe top1000 --out outputs/wf_ram15_top1000
wf_ram15_band_501_750 | python3 wf_all_market.py --family ram15 --universe band_501_750 --out outputs/wf_ram15_band_501_750
wf_ram15_band_751_1000 | python3 wf_all_market.py --family ram15 --universe band_751_1000 --out outputs/wf_ram15_band_751_1000
wf_rotate3_top500 | python3 wf_all_market.py --family rotate3 --universe top500 --out outputs/wf_rotate3_top500
wf_rotate3_top750 | python3 wf_all_market.py --family rotate3 --universe top750 --out outputs/wf_rotate3_top750
wf_rotate3_top1000 | python3 wf_all_market.py --family rotate3 --universe top1000 --out outputs/wf_rotate3_top1000
wf_rotate3_band_501_750 | python3 wf_all_market.py --family rotate3 --universe band_501_750 --out outputs/wf_rotate3_band_501_750
wf_rotate3_band_751_1000 | python3 wf_all_market.py --family rotate3 --universe band_751_1000 --out outputs/wf_rotate3_band_751_1000
wf_csmom_top500 | python3 wf_all_market.py --family csmom --universe top500 --out outputs/wf_csmom_top500
wf_csmom_top750 | python3 wf_all_market.py --family csmom --universe top750 --out outputs/wf_csmom_top750
wf_calm_fresh_top500 | python3 wf_all_market.py --family calm_fresh --universe top500 --out outputs/wf_calm_fresh_top500
wf_calm_fresh_top750 | python3 wf_all_market.py --family calm_fresh --universe top750 --out outputs/wf_calm_fresh_top750
wf_mtf_trend_top500 | python3 wf_all_market.py --family mtf_trend --universe top500 --out outputs/wf_mtf_trend_top500
wf_mtf_trend_top750 | python3 wf_all_market.py --family mtf_trend --universe top750 --out outputs/wf_mtf_trend_top750
wf_hitpicks_top500 | python3 wf_all_market.py --family hitpicks --universe top500 --out outputs/wf_hitpicks_top500
wf_hitpicks_top750 | python3 wf_all_market.py --family hitpicks --universe top750 --out outputs/wf_hitpicks_top750
wf_donchian_top500 | python3 wf_all_market.py --family donchian --universe top500 --out outputs/wf_donchian_top500
wf_donchian_top750 | python3 wf_all_market.py --family donchian --universe top750 --out outputs/wf_donchian_top750

## Columbia sleeve variants (`wf_csmom_variants.py`)

wf_mom_lowvol | python3 wf_csmom_variants.py --family mom_lowvol --out outputs/wf_mom_lowvol
wf_csmom_volscaled | python3 wf_csmom_variants.py --family csmom_volscaled --out outputs/wf_csmom_volscaled
wf_trend_quality | python3 wf_csmom_variants.py --family trend_quality --out outputs/wf_trend_quality
wf_high52w | python3 wf_csmom_variants.py --family high52w --out outputs/wf_high52w
wf_cpd_lite | python3 wf_csmom_variants.py --family cpd_lite --out outputs/wf_cpd_lite

## Corporate-action-repaired re-runs (`wf_capatch.py` — exact command from its own docstring)

wf_mom_lowvol_capatch | python3 wf_capatch.py --which mom_lowvol --out outputs/wf_mom_lowvol_capatch
wf_rotate3_capatch | python3 wf_capatch.py --which rotate3 --out outputs/wf_rotate3_capatch

## Classical trend books, DMA ladder, final stack, EQ-STACK (`wf_classical_overlays.py`)

wf_classical_tsmom | python3 studies/wf_classical_overlays.py --study classical --family tsmom --out outputs/wf_classical_tsmom
wf_classical_intermediate | python3 studies/wf_classical_overlays.py --study classical --family intermediate --out outputs/wf_classical_intermediate
wf_classical_macd | python3 studies/wf_classical_overlays.py --study classical --family macd --out outputs/wf_classical_macd
wf_classical_macd_ext | python3 studies/wf_classical_overlays.py --study classical --family macd --grid "w=0;clip=0.0,0.25,0.5,0.65,0.8" --out outputs/wf_classical_macd_ext
wf_dma_ladder | python3 studies/wf_classical_overlays.py --study dma --out outputs/wf_dma_ladder
wf_dma_ladder/control_nogate | python3 studies/wf_classical_overlays.py --study dma --grid "mode=none;ma_len=200" --no-full-reference --out outputs/wf_dma_ladder/control_nogate
wf_dma_ladder/fixed_index_ma50 | python3 studies/wf_classical_overlays.py --study dma --grid "mode=index;ma_len=50" --no-full-reference --out outputs/wf_dma_ladder/fixed_index_ma50
wf_dma_ladder/fixed_index_ma100 | python3 studies/wf_classical_overlays.py --study dma --grid "mode=index;ma_len=100" --no-full-reference --out outputs/wf_dma_ladder/fixed_index_ma100
wf_dma_ladder/fixed_index_ma200 | python3 studies/wf_classical_overlays.py --study dma --grid "mode=index;ma_len=200" --no-full-reference --out outputs/wf_dma_ladder/fixed_index_ma200
wf_dma_ladder/fixed_stock_ma50 | python3 studies/wf_classical_overlays.py --study dma --grid "mode=stock;ma_len=50" --no-full-reference --out outputs/wf_dma_ladder/fixed_stock_ma50
wf_dma_ladder/fixed_stock_ma100 | python3 studies/wf_classical_overlays.py --study dma --grid "mode=stock;ma_len=100" --no-full-reference --out outputs/wf_dma_ladder/fixed_stock_ma100
wf_dma_ladder/fixed_stock_ma200 | python3 studies/wf_classical_overlays.py --study dma --grid "mode=stock;ma_len=200" --no-full-reference --out outputs/wf_dma_ladder/fixed_stock_ma200
wf_dma_ladder/fixed_both_ma50 | python3 studies/wf_classical_overlays.py --study dma --grid "mode=both;ma_len=50" --no-full-reference --out outputs/wf_dma_ladder/fixed_both_ma50
wf_dma_ladder/fixed_both_ma100 | python3 studies/wf_classical_overlays.py --study dma --grid "mode=both;ma_len=100" --no-full-reference --out outputs/wf_dma_ladder/fixed_both_ma100
wf_dma_ladder/fixed_both_ma200 | python3 studies/wf_classical_overlays.py --study dma --grid "mode=both;ma_len=200" --no-full-reference --out outputs/wf_dma_ladder/fixed_both_ma200
wf_final_stack | python3 studies/wf_classical_overlays.py --study finalstack --out outputs/wf_final_stack
wf_final_stack/fixed_sec0_ma0 | python3 studies/wf_classical_overlays.py --study finalstack --grid "sector_k=0;regime_ma=0" --no-full-reference --out outputs/wf_final_stack/fixed_sec0_ma0
wf_final_stack/fixed_sec3_ma0 | python3 studies/wf_classical_overlays.py --study finalstack --grid "sector_k=3;regime_ma=0" --no-full-reference --out outputs/wf_final_stack/fixed_sec3_ma0
wf_final_stack/fixed_sec5_ma0 | python3 studies/wf_classical_overlays.py --study finalstack --grid "sector_k=5;regime_ma=0" --no-full-reference --out outputs/wf_final_stack/fixed_sec5_ma0
wf_final_stack/fixed_sec0_ma200 | python3 studies/wf_classical_overlays.py --study finalstack --grid "sector_k=0;regime_ma=200" --no-full-reference --out outputs/wf_final_stack/fixed_sec0_ma200
wf_final_stack/fixed_sec3_ma200 | python3 studies/wf_classical_overlays.py --study finalstack --grid "sector_k=3;regime_ma=200" --no-full-reference --out outputs/wf_final_stack/fixed_sec3_ma200
wf_eqstack | python3 studies/wf_classical_overlays.py --study eqstack --out outputs/wf_eqstack
wf_dma_ladder_lowvol | python3 studies/wf_classical_overlays.py --study dma --book mom_lowvol --out outputs/wf_dma_ladder_lowvol
wf_dma_ladder_lowvol/control_nogate | python3 studies/wf_classical_overlays.py --study dma --book mom_lowvol --grid "mode=none;ma_len=200" --no-full-reference --out outputs/wf_dma_ladder_lowvol/control_nogate
wf_dma_ladder_lowvol/fixed_index_ma100 | python3 studies/wf_classical_overlays.py --study dma --book mom_lowvol --grid "mode=index;ma_len=100" --no-full-reference --out outputs/wf_dma_ladder_lowvol/fixed_index_ma100
wf_dma_ladder_lowvol/fixed_index_ma200 | python3 studies/wf_classical_overlays.py --study dma --book mom_lowvol --grid "mode=index;ma_len=200" --no-full-reference --out outputs/wf_dma_ladder_lowvol/fixed_index_ma200
wf_dma_ladder_lowvol/fixed_stock_ma200 | python3 studies/wf_classical_overlays.py --study dma --book mom_lowvol --grid "mode=stock;ma_len=200" --no-full-reference --out outputs/wf_dma_ladder_lowvol/fixed_stock_ma200
wf_dma_ladder_lowvol/fixed_both_ma100 | python3 studies/wf_classical_overlays.py --study dma --book mom_lowvol --grid "mode=both;ma_len=100" --no-full-reference --out outputs/wf_dma_ladder_lowvol/fixed_both_ma100
wf_final_stack_lowvol | python3 studies/wf_classical_overlays.py --study finalstack --book mom_lowvol --out outputs/wf_final_stack_lowvol
wf_final_stack_lowvol/fixed_sec3_ma0 | python3 studies/wf_classical_overlays.py --study finalstack --book mom_lowvol --grid "sector_k=3;regime_ma=0" --no-full-reference --out outputs/wf_final_stack_lowvol/fixed_sec3_ma0
wf_final_stack_lowvol/fixed_sec5_ma0 | python3 studies/wf_classical_overlays.py --study finalstack --book mom_lowvol --grid "sector_k=5;regime_ma=0" --no-full-reference --out outputs/wf_final_stack_lowvol/fixed_sec5_ma0
wf_final_stack_lowvol/fixed_sec0_ma200 | python3 studies/wf_classical_overlays.py --study finalstack --book mom_lowvol --grid "sector_k=0;regime_ma=200" --no-full-reference --out outputs/wf_final_stack_lowvol/fixed_sec0_ma200

## Momentum-live embellishments (`wf_mlive_variants.py`)

wf_mlive_anti_chase | python3 studies/wf_mlive_variants.py --rule anti_chase_fresh --out outputs/wf_mlive_anti_chase
wf_mlive_anti_chase_b10 | python3 studies/wf_mlive_variants.py --rule anti_chase_fresh --grid "vol_cap=70,100;max_ext=10,15,20,999;book=10" --out outputs/wf_mlive_anti_chase_b10
wf_mlive_winner_trail | python3 studies/wf_mlive_variants.py --rule winner_trail --out outputs/wf_mlive_winner_trail
wf_mlive_core_satellite | python3 studies/wf_mlive_variants.py --rule core_satellite --out outputs/wf_mlive_core_satellite
wf_mlive_breadth | python3 studies/wf_mlive_variants.py --rule breadth_adaptive --out outputs/wf_mlive_breadth
wf_mlive_plain_control | python3 studies/wf_mlive_variants.py --rule winner_trail --grid "gain_pct=40;cap=0;keep_rank=999;max_keep=7;book=10" --out outputs/wf_mlive_plain_control
wf_mlive_plain_control_b15 | python3 studies/wf_mlive_variants.py --rule breadth_adaptive --grid "breadth=0;ret63_guard=false;rotate_n=3;book=15" --out outputs/wf_mlive_plain_control_b15

## FABLE's six swing sleeves (`wf_fable_swings.py`) + Donchian PIT control

wf_swing_breakout | python3 -u wf_fable_swings.py --sleeve breakout --out outputs/wf_swing_breakout
wf_swing_vcp | python3 -u wf_fable_swings.py --sleeve vcp --out outputs/wf_swing_vcp
wf_swing_episodic | python3 -u wf_fable_swings.py --sleeve episodic --out outputs/wf_swing_episodic
wf_swing_pullback | python3 -u wf_fable_swings.py --sleeve pullback --out outputs/wf_swing_pullback
wf_swing_stage2 | python3 -u wf_fable_swings.py --sleeve stage2 --out outputs/wf_swing_stage2
wf_swing_swingx | python3 -u wf_fable_swings.py --sleeve swingx --out outputs/wf_swing_swingx
wf_swing_donchian_pit_reference | python3 -u outputs/wf_swing_donchian_pit_reference/wf_donchian_pit.py --out outputs/wf_swing_donchian_pit_reference

## Swing methods 1-7, both cost profiles (`wf_swing_methods.py`)

wf_swingm_kaufman_leaderboard | python3 wf_swing_methods.py --method kaufman --costs leaderboard --out outputs/wf_swingm_kaufman_leaderboard
wf_swingm_kaufman_native | python3 wf_swing_methods.py --method kaufman --costs native --out outputs/wf_swingm_kaufman_native
wf_swingm_gann_leaderboard | python3 wf_swing_methods.py --method gann --costs leaderboard --out outputs/wf_swingm_gann_leaderboard
wf_swingm_gann_native | python3 wf_swing_methods.py --method gann --costs native --out outputs/wf_swingm_gann_native
wf_swingm_taylor_leaderboard | python3 wf_swing_methods.py --method taylor --costs leaderboard --out outputs/wf_swingm_taylor_leaderboard
wf_swingm_taylor_native | python3 wf_swing_methods.py --method taylor --costs native --out outputs/wf_swingm_taylor_native
wf_swingm_flag_leaderboard | python3 wf_swing_methods.py --method flag --costs leaderboard --out outputs/wf_swingm_flag_leaderboard
wf_swingm_flag_native | python3 wf_swing_methods.py --method flag --costs native --out outputs/wf_swingm_flag_native
wf_swingm_breakout_leaderboard | python3 wf_swing_methods.py --method breakout --costs leaderboard --out outputs/wf_swingm_breakout_leaderboard
wf_swingm_breakout_native | python3 wf_swing_methods.py --method breakout --costs native --out outputs/wf_swingm_breakout_native
wf_swingm_mtf_leaderboard | python3 wf_swing_methods.py --method mtf --costs leaderboard --out outputs/wf_swingm_mtf_leaderboard
wf_swingm_mtf_native | python3 wf_swing_methods.py --method mtf --costs native --out outputs/wf_swingm_mtf_native
wf_swingm_mtfrs_leaderboard | python3 wf_swing_methods.py --method mtfrs --costs leaderboard --out outputs/wf_swingm_mtfrs_leaderboard
wf_swingm_mtfrs_native | python3 wf_swing_methods.py --method mtfrs --costs native --out outputs/wf_swingm_mtfrs_native

## Event-driven allocation surface (`wf_event_alloc.py`)

wf_event_alloc_breakout | python3 studies/wf_event_alloc.py --sleeve breakout --out outputs/wf_event_alloc_breakout
wf_event_alloc_stage2 | python3 studies/wf_event_alloc.py --sleeve stage2 --out outputs/wf_event_alloc_stage2

## Changepoint exposure throttle (`wf_cpd_throttle.py`)

wf_cpd_throttle/rotation | python3 studies/wf_cpd_throttle.py --book rotation --select-by sharpe --out outputs/wf_cpd_throttle/rotation
wf_cpd_throttle/rotation_calmar | python3 studies/wf_cpd_throttle.py --book rotation --select-by calmar --out outputs/wf_cpd_throttle/rotation_calmar
wf_cpd_throttle/rotation_signed | python3 studies/wf_cpd_throttle.py --book rotation --signed --out outputs/wf_cpd_throttle/rotation_signed
wf_cpd_throttle/rotation_signed_calmar | python3 studies/wf_cpd_throttle.py --book rotation --signed --select-by calmar --out outputs/wf_cpd_throttle/rotation_signed_calmar
wf_cpd_throttle/mom_lowvol | python3 studies/wf_cpd_throttle.py --book mom_lowvol --select-by sharpe --out outputs/wf_cpd_throttle/mom_lowvol
wf_cpd_throttle/mom_lowvol_calmar | python3 studies/wf_cpd_throttle.py --book mom_lowvol --select-by calmar --out outputs/wf_cpd_throttle/mom_lowvol_calmar
wf_cpd_throttle/mom_lowvol_signed | python3 studies/wf_cpd_throttle.py --book mom_lowvol --signed --out outputs/wf_cpd_throttle/mom_lowvol_signed
wf_cpd_throttle/mom_lowvol_signed_calmar | python3 studies/wf_cpd_throttle.py --book mom_lowvol --signed --select-by calmar --out outputs/wf_cpd_throttle/mom_lowvol_signed_calmar

## Champion-book upgrades: buffer and four-asset blend (`wf_champion_upgrades.py`)

wf_champ_buffer | python3 studies/wf_champion_upgrades.py --study buffer --out outputs/wf_champ_buffer
wf_champ_buffer_control | python3 studies/wf_champion_upgrades.py --study buffer --grid "exit_rank=8;weighting=equal" --out outputs/wf_champ_buffer_control
wf_champ_buffer_fixed | python3 studies/wf_champion_upgrades.py --study fixed --out outputs/wf_champ_buffer_fixed
wf_champ_blend | python3 studies/wf_champion_upgrades.py --study blend --exit-rank 8 --weighting equal --out outputs/wf_champ_blend
wf_champ_blend_goldonly | python3 studies/wf_champion_upgrades.py --study blend --grid "equity_w=0.5,0.6,0.7;pattern=gold" --out outputs/wf_champ_blend_goldonly
wf_champ_blend_fixed | python3 studies/wf_champion_upgrades.py --study blendfixed --out outputs/wf_champ_blend_fixed

## Weighting overlays (`wf_weighting_overlays.py`)

wf_weighting_overlays | python3 studies/wf_weighting_overlays.py --out outputs/wf_weighting_overlays
wf_weighting_equal_weight | python3 studies/wf_weighting_overlays.py --grid "scheme=equal_weight;floor=0.05;cap=0.15;rotate_n=3;book=15" --out outputs/wf_weighting_equal_weight
wf_weighting_inv_vol | python3 studies/wf_weighting_overlays.py --grid "scheme=inv_vol;floor=0.05;cap=0.15;rotate_n=3;book=15" --out outputs/wf_weighting_inv_vol
wf_weighting_rank_tilt | python3 studies/wf_weighting_overlays.py --grid "scheme=rank_tilt;floor=0.05;cap=0.15;rotate_n=3;book=15" --out outputs/wf_weighting_rank_tilt
wf_weighting_score_inv_vol | python3 studies/wf_weighting_overlays.py --grid "scheme=score_inv_vol;floor=0.05;cap=0.15;rotate_n=3;book=15" --out outputs/wf_weighting_score_inv_vol
wf_weighting_score_tilt | python3 studies/wf_weighting_overlays.py --grid "scheme=score_tilt;floor=0.05;cap=0.15;rotate_n=3;book=15" --out outputs/wf_weighting_score_tilt

## LEAP 1 — concentration/objective ladder (`leap_cagrfirst/run_leap.py`) — non-ML, torch-clean

wf_leap_cagrfirst_mom121_fixed | python3 leap_cagrfirst/run_leap.py --family momentum --objective sharpe --grid "lookback=252;skip_recent=21;top_n=20" --out outputs/wf_leap_cagrfirst_mom121_fixed
wf_leap_cagrfirst_mom_calmar | python3 leap_cagrfirst/run_leap.py --family momentum --objective calmar --out outputs/wf_leap_cagrfirst_mom_calmar
wf_leap_cagrfirst_mom_cagrguard | python3 leap_cagrfirst/run_leap.py --family momentum --objective cagr_guard --out outputs/wf_leap_cagrfirst_mom_cagrguard
wf_leap_cagrfirst_momconc_sharpe | python3 leap_cagrfirst/run_leap.py --family momentum --objective sharpe --grid "lookback=63,126,252;top_n=5,8,10,15,25" --out outputs/wf_leap_cagrfirst_momconc_sharpe
wf_leap_cagrfirst_momconc_sharpe_weekly | python3 leap_cagrfirst/run_leap.py --family momentum --objective sharpe --grid "lookback=63,126,252;top_n=5,8,10,15,25" --rebalance weekly --out outputs/wf_leap_cagrfirst_momconc_sharpe_weekly
wf_leap_cagrfirst_momconc_calmar | python3 leap_cagrfirst/run_leap.py --family momentum --objective calmar --grid "lookback=63,126,252;top_n=5,8,10,15,25" --out outputs/wf_leap_cagrfirst_momconc_calmar
wf_leap_cagrfirst_momconc_cagrguard | python3 leap_cagrfirst/run_leap.py --family momentum --objective cagr_guard --grid "lookback=63,126,252;top_n=5,8,10,15,25" --out outputs/wf_leap_cagrfirst_momconc_cagrguard
wf_leap_cagrfirst_momconc_cagrguard_weekly | python3 leap_cagrfirst/run_leap.py --family momentum --objective cagr_guard --grid "lookback=63,126,252;top_n=5,8,10,15,25" --rebalance weekly --out outputs/wf_leap_cagrfirst_momconc_cagrguard_weekly
wf_leap_cagrfirst_momconc_cagrguard60 | python3 leap_cagrfirst/run_leap.py --family momentum --objective cagr_guard --grid "lookback=63,126,252;top_n=5,8,10,15,25" --guard-max-dd -60 --out outputs/wf_leap_cagrfirst_momconc_cagrguard60
wf_leap_cagrfirst_momconc_cagrguard_cash | python3 leap_cagrfirst/run_leap.py --family momentum --objective cagr_guard --grid "lookback=63,126,252;top_n=5,8,10,15,25" --cash-yield 0.065 --out outputs/wf_leap_cagrfirst_momconc_cagrguard_cash
wf_leap_cagrfirst_momskip_sharpe | python3 leap_cagrfirst/run_leap.py --family momentum --objective sharpe --grid "lookback=63,126,252;skip_recent=0,21;top_n=5,8,10,15,20,25" --out outputs/wf_leap_cagrfirst_momskip_sharpe
wf_leap_cagrfirst_momskip_calmar | python3 leap_cagrfirst/run_leap.py --family momentum --objective calmar --grid "lookback=63,126,252;skip_recent=0,21;top_n=5,8,10,15,20,25" --out outputs/wf_leap_cagrfirst_momskip_calmar
wf_leap_cagrfirst_momskip_cagrguard | python3 leap_cagrfirst/run_leap.py --family momentum --objective cagr_guard --grid "lookback=63,126,252;skip_recent=0,21;top_n=5,8,10,15,20,25" --guard-max-dd -60 --out outputs/wf_leap_cagrfirst_momskip_cagrguard
wf_leap_cagrfirst_rot_calmar | python3 leap_cagrfirst/run_leap.py --family rotation --objective calmar --out outputs/wf_leap_cagrfirst_rot_calmar
wf_leap_cagrfirst_rot_cagrguard | python3 leap_cagrfirst/run_leap.py --family rotation --objective cagr_guard --out outputs/wf_leap_cagrfirst_rot_cagrguard
wf_leap_cagrfirst_rotconc_sharpe | python3 leap_cagrfirst/run_leap.py --family rotation --objective sharpe --extra-combos "20:3:5,32:4:8" --out outputs/wf_leap_cagrfirst_rotconc_sharpe
wf_leap_cagrfirst_rotconc_calmar | python3 leap_cagrfirst/run_leap.py --family rotation --objective calmar --extra-combos "20:3:5,32:4:8" --out outputs/wf_leap_cagrfirst_rotconc_calmar
wf_leap_cagrfirst_rotconc_cagrguard | python3 leap_cagrfirst/run_leap.py --family rotation --objective cagr_guard --extra-combos "20:3:5,32:4:8" --out outputs/wf_leap_cagrfirst_rotconc_cagrguard
wf_leap_cagrfirst_rotconc_cagrguard60 | python3 leap_cagrfirst/run_leap.py --family rotation --objective cagr_guard --extra-combos "20:3:5,32:4:8" --guard-max-dd -60 --out outputs/wf_leap_cagrfirst_rotconc_cagrguard60
wf_leap_cagrfirst_rotconc_cagrguard_cash | python3 leap_cagrfirst/run_leap.py --family rotation --objective cagr_guard --extra-combos "20:3:5,32:4:8" --cash-yield 0.065 --out outputs/wf_leap_cagrfirst_rotconc_cagrguard_cash
wf_leap_cagrfirst_bull_sharpe_nocash | python3 leap_cagrfirst/run_leap.py --family bullscore --objective sharpe --cash-yield 0.0 --verify --out outputs/wf_leap_cagrfirst_bull_sharpe_nocash
wf_leap_cagrfirst_bull_sharpe_cash | python3 leap_cagrfirst/run_leap.py --family bullscore --objective sharpe --cash-yield 0.065 --out outputs/wf_leap_cagrfirst_bull_sharpe_cash
leap_verify/rotation | python3 leap_cagrfirst/run_leap.py --family rotation --objective sharpe --verify --out outputs/leap_verify/rotation
leap_verify/momentum | python3 leap_cagrfirst/run_leap.py --family momentum --objective sharpe --verify --out outputs/leap_verify/momentum

## LEAP gold blends (`combine/combine.py`) — cwd=backtest, paths made relative from the recorded absolute argv

wf_leap_cagrfirst_blend_mom121_gold40 | python3 combine/combine.py --component "EQUITY:outputs/wf_leap_cagrfirst_mom121_fixed/equity_curve.csv:0.6" --component "GOLD:../data/overlays/GOLDBEES.csv:0.4" --rebalance monthly --cost-bps 10 --out outputs/wf_leap_cagrfirst_blend_mom121_gold40
wf_leap_cagrfirst_blend_momconc_calmar_gold40 | python3 combine/combine.py --component "EQUITY:outputs/wf_leap_cagrfirst_momconc_calmar/equity_curve.csv:0.6" --component "GOLD:../data/overlays/GOLDBEES.csv:0.4" --rebalance monthly --cost-bps 10 --out outputs/wf_leap_cagrfirst_blend_momconc_calmar_gold40
wf_leap_cagrfirst_blend_rotconc_book8_gold40 | python3 combine/combine.py --component "EQUITY:outputs/wf_leap_cagrfirst_rotconc_sharpe/equity_curve.csv:0.6" --component "GOLD:../data/overlays/GOLDBEES.csv:0.4" --rebalance monthly --cost-bps 10 --out outputs/wf_leap_cagrfirst_blend_rotconc_book8_gold40
blend_momlowvol_gold40 | python3 combine/combine.py --component "MOMLOWVOL:outputs/wf_mom_lowvol:0.6" --component "GOLD:../data/overlays/GOLDBEES.csv:0.4" --rebalance monthly --cost-bps 10 --out outputs/blend_momlowvol_gold40

## LEAP 2 — fast reversion inside slow trend (`leap_fastrev/wf_fastrev.py`)

wf_leap_fastrev/rot | python3 leap_fastrev/wf_fastrev.py --mode rot --out ../../outputs/wf_leap_fastrev/rot
wf_leap_fastrev/rot_keep10 | python3 leap_fastrev/wf_fastrev.py --mode rot --max-keep 10 --out ../../outputs/wf_leap_fastrev/rot_keep10
wf_leap_fastrev/rev | python3 leap_fastrev/wf_fastrev.py --mode rev --n-rev 5,10 --max-hold 5,10,21 --out ../../outputs/wf_leap_fastrev/rev
wf_leap_fastrev/rev_monthly | python3 leap_fastrev/wf_fastrev.py --mode rev --rebalance monthly --n-rev 5,10 --max-hold 21,42,63 --out ../../outputs/wf_leap_fastrev/rev_monthly
wf_leap_fastrev/blend_static | python3 leap_fastrev/wf_fastrev.py --mode blend-static --n-rev 5,10 --max-hold 5,10,21 --w-rev 0.2,0.4 --out ../../outputs/wf_leap_fastrev/blend_static
wf_leap_fastrev/blend_static_free | python3 leap_fastrev/wf_fastrev.py --mode blend-static --n-rev 5,10 --max-hold 5,10,21 --w-rev 0,0.2,0.4 --out ../../outputs/wf_leap_fastrev/blend_static_free
wf_leap_fastrev/blend_static_keep10 | python3 leap_fastrev/wf_fastrev.py --mode blend-static --max-keep 10 --n-rev 5,10 --max-hold 5,10,21 --w-rev 0,0.2,0.4 --out ../../outputs/wf_leap_fastrev/blend_static_keep10
wf_leap_fastrev/blend_static_monthly | python3 leap_fastrev/wf_fastrev.py --mode blend-static --rebalance monthly --n-rev 5,10 --max-hold 21,42,63 --w-rev 0,0.2,0.4 --out ../../outputs/wf_leap_fastrev/blend_static_monthly
wf_leap_fastrev/blend_cpd | python3 leap_fastrev/wf_fastrev.py --mode blend-cpd --n-rev 5,10 --max-hold 5,10,21 --cpd-lookback 21,63 --cpd-quantile 0.7,0.85 --out ../../outputs/wf_leap_fastrev/blend_cpd
wf_leap_fastrev/blend_cpd_keep10 | python3 leap_fastrev/wf_fastrev.py --mode blend-cpd --max-keep 10 --n-rev 5,10 --max-hold 5,10,21 --cpd-lookback 21,63 --cpd-quantile 0.7,0.85 --out ../../outputs/wf_leap_fastrev/blend_cpd_keep10
wf_leap_fastrev/blend_cpd_monthly | python3 leap_fastrev/wf_fastrev.py --mode blend-cpd --rebalance monthly --n-rev 5,10 --max-hold 21,42,63 --cpd-lookback 21,63 --cpd-quantile 0.7,0.85 --out ../../outputs/wf_leap_fastrev/blend_cpd_monthly

Note: the `wf_leap_fastrev/*` commands are recorded in `config.json` with `--out ../../outputs/wf_leap_fastrev/...` — that path is relative to `backtest/studies/leap_fastrev/`, meaning those specific jobs must be run with `cwd = backtest/studies/leap_fastrev` (not `backtest/`), i.e. `cd backtest/studies/leap_fastrev && python3 wf_fastrev.py --mode ... --out ../../outputs/wf_leap_fastrev/...`. This is the one family where cwd differs from the rest of the list.

## LEAP 3 — vol-targeted leverage (`leap_voltarget/run.py`, no flags — hardcoded internally to write all variants into one dir)

wf_leap_voltarget | python3 leap_voltarget/run.py

---

# SKIPPED (scratch/demo/out-of-scope — not part of the required source docs, or explicitly scratch)

- `wf_smoke` — smoke test grid, tiny date range.
- `demo_donchian20_pit`, `demo_mom126_top15_pit` — `demo_*`, one-shot engine demos.
- `smoke_hitpicks`, `smoke_rotate3` — `smoke_*`.
- `era_study_dryrun`, `era_study_reconcile` — matches the given scratch patterns explicitly.
- `_local_baseline_rotate3_top500` — leading-underscore local baseline scratch copy of `wf_rotate3_top500`.
- `wf_rotate3_top500_carepair2` — an undocumented CA-repair-v2 QA rerun, not referenced by any of the required source docs.
- `hitpicks_v6_full`, `rotate3_conviction_full` — real runs, but `--mode portfolio` full-period **in-sample** biased baselines explicitly flagged "never quote" in the docs; not walk-forward.
- `era_study_2000_2016`, `era_study_2000_2016_ca21`, `era_study_2000_2016_resid40`, `era_study_2000_2016_turn025` — legitimate 2000-2016 blind study, but sourced from `ERA_STUDY_1999_2016.md`, which is **not** in the required source-doc list.
- `dropin_donchian_nifty500(_wf)`, `dropin_mom_lowvol_{nifty500,top500,top750,top1000}(_wf)` — a separate "drop-in strategy" validation harness, never mentioned in any of the required source docs.
- `leap_verify/momentum_skipmom`, `leap_verify/gold_regression` — verification artifacts with a config.json but no documented reproduce line in `LEAP_CAGRFIRST_REPORT.md`'s Reproduce section (only `leap_verify/rotation` and `leap_verify/momentum` are shown there and are included above).
- ML/torch families excluded per your rule 3 (all have `config.json` but no script is listed): `wf_ml_ranker`, `wf_ml_ranker_v2`, `wf_ml_ranker_v2_lowvol`, `wf_ml_allocator`, `wf_ml_allocator_nogold`, `wf_ml_mix_timer`, `wf_dmn_stock`.

---

# Documented per-job runtimes (for cost estimation)

- `wf_rotate3` ~60s, `wf_hitpicks` ~80s, `wf_momentum_pit` ~50s (wf_ram15 undocumented)
- `wf_regime_stack` (main) ~125s
- `wf_relative_strength` ~35s, `wf_calm_fresh` ~35s, `wf_gold_overlay` ~30s, `wf_mtf_trend` ~25s, `wf_gold_overlay_ext` ~35s
- `wf_classical_tsmom` ~20s, `wf_classical_intermediate` ~50s, `wf_classical_macd` ~30s, `wf_classical_macd_ext` ~35s
- `wf_dma_ladder` ~85s, `wf_final_stack` ~50s, `wf_eqstack` ~5s (the fixed-cell reruns of dma/final_stack are not separately timed, described as fast single-combo reruns)
- `wf_event_alloc_breakout` 211s, `wf_event_alloc_stage2` 36s
- `wf_swingm_*` (all 14 leaderboard/native jobs): "30s to 8 min depending on how many symbols the method's `build()` walks" — no per-method breakdown given
- `wf_cpd_throttle/*` (all 8 jobs): "each run takes under 20 seconds"
- `leap_cagrfirst` full matrix (all ~23 `run_leap.py` jobs together via `run_matrix.sh all`): "~60 min, 4 processes at a time" — no per-job breakdown
- All other families (universe-widening `wf_all_market.py` jobs, `wf_csmom_variants.py` jobs, `wf_mlive_variants.py`, `wf_fable_swings.py`, `wf_champion_upgrades.py`, `wf_weighting_overlays.py`, `wf_leap_fastrev`, `wf_leap_voltarget`, `wf_capatch.py`) have **no documented runtime** in any of the nine reports — budget conservatively (the `wf_all_market.py` and `wf_csmom_variants.py` families look structurally similar to the ~30-90s core jobs above; `wf_leap_voltarget` runs 28 variants internally in one process so is likely the single longest job in the catalog).