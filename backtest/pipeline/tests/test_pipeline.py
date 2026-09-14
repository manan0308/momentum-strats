"""Tests for the drop-in pipeline: the contract, the adapters, the data facade.

Run with pytest from anywhere:

    python3 -m pytest backtest/pipeline/tests -q

The two tests that matter most are the equivalence ones at the bottom. The whole
premise of this layer is that it is glue -- that a strategy written as a drop-in
computes the same thing as the same strategy written the repo's older way. If
those two drift, every number the pipeline prints is suspect, and no amount of
contract checking upstream would notice.

They are deliberately cheap: both compare the drop-in's own callable against the
study module's on a small slice of real data, so they run in seconds and need no
backtest. The expensive end-to-end check (the walk-forward reproducing
``outputs/wf_mom_lowvol`` bit for bit) is documented in results/record/provenance/PIPELINE.md as a command,
because a five-minute test does not belong in a suite that has to stay runnable.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

_HERE = Path(__file__).resolve().parent
_BACKTEST = _HERE.parent.parent
_REPO = _BACKTEST.parent
for _path in (str(_BACKTEST), str(_REPO)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from pipeline.contract import ContractError, load_dropin  # noqa: E402
from pipeline.data import (  # noqa: E402
    ALL_MARKET_UNIVERSES, DEFAULTS, UNIVERSES, expand_universe_arg,
)
from pipeline.runner import signal_fn_for, weight_fn_for  # noqa: E402

# One folder per strategy, each holding its own `strategy.py`; the copy-me
# template sits beside them rather than inside a folder of its own.
STRATEGIES = _REPO / "strategies"
TEMPLATE = STRATEGIES / "_template.py"
MOM_LOWVOL = STRATEGIES / "momentum_low_volatility" / "strategy.py"
DONCHIAN = STRATEGIES / "donchian_weekly_breakout" / "strategy.py"


# --------------------------------------------------------------------------- #
# fixtures: a tiny synthetic store, so most tests need no data lake
# --------------------------------------------------------------------------- #
def _synthetic_frame(seed: int, n: int = 700) -> pd.DataFrame:
    """A deterministic price path with enough bars for a 252-day lookback."""
    dates = pd.bdate_range("2019-01-01", periods=n)
    drift = 1.0 + 0.0004 * (seed % 7 - 3)
    close = pd.Series(
        [100.0 * drift**i * (1.0 + 0.01 * ((i * (seed + 1)) % 11 - 5) / 5.0) for i in range(n)],
        index=dates,
    )
    return pd.DataFrame(
        {
            "open": close * 0.995,
            "high": close * 1.01,
            "low": close * 0.985,
            "close": close,
            "volume": 1e6,
        }
    )


@pytest.fixture(scope="module")
def store():
    from data_api import OhlcvStore

    return OhlcvStore({f"SYM{i:02d}": _synthetic_frame(i) for i in range(20)})


@pytest.fixture(scope="module")
def view(store):
    from engine import MarketView

    calendar = store.calendar()
    return MarketView(store, calendar[-1], store.symbols, calendar=calendar)


def write_dropin(tmp_path: Path, body: str, name: str = "probe.py") -> Path:
    path = tmp_path / name
    path.write_text(body, encoding="utf-8")
    return path


# --------------------------------------------------------------------------- #
# the shipped files satisfy their own contract
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("path", [TEMPLATE, MOM_LOWVOL, DONCHIAN])
def test_shipped_dropins_load(path: Path) -> None:
    dropin = load_dropin(path)
    assert dropin.name
    assert dropin.mode in ("portfolio", "event")
    assert dropin.combos(), "every shipped example declares a grid"


def test_template_is_a_working_strategy(view) -> None:
    """The template must actually run, not merely parse.

    A template that only type-checks is a trap: the first thing anyone does is
    copy it, and they would inherit the breakage.
    """
    dropin = load_dropin(TEMPLATE)
    weights = weight_fn_for(dropin, dropin.default_params())(view)
    assert isinstance(weights, pd.Series)
    assert not weights.empty
    assert (weights >= 0.0).all()
    assert weights.sum() <= 1.0 + 1e-9


def test_grid_product_order_is_declaration_order() -> None:
    dropin = load_dropin(MOM_LOWVOL)
    combos = dropin.combos()
    assert len(combos) == 6
    # itertools.product over the declared axes, first axis slowest. This order
    # decides which combo wins an unbreakable tie, so it is part of the contract.
    assert combos[0] == {"top_n": 8, "vol_split": "median"}
    assert combos[1] == {"top_n": 8, "vol_split": "tercile"}
    assert combos[-1] == {"top_n": 25, "vol_split": "tercile"}


def test_default_params_declared_wins_over_first_grid_point() -> None:
    dropin = load_dropin(MOM_LOWVOL)
    assert dropin.default_params() == {"top_n": 15, "vol_split": "median"}


def test_default_params_falls_back_to_first_grid_point(tmp_path: Path) -> None:
    path = write_dropin(
        tmp_path,
        "META = {'name': 'p', 'mode': 'portfolio', 'grid': {'n': [3, 5]}}\n"
        "def build(view, params):\n    return None\n",
    )
    assert load_dropin(path).default_params() == {"n": 3}


def test_tie_break_defaults_to_top_n() -> None:
    assert load_dropin(MOM_LOWVOL).tie_break_axis() == "top_n"
    assert load_dropin(DONCHIAN).tie_break_axis() == "trend_ma"


def test_strategy_with_no_grid_still_runs(tmp_path: Path, view) -> None:
    """No knobs is a legitimate strategy; it just has no walk-forward."""
    path = write_dropin(
        tmp_path,
        "import pandas as pd\n"
        "META = {'name': 'flat', 'mode': 'portfolio'}\n"
        "def build(view, params):\n"
        "    names = list(view.eligible)[:5]\n"
        "    return pd.Series(0.2, index=names)\n",
    )
    dropin = load_dropin(path)
    assert dropin.grid == {}
    assert dropin.default_params() == {}
    assert dropin.combos() == [{}]
    assert dropin.tie_break_axis() is None
    weights = weight_fn_for(dropin, {})(view)
    assert weights.sum() == pytest.approx(1.0)


# --------------------------------------------------------------------------- #
# the event-mode signal cache key
# --------------------------------------------------------------------------- #
def _cache_for(dropin, min_history: int = 1):
    from pipeline.runner import DropinParams, SignalCache

    cache = SignalCache(dropin=dropin, bundle=None, min_history=min_history)  # type: ignore[arg-type]
    return cache, DropinParams


def test_signal_axes_collapse_exit_only_axes() -> None:
    """target_r changes exits, not which bars fire, so it must not split the cache."""
    dropin = load_dropin(DONCHIAN)
    assert dropin.signal_axes() == ("lookback", "trend_ma")
    cache, params_cls = _cache_for(dropin)
    keys = {
        cache.key(params_cls(dict(combo), dropin.label(combo)))
        for combo in dropin.combos()
    }
    assert len(dropin.combos()) == 8
    assert len(keys) == 4, "eight grid points, four distinct signal lists"


def test_without_signal_axes_every_axis_splits_the_cache(tmp_path: Path) -> None:
    """The safe default: no declaration means no assumption."""
    path = write_dropin(
        tmp_path,
        "META = {'name': 'e', 'mode': 'event', 'grid': {'a': [1, 2], 'b': [3, 4]}}\n"
        "def signal(symbol, hist, params):\n    return None\n",
    )
    dropin = load_dropin(path)
    assert dropin.signal_axes() is None
    cache, params_cls = _cache_for(dropin)
    keys = {
        cache.key(params_cls(dict(combo), dropin.label(combo)))
        for combo in dropin.combos()
    }
    assert len(keys) == 4


def test_pipeline_passes_strategy_history_gate_to_loader(monkeypatch, tmp_path: Path) -> None:
    """The strategy's longest feature warm-up becomes an eligibility rule."""
    import argparse
    from pipeline import run as pipeline_run

    path = write_dropin(
        tmp_path,
        "META = {'name': 'history_gate', 'mode': 'portfolio', 'min_history': 253}\n"
        "def build(view, params):\n"
        "    import pandas as pd\n"
        "    return pd.Series(dtype=float)\n",
    )
    dropin = load_dropin(path)
    seen: dict[str, int] = {}

    def fake_loader(_universe, _start, _end, **kwargs):
        seen["min_history_days"] = kwargs["min_history_days"]
        raise RuntimeError("stop after loader contract")

    monkeypatch.setattr(pipeline_run, "get_universe_loader", fake_loader)
    args = argparse.Namespace(
        start="2020-01-01", end="2021-01-01", glitch_filter=False,
        causal_glitch_filter=False, glitch_threshold_pct=50.0,
        legacy_pit_prices=False, ca_risk_policy="canonical",
    )
    with pytest.raises(RuntimeError, match="loader contract"):
        pipeline_run.run_universe(dropin, "top500", args, object())
    assert seen == {"min_history_days": 253}


