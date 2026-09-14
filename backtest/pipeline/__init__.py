"""The one-pipeline layer: paste a strategy file, get it run, reported and registered.

This package is glue only. It owns no trading rule, no cost model and no
no-lookahead guarantee of its own -- every one of those lives in ``engine.py``,
``data_api.py``, ``all_market_data.py`` and ``wf_family.py``, and this package
calls them. See ``results/record/provenance/PIPELINE.md`` for the quickstart.

    pipeline.contract   the drop-in file contract: load it, validate it
    pipeline.data       one loader call per universe (PIT / all-market bands)
    pipeline.runner     drop-in callable -> engine calls, full period and folds
    pipeline.run        the command line

It is a package rather than four flat modules because ``pipeline/data.py`` would
otherwise collide with the repo's top-level ``data/`` directory on ``sys.path``.
"""

__all__ = ["contract", "data", "runner"]
