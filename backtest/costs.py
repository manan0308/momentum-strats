"""Itemised Indian equity-delivery transaction costs.

Two models share one interface:

``groww``
    Per-order Groww delivery charges, itemised. Because brokerage is capped in
    rupees and the DP charge is a flat rupee fee, the cost of an order is *not*
    a constant fraction of its value — a ₹5,000 order pays far more in bps than
    a ₹5,00,000 one. Callers therefore have to supply real order values, which
    is what the engine's ``--capital`` base exists for.

``flat``
    A single symmetric bps charge per side, i.e. the engine's original behaviour.

Reconciliation with ``REPO/strategies/columbia/code/costs.py``
------------------------------------------------------------
That module quotes ~13.1 bps per side for Groww delivery. This one produces
~14.7 bps per side on ₹1,00,000 orders. Both are right about what they model;
the difference is entirely these two choices, and this module is the more
conservative of the two:

1. **Brokerage on both legs.** The reference folds ₹20 brokerage + ₹20 DP into a
   single ₹40 round-trip lump. Groww actually charges ``min(₹20, 0.1%)`` per
   *executed order*, so a round trip pays brokerage twice (₹20 + ₹20) plus ₹20
   DP on the sell — ₹60, not ₹40. Worth ~1 bp per side at ₹1 lakh.
2. **GST base.** The reference applies 18% GST to the exchange transaction
   charge alone. GST applies to brokerage and the DP charge as well (but not to
   STT or stamp duty, which are taxes). Worth ~0.5 bp per side.

STT dominates either way: 10 of the ~14.7 bps per side is the 0.1% delivery STT,
which no broker choice can avoid.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from typing import Final, Literal

BPS: Final[float] = 1e4
Side = Literal["buy", "sell"]

COST_COMPONENTS: Final[tuple[str, ...]] = (
    "brokerage",
    "stt",
    "stamp",
    "exchange_txn",
    "sebi",
    "ipft",
    "dp",
    "gst",
    "flat_bps",
)


@dataclass(frozen=True)
class OrderCost:
    """Itemised cost of one executed order, in rupees."""

    brokerage: float = 0.0
    stt: float = 0.0
    stamp: float = 0.0
    exchange_txn: float = 0.0
    sebi: float = 0.0
    ipft: float = 0.0
    dp: float = 0.0
    gst: float = 0.0
    flat_bps: float = 0.0

    @property
    def total(self) -> float:
        return sum(getattr(self, f.name) for f in fields(self))

    def __add__(self, other: "OrderCost") -> "OrderCost":
        return OrderCost(
            **{f.name: getattr(self, f.name) + getattr(other, f.name) for f in fields(self)}
        )

    def scaled(self, factor: float) -> "OrderCost":
        return replace(self, **{f.name: getattr(self, f.name) * factor for f in fields(self)})

    def as_dict(self) -> dict[str, float]:
        return {f.name: float(getattr(self, f.name)) for f in fields(self)}

    @classmethod
    def zero(cls) -> "OrderCost":
        return cls()


class CostModel:
    """Interface: rupee cost of executing one order of ``value_inr``."""

    name: str = "abstract"

    def order_cost(self, value_inr: float, side: Side) -> OrderCost:
        raise NotImplementedError

    def effective_bps(self, value_inr: float, side: Side) -> float:
        """Cost of one order expressed in bps of its own value."""
        if value_inr <= 0.0:
            return 0.0
        return self.order_cost(value_inr, side).total / value_inr * BPS

    def round_trip_bps(self, value_inr: float) -> float:
        """Buy + sell cost in bps of one side's value."""
        if value_inr <= 0.0:
            return 0.0
        both = self.order_cost(value_inr, "buy").total + self.order_cost(value_inr, "sell").total
        return both / value_inr * BPS