def test_signal_axes_must_name_real_axes(tmp_path: Path) -> None:
    path = write_dropin(
        tmp_path,
        "META = {'name': 'e', 'mode': 'event', 'grid': {'a': [1]}, 'signal_axes': ['z']}\n"
        "def signal(symbol, hist, params):\n    return None\n",
    )
    with pytest.raises(ContractError, match="signal_axes"):
        load_dropin(path)


def test_signal_axes_is_event_mode_only(tmp_path: Path) -> None:
    path = write_dropin(
        tmp_path,
        "META = {'name': 'p', 'mode': 'portfolio', 'grid': {'a': [1]}, 'signal_axes': ['a']}\n"
        "def build(view, params):\n    return None\n",
    )
    with pytest.raises(ContractError, match="event mode only"):
        load_dropin(path)


# --------------------------------------------------------------------------- #
# the contract rejects what it should
# --------------------------------------------------------------------------- #
def test_missing_meta_is_rejected(tmp_path: Path) -> None:
    path = write_dropin(tmp_path, "def build(view, params):\n    return None\n")
    with pytest.raises(ContractError, match="no META"):
        load_dropin(path)


def test_missing_callable_is_rejected(tmp_path: Path) -> None:
    path = write_dropin(tmp_path, "META = {'name': 'p', 'mode': 'portfolio'}\n")
    with pytest.raises(ContractError, match="build"):
        load_dropin(path)


