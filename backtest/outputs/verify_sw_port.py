"""Prove the ports are sw.py's own code: run sw.py's sig_* against SwingPanels."""
import sys
from pathlib import Path
import numpy as np, pandas as pd

REPO = Path("/Users/mananagarwal/Desktop/consolidated momentum")
sys.path.insert(0, str(REPO / "backtest"))
sys.path.insert(0, str(REPO / "backtest/strategy_sources/fable15"))

import importlib.util
spec = importlib.util.spec_from_file_location("sw_orig", REPO / "backtest/strategy_sources/fable15/sw.py")
sw = importlib.util.module_from_spec(spec); spec.loader.exec_module(sw)

import wf_fable_swings as W
from data_api import Universe, UniverseSpec, load_pit_membership
from wf_ram15 import load_pit_price_store

mem = load_pit_membership()
store, _ = load_pit_price_store(mem.symbols, "2016-01-01", "2021-06-30")
uni = Universe(store, UniverseSpec(pit_nifty500=True, min_turnover_cr=1.0, turnover_window=63), membership=mem)
p = W.SwingPanels(store, uni)

def cmp(name, mine, theirs):
    a = mine.reindex_like(p.close).fillna(False).to_numpy(dtype=bool)
    b = theirs.reindex_like(p.close).fillna(False).to_numpy(dtype=bool)
    print(f"{name:10s} mine {a.sum():7d}  sw.py {b.sum():7d}  disagree {int((a^b).sum())}")

cmp("breakout", W.sig_breakout(p, 60, 2.0), sw.sig_breakout(p))
cmp("vcp",      W.sig_vcp(p, 0.65, 1.5),    sw.sig_vcp(p))
cmp("episodic", W.sig_episodic(p, 0.05, 3.0), sw.sig_episodic(p))
cmp("pullback", W.sig_pullback(p, 3, 10),   sw.sig_pullback(p))
cmp("stage2",   W.sig_stage2(p, 63, 1.3),   sw.sig_stage2(p, p.ew_ret))

# swingx: 09_swingx.py make_signal, transcribed inline (that file executes on import)
n, rs_pct = 60, 0.67
hh = p.close.rolling(n, min_periods=int(n*0.7)).max().shift(1)
rs_rank = p.mom126.where(p.liquid).rank(axis=1, pct=True)
theirs = ((p.close > hh) & (p.volume > 2.0*p.vol20) & (p.close > p.ma200)
          & (rs_rank > rs_pct) & (p.med_turn > 3.0e7) & p.liquid)
gated = theirs.where((p.breadth > 0.35).reindex(theirs.index).fillna(False), other=False, axis=0)
cmp("swingx", W.sig_swingx(p, 60, 0.35), gated)
print("ungated swingx rows:", int(theirs.fillna(False).to_numpy(dtype=bool).sum()),
      "-> gated:", int(gated.fillna(False).to_numpy(dtype=bool).sum()))
