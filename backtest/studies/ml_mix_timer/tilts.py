"""The anchor, and the bounded tilt that is the model's entire output.

WHY AN ANCHOR
-------------
The previous study's failure mode (``results/reports/ML_ALLOCATOR_REPORT.md`` §3.1) was
an unanchored model collapsing to equal weight as its training window grew, and
sitting at 11.6% gold through a +71.8% gold year. An unanchored model has to
re-derive the whole portfolio every month from a few hundred observations; the
low-variance answer is "hold a bit of everything", and it took that answer.

So the model here is not allowed to choose a portfolio. It chooses a *deviation*
from one, and the deviation is hard-clipped at ``MAX_TILT`` per asset. If the
model has no edge, its tilts are noise around zero and the book degrades towards
the anchor -- the champion static mix -- rather than towards equal weight. The
downside is bounded by construction, which is the point: it converts "does ML
beat the champion" from an open-ended bet into a measurable increment.

THE ANCHOR ITSELF
-----------------
``wf_gold_overlay_ext`` walk-forwards a single knob, the static gold weight, and
its blind-window folds chose: 0.4 (2020), 0.4, 0.4, 0.4, 0.4, 0.5 (2025), 0.5
(2026). A live investor standing at the end of 2019 would have taken the fold-4
choice, **0.40 gold / 0.60 equity**, and 0.40 stayed the choice for five of the
seven blind years. That is the anchor.

``PRIMARY`` moves five points of the equity leg into cash, giving the model a
small liquidity bucket it can tilt out of as well as into. ``SIXTY_FORTY`` is
the undiluted champion mix and the number the prior report published (23.28%
CAGR, Sharpe 1.462). Both are run and both are reported, so no part of the
verdict can rest on which anchor was picked.
"""

from __future__ import annotations

import numpy as np

from assets import ASSETS

# Maximum absolute shift, in portfolio weight, the model may apply to any one
# asset in any one month. Fixed a priori; never tuned on any window.
MAX_TILT = 0.15

ANCHORS: dict[str, dict[str, float]] = {
    "primary": {"equity": 0.55, "gold": 0.40, "gilt": 0.00, "cash": 0.05},
    "sixty_forty": {"equity": 0.60, "gold": 0.40, "gilt": 0.00, "cash": 0.00},
}


def anchor_vector(name: str) -> np.ndarray:
    weights = ANCHORS[name]
    vec = np.array([weights[a] for a in ASSETS], dtype=float)
    if not np.isclose(vec.sum(), 1.0):
        raise ValueError(f"anchor {name!r} does not sum to 1: {vec.sum()}")
    if (vec < 0).any():
        raise ValueError(f"anchor {name!r} has a negative weight")
    return vec


def tilt_bounds(
    anchor: np.ndarray, available: np.ndarray, max_tilt: float = MAX_TILT
) -> tuple[np.ndarray, np.ndarray]:
    """Per-asset ``(lo, hi)`` for the tilt.

    Bounded by ``±max_tilt``, by non-negativity of the resulting weight, and by
    availability: an asset that does not exist yet is pinned to weight zero.
    """
    lo = np.maximum(-max_tilt, -anchor)
    hi = np.minimum(max_tilt, 1.0 - anchor)
    lo = np.where(available, lo, -anchor)
    hi = np.where(available, hi, -anchor)
    return lo, hi


def project_tilt(
    raw: np.ndarray, lo: np.ndarray, hi: np.ndarray, tol: float = 1e-15
) -> np.ndarray:
    """Euclidean projection of ``raw`` onto ``{sum(t)=0, lo <= t <= hi}``.

    The projection has the closed form ``t_i = clip(raw_i - theta, lo_i, hi_i)``
    for the unique ``theta`` making the sum zero; ``sum`` is non-increasing in
    ``theta``, so a bisection finds it exactly. Feasibility is guaranteed
    because ``lo <= 0 <= hi`` elementwise, so ``t = 0`` is always admissible.
    """
    if (lo > hi + tol).any():
        raise ValueError("infeasible tilt bounds")
    if np.allclose(lo, hi):
        return lo.copy()

    clipped = np.clip(raw, lo, hi)
    if abs(clipped.sum()) < 1e-15:
        return clipped

    def total(theta: float) -> float:
        return float(np.clip(raw - theta, lo, hi).sum())

    span = float(np.abs(raw).max() + np.abs(hi).max() + np.abs(lo).max() + 1.0)
    left, right = -span, span
    if total(left) < 0 or total(right) > 0:
        raise ValueError("bisection bracket does not straddle zero")
    for _ in range(200):
        mid = 0.5 * (left + right)
        if total(mid) > 0:
            left = mid
        else:
            right = mid
        if right - left < tol:
            break
    return np.clip(raw - 0.5 * (left + right), lo, hi)


def apply_tilt(
    raw: np.ndarray,
    anchor: np.ndarray,
    available: np.ndarray,
    max_tilt: float = MAX_TILT,
) -> tuple[np.ndarray, np.ndarray, bool]:
    """Turn a raw model tilt into a legal weight vector.

    Returns ``(weights, tilt, clipped)`` where ``clipped`` says whether any
    coordinate landed on its ``±max_tilt`` boundary -- the diagnostic that tells
    us if the model wants to be unanchored (always clipped) or has no conviction
    (never clipped).
    """
    lo, hi = tilt_bounds(anchor, available, max_tilt)
    tilt = project_tilt(raw, lo, hi)
    weights = anchor + tilt

    if abs(weights.sum() - 1.0) > 1e-9:
        raise AssertionError(f"weights do not sum to 1: {weights.sum()}")
    if (weights < -1e-12).any():
        raise AssertionError(f"negative weight: {weights}")
    if (np.abs(tilt) > max_tilt + 1e-9).any():
        raise AssertionError(f"tilt exceeded the clip: {tilt}")
    if (weights[~available] > 1e-12).any():
        raise AssertionError("weight assigned to an unavailable asset")

    at_bound = np.isclose(np.abs(tilt), max_tilt, atol=1e-9) & available
    return np.clip(weights, 0.0, 1.0), tilt, bool(at_bound.any())