def test_event_mode_needs_signal_not_build(tmp_path: Path) -> None:
    path = write_dropin(
        tmp_path,
        "META = {'name': 'p', 'mode': 'event'}\ndef build(view, params):\n    return None\n",
    )
    with pytest.raises(ContractError, match="signal"):
        load_dropin(path)


def test_unknown_meta_key_is_rejected(tmp_path: Path) -> None:
    """A typo in META must be loud.

    A silently ignored ``rebalanc`` or ``grd`` would change what the run does
    while looking exactly like a run that did what was asked.
    """
    path = write_dropin(
        tmp_path,
        "META = {'name': 'p', 'mode': 'portfolio', 'rebalanc': 'weekly'}\n"
        "def build(view, params):\n    return None\n",
    )
    with pytest.raises(ContractError, match="unknown key"):
        load_dropin(path)


def test_bad_rebalance_is_rejected(tmp_path: Path) -> None:
    path = write_dropin(
        tmp_path,
        "META = {'name': 'p', 'mode': 'portfolio', 'rebalance': 'daily'}\n"
        "def build(view, params):\n    return None\n",
    )
    with pytest.raises(ContractError, match="rebalance"):
        load_dropin(path)


def test_empty_grid_axis_is_rejected(tmp_path: Path) -> None:
    path = write_dropin(
        tmp_path,
        "META = {'name': 'p', 'mode': 'portfolio', 'grid': {'n': []}}\n"
        "def build(view, params):\n    return None\n",
    )
    with pytest.raises(ContractError, match="non-empty list"):
        load_dropin(path)


def test_tie_break_must_name_a_real_axis(tmp_path: Path) -> None:
    path = write_dropin(
        tmp_path,
        "META = {'name': 'p', 'mode': 'portfolio', 'grid': {'n': [1]}, 'tie_break': 'k'}\n"
        "def build(view, params):\n    return None\n",
    )
    with pytest.raises(ContractError, match="tie_break"):
        load_dropin(path)


def test_default_params_off_the_grid_is_rejected(tmp_path: Path) -> None:
    """The full run and the folds must be running the same strategy."""
    path = write_dropin(
        tmp_path,
        "META = {'name': 'p', 'mode': 'portfolio', 'grid': {'n': [1]}, "
        "'default_params': {'n': 1, 'stray': 9}}\n"
        "def build(view, params):\n    return None\n",
    )
    with pytest.raises(ContractError, match="not grid axes"):
        load_dropin(path)


def test_default_params_must_cover_grid_and_use_grid_values(tmp_path: Path) -> None:
    missing = write_dropin(
        tmp_path,
        "META = {'name': 'p', 'mode': 'portfolio', 'grid': {'n': [1], 'gate': [True]}, "
        "'default_params': {'n': 1}}\n"
        "def build(view, params):\n    return None\n",
        "missing.py",
    )
    with pytest.raises(ContractError, match="missing grid axis"):
        load_dropin(missing)
    off_grid = write_dropin(
        tmp_path,
        "META = {'name': 'p', 'mode': 'portfolio', 'grid': {'n': [1, 2]}, "
        "'default_params': {'n': 3}}\n"
        "def build(view, params):\n    return None\n",
        "off_grid.py",
    )
    with pytest.raises(ContractError, match="not present"):
        load_dropin(off_grid)


