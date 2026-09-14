#!/usr/bin/env python3
"""The panel this study trades: exactly the one every leaderboard row trades.

There is nothing original here on purpose. ``backtest/studies/ml_ranker/data.py`` already
wraps the PIT loader that ``wf_ram15`` and ``wf_csmom_variants`` use, and this
module loads *that* module by path rather than re-implementing it, so a change to
the panel cannot silently apply to one study and not the other.

    prices    canonical data/db/all_market_adjusted.parquet
    universe  point-in-time Nifty 500 membership AND >= 1 cr median turnover
              over a trailing 63 sessions

Loading it by ``importlib`` rather than ``import data`` matters: this package has
its own ``data`` module (this file), and a plain import inside a ``sys.path``
that contains both directories resolves to whichever comes first, which is a
coin flip that would be silently wrong.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Final

BACKTEST_DIR: Final[Path] = Path(__file__).resolve().parents[2]
RANKER_DATA: Final[Path] = BACKTEST_DIR / "studies" / "ml_ranker" / "data.py"


def _load_ranker_data() -> ModuleType:
    if str(BACKTEST_DIR) not in sys.path:
        sys.path.insert(0, str(BACKTEST_DIR))
    spec = importlib.util.spec_from_file_location("ml_ranker_data", RANKER_DATA)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load the shared panel loader from {RANKER_DATA}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["ml_ranker_data"] = module
    spec.loader.exec_module(module)
    return module


_ranker = _load_ranker_data()

Panel = _ranker.Panel
load_panel = _ranker.load_panel
PANEL_START: Final[str] = _ranker.PANEL_START
PANEL_END: Final[str] = _ranker.PANEL_END
WARMUP_START: Final[str] = _ranker.WARMUP_START