class GrowwDeliveryCosts(CostModel):
    """Groww delivery-equity charges on NSE, itemised per order.

    Rates as of March 2026. Brokerage is ``min(₹20, 0.1% of value)`` with a ₹5
    floor, subject to the 2.5%-of-order regulatory cap, and is charged on both
    legs. STT is 0.1% on both legs for delivery. Stamp duty is buy-side only.
    The male-account DP charge is ₹20 on sells (₹16.5 broker + ₹3.5
    depository); below ₹100 Groww waives its part but the ₹3.5 depository
    debit remains. GST at 18% applies to the
    service charges (brokerage, exchange, SEBI, IPFT, DP) but not to STT or
    stamp duty, which are taxes rather than services.
    """

    name = "groww"

    BROKERAGE_RATE: Final[float] = 0.001
    BROKERAGE_CAP: Final[float] = 20.0
    BROKERAGE_FLOOR: Final[float] = 5.0
    BROKERAGE_REGULATORY_CAP_RATE: Final[float] = 0.025
    STT_RATE: Final[float] = 0.001
    STAMP_RATE: Final[float] = 0.00015
    # NSE/FA/73061: from 2026-03-01 the old ₹297 + ₹10 IPFT per crore
    # became ₹306.99 + ₹0.01.  The combined outflow is unchanged at ₹307.
    EXCHANGE_TXN_RATE: Final[float] = 0.000030699
    SEBI_RATE: Final[float] = 0.000001
    IPFT_RATE: Final[float] = 0.000000001
    DP_CHARGE: Final[float] = 20.0
    DP_DEPOSITORY_ONLY: Final[float] = 3.5
    DP_MIN_VALUE: Final[float] = 100.0
    GST_RATE: Final[float] = 0.18

    def order_cost(self, value_inr: float, side: Side) -> OrderCost:
        if side not in ("buy", "sell"):
            raise ValueError(f"side must be 'buy' or 'sell', got {side!r}")
        value = float(value_inr)
        if value <= 0.0:
            return OrderCost.zero()
        # round(, 6) keeps each component exact at paisa scale despite binary
        # float rates (0.00015 * 100000 -> 14.999999999999998 without it)
        quoted = max(
            self.BROKERAGE_FLOOR,
            min(self.BROKERAGE_CAP, self.BROKERAGE_RATE * value),
        )
        brokerage = round(min(quoted, self.BROKERAGE_REGULATORY_CAP_RATE * value), 6)
        stt = round(self.STT_RATE * value, 6)
        stamp = round(self.STAMP_RATE * value, 6) if side == "buy" else 0.0
        exchange_txn = round(self.EXCHANGE_TXN_RATE * value, 6)
        sebi = round(self.SEBI_RATE * value, 6)
        ipft = round(self.IPFT_RATE * value, 6)
        dp = 0.0
        if side == "sell":
            dp = self.DP_CHARGE if value >= self.DP_MIN_VALUE else self.DP_DEPOSITORY_ONLY
        gst = round(self.GST_RATE * (brokerage + exchange_txn + sebi + ipft + dp), 6)
        return OrderCost(
            brokerage=brokerage,
            stt=stt,
            stamp=stamp,
            exchange_txn=exchange_txn,
            sebi=sebi,
            ipft=ipft,
            dp=dp,
            gst=gst,
        )


class FlatBpsCosts(CostModel):
    """A single symmetric bps charge per side, value-proportional."""

    name = "flat"

    def __init__(self, cost_bps: float) -> None:
        if cost_bps < 0.0:
            raise ValueError("cost_bps must be >= 0")
        self.cost_bps = float(cost_bps)

    def order_cost(self, value_inr: float, side: Side) -> OrderCost:
        if side not in ("buy", "sell"):
            raise ValueError(f"side must be 'buy' or 'sell', got {side!r}")
        value = float(value_inr)
        if value <= 0.0:
            return OrderCost.zero()
        return OrderCost(flat_bps=value * self.cost_bps / BPS)


COST_MODELS: Final[tuple[str, ...]] = ("groww", "flat")


def build_cost_model(name: str, cost_bps: float = 0.0) -> CostModel:
    """Factory used by the configs, which store the model's name not the object."""
    if name == "groww":
        return GrowwDeliveryCosts()
    if name == "flat":
        return FlatBpsCosts(cost_bps)
    raise ValueError(f"unknown cost model {name!r}; expected one of {COST_MODELS}")