def test_result_metadata_is_exposed_and_reserved_keys_are_rejected(tmp_path: Path) -> None:
    labelled = write_dropin(
        tmp_path,
        "META = {'name': 'labelled', 'mode': 'portfolio'}\n"
        "def build(view, params):\n    return None\n"
        "def result_metadata():\n"
        "    return {'data_posture': 'noncausal-research', "
        "'sector_data_posture': 'official-pit-with-static-unsynced-fallback'}\n",
        "labelled.py",
    )
    assert load_dropin(labelled).result_metadata() == {
        "data_posture": "noncausal-research",
        "sector_data_posture": "official-pit-with-static-unsynced-fallback",
    }

    collision = write_dropin(
        tmp_path,
        "META = {'name': 'collision', 'mode': 'portfolio'}\n"
        "def build(view, params):\n    return None\n"
        "def result_metadata():\n    return {'run_type': 'mislabelled'}\n",
        "collision.py",
    )
    with pytest.raises(ContractError, match="cannot override"):
        load_dropin(collision)


def test_unsafe_name_is_rejected(tmp_path: Path) -> None:
    """The name becomes a directory under backtest/outputs."""
    path = write_dropin(
        tmp_path,
        "META = {'name': '../escape', 'mode': 'portfolio'}\n"
        "def build(view, params):\n    return None\n",
    )
    with pytest.raises(ContractError, match="filename-safe"):
        load_dropin(path)


def test_import_error_names_the_file(tmp_path: Path) -> None:
    path = write_dropin(tmp_path, "raise RuntimeError('boom')\n")
    with pytest.raises(ContractError, match="raised on import"):
        load_dropin(path)


# --------------------------------------------------------------------------- #
# the adapters check what the engine would only notice later
# --------------------------------------------------------------------------- #
def test_build_returning_a_non_series_is_rejected(tmp_path: Path, view) -> None:
    path = write_dropin(
        tmp_path,
        "META = {'name': 'p', 'mode': 'portfolio'}\n"
        "def build(view, params):\n    return {'A': 0.5}\n",
    )
    dropin = load_dropin(path)
    with pytest.raises(ContractError, match="must return a pandas Series"):
        weight_fn_for(dropin, {})(view)


def test_build_returning_none_means_hold_nothing(tmp_path: Path, view) -> None:
    path = write_dropin(
        tmp_path,
        "META = {'name': 'p', 'mode': 'portfolio'}\n"
        "def build(view, params):\n    return None\n",
    )
    out = weight_fn_for(load_dropin(path), {})(view)
    assert isinstance(out, pd.Series) and out.empty


def test_signal_missing_stop_is_rejected(tmp_path: Path, store) -> None:
    path = write_dropin(
        tmp_path,
        "META = {'name': 'p', 'mode': 'event'}\n"
        "def signal(symbol, hist, params):\n    return {'trigger': 100.0}\n",
    )
    dropin = load_dropin(path)
    hist = store.frame("SYM00")
    with pytest.raises(ContractError, match="missing \\['stop'\\]"):
        signal_fn_for(dropin, {})("SYM00", hist)


def test_signal_unknown_key_is_rejected(tmp_path: Path, store) -> None:
    path = write_dropin(
        tmp_path,
        "META = {'name': 'p', 'mode': 'event'}\n"
        "def signal(symbol, hist, params):\n"
        "    return {'trigger': 100.0, 'stop': 90.0, 'size': 3}\n",
    )
    dropin = load_dropin(path)
    with pytest.raises(ContractError, match="unknown key"):
        signal_fn_for(dropin, {})("SYM00", store.frame("SYM00"))


def test_signal_stop_above_trigger_is_rejected(tmp_path: Path, store) -> None:
    """The engine's own guard, surfaced at the point the dict becomes a Signal."""
    path = write_dropin(
        tmp_path,
        "META = {'name': 'p', 'mode': 'event'}\n"
        "def signal(symbol, hist, params):\n"
        "    return {'trigger': 90.0, 'stop': 100.0}\n",
    )
    dropin = load_dropin(path)
    with pytest.raises(ValueError, match="stop must sit below trigger"):
        signal_fn_for(dropin, {})("SYM00", store.frame("SYM00"))


def test_signal_date_is_the_last_bar(tmp_path: Path, store) -> None:
    """A drop-in never supplies its own date, so it cannot mis-stamp one."""
    path = write_dropin(
        tmp_path,
        "META = {'name': 'p', 'mode': 'event'}\n"
        "def signal(symbol, hist, params):\n"
        "    return {'trigger': 100.0, 'stop': 90.0}\n",
    )
    hist = store.frame("SYM00")
    out = signal_fn_for(load_dropin(path), {})("SYM00", hist)
    assert out is not None and out.signal_date == hist.index[-1]


# --------------------------------------------------------------------------- #
# the data facade
# --------------------------------------------------------------------------- #
def test_every_universe_declares_dates() -> None:
    assert set(DEFAULTS) == set(UNIVERSES)
    for name, defaults in DEFAULTS.items():
        assert pd.Timestamp(defaults.warmup_start) <= pd.Timestamp(defaults.train_start), name
        assert pd.Timestamp(defaults.train_start) < pd.Timestamp(defaults.first_test_start), name
        assert pd.Timestamp(defaults.first_test_start) < pd.Timestamp(defaults.end), name


def test_all_expands_to_every_universe() -> None:
    assert expand_universe_arg("all") == list(ALL_MARKET_UNIVERSES)
    assert ALL_MARKET_UNIVERSES == ("top500", "top750", "top1000")
    assert expand_universe_arg("nifty500") == ["nifty500"]


def test_unknown_universe_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown universe"):
        expand_universe_arg("nifty50")


def test_all_market_boundaries_come_from_the_canonical_long_panel() -> None:
    assert DEFAULTS["top500"].warmup_start == "1994-11-03"
    assert DEFAULTS["top500"].train_start == "1995-05-31"
    assert DEFAULTS["top750"].train_start == "2004-07-30"
    assert DEFAULTS["top1000"].train_start == "2007-01-31"


def test_early_all_market_start_fails_with_widest_accurate_alternative(
    monkeypatch,
) -> None:
    import pipeline.data as data

    def must_not_load(*_args, **_kwargs):  # pragma: no cover - refusal assertion
        raise AssertionError("data load ran before universe-boundary validation")

    monkeypatch.setattr(data, "_load_all_market", must_not_load)
    with pytest.raises(
        ValueError,
        match=r"top1000 is accurate only from 2007-01-31.*Use top750.*2004-07-30",
    ):
        data.get_universe_loader(
            "top1000", "2005-01-01", "2010-01-01", verbose=False
        )


def test_top500_before_1995_refuses_instead_of_silently_shrinking(monkeypatch) -> None:
    import pipeline.data as data

    monkeypatch.setattr(
        data,
        "_load_all_market",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("data load ran before universe-boundary validation")
        ),
    )
    with pytest.raises(ValueError, match="No supported synthetic liquidity universe"):
        data.get_universe_loader(
            "top500", "1995-01-01", "2000-01-01", verbose=False
        )


def test_validate_only_preflights_universe_boundary(capsys) -> None:
    from pipeline.run import main

    assert main(
        [
            str(MOM_LOWVOL),
            "--universe",
            "top1000",
            "--start",
            "2005-01-01",
            "--end",
            "2010-01-01",
            "--validate-only",
        ]
    ) == 2
    error = capsys.readouterr().err
    assert "top1000 is accurate only from 2007-01-31" in error
    assert "Use top750, which is accurate from 2004-07-30" in error


@pytest.mark.parametrize(
    ("flag", "value"),
    [("--train-start", "2005-01-01"), ("--first-test-start", "2005-01-01")],
)
def test_validate_only_preflights_explicit_fold_boundaries(
    capsys, flag: str, value: str,
) -> None:
    from pipeline.run import main

    assert main(
        [
            str(MOM_LOWVOL),
            "--universe", "top1000",
            "--start", "2010-01-01",
            flag, value,
            "--end", "2012-01-01",
            "--validate-only",
        ]
    ) == 2
    assert "top1000 is accurate only from 2007-01-31" in capsys.readouterr().err


def test_narrowed_all_market_start_still_loads_canonical_warmup(monkeypatch) -> None:
    import pipeline.data as data

    seen: dict[str, pd.Timestamp] = {}

    class FakeStore:
        def __len__(self):
            return 7

    class FakeGate:
        pass

    def fake_build(universe, start, end, **kwargs):
        seen["start"] = pd.Timestamp(start)
        return FakeStore(), FakeGate()

    monkeypatch.setattr(data, "build_all_market_panel", fake_build)
    _, _, _, coverage, _ = data._load_all_market(  # noqa: SLF001 - regression boundary
        "top500", "2020-01-01", "2020-03-31", DEFAULTS["top500"], 1.0, 63, False
    )
    assert seen["start"] == pd.Timestamp("1994-11-03")
    assert coverage["run_start"] == "2020-01-01"
    assert coverage["loaded_from"] == "1994-11-03"


def test_pipeline_default_is_canonical_top500() -> None:
    from pipeline.run import build_arg_parser

    args = build_arg_parser().parse_args([str(MOM_LOWVOL), "--validate-only"])
    assert args.universe == "top500"


def test_pipeline_help_and_table_use_honest_walkforward_wording(capsys) -> None:
    from types import SimpleNamespace

    from pipeline.run import build_arg_parser, print_table

    help_text = build_arg_parser().format_help()
    assert "fold-causal, research-selected" in help_text
    assert "blind protocol" not in help_text
    print_table(
        SimpleNamespace(name="probe", mode="portfolio", path=Path("probe.py")),
        [
            {
                "universe": "top500",
                "window": "2017-01-02..2026-07-24",
                "blind": {
                    "cagr_pct": 1.0,
                    "sharpe": 0.1,
                    "max_drawdown_pct": -2.0,
                    "seconds": 0.0,
                    "out_dir": Path("dropin_probe_top500_wf"),
                },
            }
        ],
    )
    output = capsys.readouterr().out
    assert "WF est = fold-causal, research-selected walk-forward estimate" in output
    assert "not an untouched holdout" in output
    assert "blind =" not in output


def test_pipeline_exposes_causal_glitch_filter_as_a_separate_mode() -> None:
    from pipeline.run import build_arg_parser

    args = build_arg_parser().parse_args(
        [str(MOM_LOWVOL), "--causal-glitch-filter", "--glitch-threshold-pct", "55"]
    )
    assert args.causal_glitch_filter is True
    assert args.glitch_filter is False
    assert args.glitch_threshold_pct == 55.0


def test_pipeline_rejects_both_glitch_filter_modes() -> None:
    from pipeline.run import main

    assert main(
        [
            str(MOM_LOWVOL),
            "--validate-only",
            "--glitch-filter",
            "--causal-glitch-filter",
        ]
    ) == 2


def test_pipeline_causal_glitch_gate_keeps_earlier_dates(monkeypatch) -> None:
    from data_api import OhlcvStore, Universe
    from pipeline import data

    dates = pd.bdate_range("2020-01-01", periods=7)
    close = pd.Series([100.0, 101.0, 102.0, 103.0, 40.0, 41.0, 42.0], index=dates)
    frame = pd.DataFrame(
        {
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": 1_000_000.0,
        }
    )
    store = OhlcvStore({"FUTURE_BAD": frame})

    def fake_load(*_args, **_kwargs):
        return store, Universe(store), "synthetic", {"glitch_dropped": []}, ()

    monkeypatch.setattr(data, "_load_all_market", fake_load)
    bundle = data.get_universe_loader(
        "top500",
        str(dates[0].date()),
        str(dates[-1].date()),
        causal_glitch_filter=True,
        verbose=False,
    )

    assert bundle.universe.is_eligible("FUTURE_BAD", dates[3])
    assert not bundle.universe.is_eligible("FUTURE_BAD", dates[4])
    assert bundle.coverage["glitch_filter_mode"] == "causal"
    assert bundle.coverage["glitch_quarantined"] == ["FUTURE_BAD"]


def test_pipeline_whole_window_glitch_filter_remains_fail_closed(monkeypatch) -> None:
    from data_api import OhlcvStore, Universe
    from pipeline import data

    frame = _synthetic_frame(1, n=10)
    store = OhlcvStore({"BAD": frame})

    def fake_load(*_args, **_kwargs):
        return store, Universe(store), "synthetic", {"glitch_dropped": []}, ()

    monkeypatch.setattr(data, "_load_all_market", fake_load)
    with pytest.raises(ValueError, match="noncausal"):
        data.get_universe_loader(
            "top500",
            str(frame.index[0].date()),
            str(frame.index[-1].date()),
            glitch_filter=True,
            verbose=False,
        )


def test_walkforward_only_rejects_a_strategy_without_a_grid(tmp_path: Path) -> None:
    from pipeline.run import main

    strategy = write_dropin(
        tmp_path,
        "META = {'name': 'fixed', 'mode': 'portfolio'}\n"
        "def build(view, params):\n    return None\n",
    )
    assert main([str(strategy), "--mode", "walkforward"]) == 2


def test_event_schedule_uses_causal_signal_rows_and_one_continuous_engine_run(
    tmp_path: Path, monkeypatch
) -> None:
    """Each fold contributes only its own signals; a live trade crosses the boundary."""
    import pipeline.runner as runner
    import wf_family
    from data_api import OhlcvStore, Universe
    from pipeline.data import UniverseBundle

    dates = pd.bdate_range("2024-01-01", periods=6)
    flat = pd.DataFrame(
        {
            "open": 100.0,
            "high": 100.0,
            "low": 100.0,
            "close": 100.0,
            "volume": 1_000_000.0,
        },
        index=dates,
    )
    price_store = OhlcvStore({"OLD": flat, "NEW": flat})
    universe = Universe(price_store)
    bundle = UniverseBundle(
        name="top500",
        store=price_store,
        universe=universe,
        sessions=dates,
        label="synthetic",
        price_source="synthetic",
        defaults=DEFAULTS["top500"],
        start=str(dates[0].date()),
        end=str(dates[-1].date()),
        coverage={},
        load_seconds=0.0,
    )
    strategy = write_dropin(
        tmp_path,
        "META = {'name': 'scheduled_event', 'mode': 'event', "
        "'grid': {'tag': ['old', 'new']}}\n"
        "def signal(symbol, hist, params):\n    return None\n",
    )
    dropin = load_dropin(strategy)

    class FakeSignalCache:
        def signals(self, params):
            tag = params.values["tag"]
            return pd.DataFrame(
                [
                    {"signal_date": dates[0], "symbol": "OLD", "trigger": 99.0,
                     "stop": 90.0, "reason": f"{tag}-first"},
                    {"signal_date": dates[3], "symbol": "NEW", "trigger": 99.0,
                     "stop": 90.0, "reason": f"{tag}-second"},
                ]
            )

    old = runner.DropinParams(
        {"tag": "old", "max_hold_days": 5, "target_r": 50.0, "slots": 2},
        "old",
    )
    new = runner.DropinParams(
        {
            "tag": "new",
            "max_hold_days": 1,
            "target_r": 50.0,
            "slots": 5,
            "sizing": "risk",
            "risk_per_trade_pct": 1.0,
            "max_stop_pct": 0.20,
            "max_weight": 0.20,
        },
        "new",
    )
    schedule = [
        wf_family.ScheduledParams(old, dates[0], dates[2]),
        wf_family.ScheduledParams(new, dates[3], dates[-1]),
    ]
    calls = 0
    real_run = runner.run_event_backtest

    def counted_run(*args, **kwargs):
        nonlocal calls
        calls += 1
        return real_run(*args, **kwargs)

    monkeypatch.setattr(runner, "run_event_backtest", counted_run)
    result = runner.run_event_schedule(
        dropin,
        bundle,
        runner.Costs(cost_model="flat", cost_bps=0.0, slippage_bps=0.0),
        schedule,
        FakeSignalCache(),  # type: ignore[arg-type]
        dates[0],
        dates[-1],
    )

    assert calls == 1
    assert list(result.signals["reason"]) == ["old-first", "new-second"]
    trades = result.trades_detail.set_index("symbol")
    assert trades.at["OLD", "exit_date"] == str(dates[-1].date())
    assert trades.at["NEW", "exit_date"] == str(dates[4].date())


# --------------------------------------------------------------------------- #
# fold dates must follow the window the caller actually asked for
# --------------------------------------------------------------------------- #
def _fake_bundle(name: str, first_session: str, end: str = "2026-07-24"):
    """A bundle stub carrying only what resolve_fold_dates reads."""
    from pipeline.data import UniverseBundle

    return UniverseBundle(
        name=name, store=None, universe=None,  # type: ignore[arg-type]
        sessions=pd.DatetimeIndex([pd.Timestamp(first_session), pd.Timestamp(end)]),
        label="", price_source="", defaults=DEFAULTS[name],
        start=first_session, end=end, coverage={}, load_seconds=0.0,
    )


def test_fold_dates_default_to_the_universe_layout() -> None:
    from pipeline.runner import resolve_fold_dates

    assert resolve_fold_dates(_fake_bundle("nifty500", "2014-01-01")) == (
        "2014-01-01", "2017-01-01"
    )
    assert resolve_fold_dates(_fake_bundle("top500", "2016-01-01")) == (
        "2016-01-01", "2018-01-01"
    )


def test_narrowed_start_moves_the_folds():
    """REGRESSION: --start 2018 used to train from 2014 and test from 2017.

    That is worse than a crash. The caller excluded those years, and the run
    still emitted a 2017 test fold and reported it as their result.
    """
    from pipeline.runner import resolve_fold_dates

    train, test = resolve_fold_dates(_fake_bundle("nifty500", "2018-01-01"))
    assert train == "2018-01-01", "the requested start must not be ignored"
    # nifty500's layout is a three-year initial train, and a narrowed window
    # keeps that shape rather than inventing a different one.
    assert test == "2021-01-01"
    assert pd.Timestamp(test) > pd.Timestamp(train)


def test_narrowed_start_keeps_the_all_market_two_year_train() -> None:
    from pipeline.runner import resolve_fold_dates

    train, test = resolve_fold_dates(_fake_bundle("top750", "2019-01-01"))
    assert (train, test) == ("2019-01-01", "2021-01-01")


def test_explicit_fold_dates_cannot_escape_requested_window() -> None:
    from pipeline.runner import resolve_fold_dates

    with pytest.raises(ValueError, match="precedes requested start"):
        resolve_fold_dates(
            _fake_bundle("nifty500", "2018-01-01"),
            train_start="2015-06-01", first_test_start="2019-03-01",
        )


def test_explicit_fold_date_order_and_end_are_enforced() -> None:
    from pipeline.runner import resolve_fold_dates

    bundle = _fake_bundle("nifty500", "2018-01-01", "2022-01-01")
    with pytest.raises(ValueError, match="must precede"):
        resolve_fold_dates(bundle, train_start="2020-01-01", first_test_start="2019-01-01")
    with pytest.raises(ValueError, match="falls after end"):
        resolve_fold_dates(bundle, train_start="2019-01-01", first_test_start="2023-01-01")


def test_cli_rejects_fold_schedule_before_explicit_start() -> None:
    from pipeline.run import main

    assert main([
        str(MOM_LOWVOL), "--mode", "walkforward", "--universe", "top1000",
        "--start", "2020-01-01", "--train-start", "2007-01-31",
        "--first-test-start", "2012-01-02", "--end", "2026-07-24",
        "--validate-only",
    ]) == 2


@pytest.mark.parametrize(
    ("train_start", "first_test_start"),
    [("2005-01-01", "2010-01-01"), ("2007-01-31", "2005-01-01")],
)
def test_explicit_fold_dates_cannot_precede_all_market_boundary(
    train_start: str, first_test_start: str,
) -> None:
    from pipeline.runner import resolve_fold_dates

    with pytest.raises(ValueError, match="top1000 is accurate only from 2007-01-31"):
        resolve_fold_dates(
            _fake_bundle("top1000", "2007-01-31"),
            train_start=train_start,
            first_test_start=first_test_start,
        )


def test_explicit_fold_dates_accept_all_market_boundary() -> None:
    from pipeline.runner import resolve_fold_dates

    assert resolve_fold_dates(
        _fake_bundle("top1000", "2007-01-31"),
        train_start="2007-01-31",
        first_test_start="2009-01-31",
    ) == ("2007-01-31", "2009-01-31")


def test_widened_start_does_not_reach_before_the_data() -> None:
    """--start 2010 cannot train from 2010: the panel does not go there."""
    from pipeline.runner import resolve_fold_dates

    train, _ = resolve_fold_dates(_fake_bundle("nifty500", "2010-01-01"))
    assert train == "2014-01-01"


# --------------------------------------------------------------------------- #
# equivalence with the study modules -- the tests this layer exists to pass
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("vol_split", ["median", "tercile"])
@pytest.mark.parametrize("top_n", [8, 25])
def test_mom_lowvol_dropin_matches_wf_csmom_variants(view, top_n: int, vol_split: str) -> None:
    """The drop-in's book must equal ``wf_csmom_variants.mom_lowvol_weights``.

    Same date, same eligible set, same parameters. The drop-in re-states the
    rule in its own file rather than importing it, precisely so this test has
    something to catch: if either copy drifts, the published 28.89% row and the
    pipeline stop meaning the same thing.
    """
    import wf_csmom_variants as study

    dropin = load_dropin(MOM_LOWVOL)
    mine = weight_fn_for(dropin, {"top_n": top_n, "vol_split": vol_split})(view)

    features = study.compute_features(view, tuple(view.eligible))
    theirs = study.mom_lowvol_weights(
        features, study.MomLowVolParams(top_n=top_n, vol_split=vol_split)
    )

    assert list(mine.index) == list(theirs.index)
    pd.testing.assert_series_equal(
        mine.sort_index(), theirs.sort_index(), check_names=False, rtol=0, atol=0
    )


def test_donchian_dropin_matches_builtin_strategies(store) -> None:
    """The drop-in's signals must equal ``builtin_strategies.donchian_signal_fn``.

    Checked bar by bar over every symbol and session of the synthetic store, so
    a disagreement about the freshness rule or an off-by-one in the channel
    window shows up as a failing date rather than as a slightly different CAGR
    six months later.
    """
    from builtin_strategies import DonchianParams, donchian_signal_fn

    dropin = load_dropin(DONCHIAN)
    params = {"lookback": 20, "trend_ma": 200, "target_r": 2.0}
    mine = signal_fn_for(dropin, params)
    theirs = donchian_signal_fn(DonchianParams(lookback=20, trend_ma=200))

    compared = 0
    for symbol in store.symbols:
        frame = store.frame(symbol)
        for pos in range(201, len(frame)):
            hist = frame.iloc[: pos + 1]
            a, b = mine(symbol, hist), theirs(symbol, hist)
            assert (a is None) == (b is None), f"{symbol} {hist.index[-1].date()}"
            if a is not None and b is not None:
                assert a.trigger == pytest.approx(b.trigger), f"{symbol} {hist.index[-1].date()}"
                assert a.stop == pytest.approx(b.stop), f"{symbol} {hist.index[-1].date()}"
                assert a.score == pytest.approx(b.score), f"{symbol} {hist.index[-1].date()}"
            compared += 1
    assert compared > 1000, "the synthetic store should exercise thousands of bars"
