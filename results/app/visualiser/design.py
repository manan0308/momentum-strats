"""Design system for the visualiser: tokens, matplotlib theme and HTML shell.

One source of truth for colour, type and spacing so the charts and the page read
as a single product. Matplotlib only, Agg backend, system fonts only, no network
requests of any kind.

Colour roles
------------
accent (deep indigo)  the strategy — the one thing the reader is here for
context greys         benchmarks; separated from each other by dash pattern too,
                      so identity never rests on a grey step alone
positive / negative   sign of a value only, never series identity
diverging ramp        monthly P&L: warm pole, neutral grey midpoint, cool-green
                      pole, with the number printed in every cell

The greys deliberately fail the categorical chroma/lightness checks in the
dataviz palette validator: this is an emphasis palette (highlight one, grey the
rest), not a categorical one. They pass the checks that do apply — CVD
separation, normal-vision separation and 3:1 contrast against white.
"""

from __future__ import annotations

import base64
import html
import math
from pathlib import Path
from typing import Any, Final, Sequence

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402  (must follow the backend selection)
from matplotlib import font_manager  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.ticker import FuncFormatter, LogLocator  # noqa: E402

# --------------------------------------------------------------------------- #
# colour tokens
# --------------------------------------------------------------------------- #

ACCENT: Final[str] = "#4338CA"
ACCENT_DEEP: Final[str] = "#312E81"
ACCENT_WASH: Final[str] = "#EEF0FC"
CONTEXT_GREYS: Final[tuple[str, ...]] = ("#374151", "#6B7280")
CONTEXT_DASHES: Final[tuple[Any, ...]] = ((6, 3), (2, 2), (8, 3, 2, 3), (1, 2))

# Benchmarks carry their own hue rather than a grey step. Indigo is reserved for the
# strategy, so benchmarks take the remaining three slots of the categorical order,
# validated all-pairs by the dataviz palette validator against indigo and each other.
# Three is the honest ceiling: every fifth hue tried failed CVD all-pairs, so a fourth
# benchmark onwards repeats the hues with a dash pattern (composite encoding) instead
# of inventing a colour that colour-blind readers cannot separate.
BENCHMARK_COLORS: Final[tuple[str, ...]] = ("#B45309", "#15803D", "#0891B2")
MAX_DISTINCT_BENCHMARKS: Final[int] = len(BENCHMARK_COLORS)
POSITIVE: Final[str] = "#047857"
NEGATIVE: Final[str] = "#B91C1C"
POSITIVE_WASH: Final[str] = "#E7F3EC"
NEGATIVE_WASH: Final[str] = "#FBEAE8"

INK: Final[str] = "#111827"
INK_SOFT: Final[str] = "#374151"
MUTED: Final[str] = "#6B7280"
FAINT: Final[str] = "#9CA3AF"
SURFACE: Final[str] = "#FFFFFF"
PAGE_BG: Final[str] = "#F5F6F8"
BORDER: Final[str] = "#E4E7EC"
GRID: Final[str] = "#EDEFF2"

# Diverging ramp for monthly P&L: warm pole -> neutral grey -> green pole.
HEATMAP_CMAP: Final[LinearSegmentedColormap] = LinearSegmentedColormap.from_list(
    "pnl_diverging",
    ["#7F1D1D", "#B91C1C", "#E3A19B", "#F3F4F6", "#9CC9AE", "#047857", "#04503A"],
)

# --------------------------------------------------------------------------- #
# type tokens
# --------------------------------------------------------------------------- #

UI_FONT_STACK: Final[str] = (
    '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", '
    "Arial, sans-serif"
)
MONO_FONT_STACK: Final[str] = 'ui-monospace, "SF Mono", Menlo, monospace'

# Matplotlib needs a real installed family, so it cannot resolve the CSS keyword
# -apple-system. These are the CSS stack's own entries in preference order.
CHART_FONT_PREFERENCES: Final[tuple[str, ...]] = (
    "SF Pro Text", "Helvetica Neue", "Segoe UI", "Roboto", "Helvetica",
    "Arial", "DejaVu Sans",
)
CHART_MONO_PREFERENCES: Final[tuple[str, ...]] = (
    "SF Mono", "Menlo", "Monaco", "DejaVu Sans Mono",
)

FIGURE_DPI: Final[int] = 140


def resolve_font(preferences: Sequence[str]) -> str:
    """First installed family from `preferences`; the last entry is the fallback."""
    installed = {face.name for face in font_manager.fontManager.ttflist}
    for family in preferences:
        if family in installed:
            return family
    return preferences[-1]


CHART_FONT: Final[str] = resolve_font(CHART_FONT_PREFERENCES)
CHART_MONO: Final[str] = resolve_font(CHART_MONO_PREFERENCES)


def apply_chart_theme() -> None:
    """Push the design tokens into matplotlib rcParams.

    Called once at import so every figure in the package is themed identically:
    page fonts, hairline solid grid, no top/right spines, no legend frames.
    """
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": [CHART_FONT, "DejaVu Sans"],
            "font.monospace": [CHART_MONO, "DejaVu Sans Mono"],
            "font.size": 10.0,
            "figure.dpi": FIGURE_DPI,
            "savefig.dpi": FIGURE_DPI,
            "figure.facecolor": SURFACE,
            "axes.facecolor": SURFACE,
            "savefig.facecolor": SURFACE,
            "text.color": INK,
            "axes.labelcolor": MUTED,
            "axes.labelsize": 10.0,
            "axes.titlesize": 12.0,
            "axes.titlecolor": INK,
            "axes.titleweight": "semibold",
            "axes.edgecolor": BORDER,
            "axes.linewidth": 0.9,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.axisbelow": True,
            "axes.grid": False,
            "grid.color": GRID,
            "grid.linewidth": 0.9,
            "grid.linestyle": "-",  # never dashed: a dashed grid reads as a threshold
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "xtick.labelsize": 9.5,
            "ytick.labelsize": 9.5,
            "xtick.direction": "out",
            "ytick.direction": "out",
            "xtick.major.size": 0.0,
            "ytick.major.size": 0.0,
            "xtick.minor.size": 0.0,
            "ytick.minor.size": 0.0,
            "xtick.major.pad": 6.0,
            "ytick.major.pad": 5.0,
            "lines.linewidth": 2.0,
            "lines.solid_capstyle": "round",
            "legend.frameon": False,
            "legend.fontsize": 9.5,
            "legend.labelcolor": INK_SOFT,
            "legend.handlelength": 2.4,
            "legend.borderaxespad": 0.0,
        }
    )


apply_chart_theme()


def benchmark_style(index: int) -> dict[str, Any]:
    """Line style for the nth benchmark: its own hue, solid up to three of them."""
    style: dict[str, Any] = {
        "color": BENCHMARK_COLORS[index % MAX_DISTINCT_BENCHMARKS],
        "linewidth": 1.5,
        "solid_capstyle": "round",
    }
    cycle = index // MAX_DISTINCT_BENCHMARKS
    if cycle:  # only past the third benchmark does a dash pattern carry meaning again
        style["dashes"] = CONTEXT_DASHES[(cycle - 1) % len(CONTEXT_DASHES)]
    return style


def strategy_style() -> dict[str, Any]:
    """Line style for the strategy curve."""
    return {"color": ACCENT, "linewidth": 2.1, "solid_capstyle": "round"}


# Comparison mode needs several strategy identities at once. This order is fixed
# and validated all-pairs by the dataviz palette validator (one CVD warning in the
# legal 6-8 band, covered by the legend plus direct end labels). Past four runs the
# hues repeat with a new dash pattern — composite encoding, never a generated hue.
RUN_COLORS: Final[tuple[str, ...]] = ("#4338CA", "#B45309", "#15803D", "#0891B2")


def run_style(index: int) -> dict[str, Any]:
    """Line style for the nth run in comparison mode."""
    style: dict[str, Any] = {
        "color": RUN_COLORS[index % len(RUN_COLORS)],
        "linewidth": 1.9,
        "solid_capstyle": "round",
    }
    cycle = index // len(RUN_COLORS)
    if cycle:
        style["dashes"] = CONTEXT_DASHES[(cycle - 1) % len(CONTEXT_DASHES)]
    return style


# --------------------------------------------------------------------------- #
# figures
# --------------------------------------------------------------------------- #

def new_figure(width: float = 12.0, height: float = 5.6) -> tuple[Figure, Any]:
    """Single-axes figure with a horizontal hairline grid and no chart junk."""
    fig, ax = plt.subplots(figsize=(width, height))
    ax.grid(True, axis="y")
    ax.set_axisbelow(True)
    return fig, ax


def chart_title(ax: Any, title: str, subtitle: str = "") -> None:
    """Left-aligned title, with an optional muted subtitle beneath it."""
    ax.set_title(title, loc="left", pad=18 if subtitle else 10)
    if subtitle:
        ax.text(
            0.0, 1.02, subtitle, transform=ax.transAxes, ha="left", va="bottom",
            fontsize=9.5, color=MUTED,
        )


def apply_growth_axis(ax: Any) -> None:
    """Log y-axis labelled as growth multiples (1x, 1.5x, 2x, 3x ...)."""
    ax.set_yscale("log")
    ax.yaxis.set_major_locator(
        LogLocator(base=10.0, subs=(1.0, 1.5, 2.0, 3.0, 5.0, 7.0), numticks=32)
    )
    ax.yaxis.set_minor_locator(LogLocator(base=10.0, subs=tuple(range(1, 10)), numticks=64))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _pos: f"{value:g}x"))
    ax.yaxis.set_minor_formatter(FuncFormatter(lambda _value, _pos: ""))


RUPEE: Final[str] = "₹"
LAKH: Final[float] = 100_000.0
CRORE: Final[float] = 10_000_000.0
DEFAULT_CAPITAL: Final[float] = 1_000_000.0  # ten lakh


def indian_group(amount: float) -> str:
    """Digit-group a number the Indian way: 1000000 -> '10,00,000'."""
    whole = f"{abs(int(round(amount))):d}"
    if len(whole) <= 3:
        grouped = whole
    else:
        head, tail = whole[:-3], whole[-3:]
        pairs: list[str] = []
        while len(head) > 2:
            pairs.insert(0, head[-2:])
            head = head[:-2]
        if head:
            pairs.insert(0, head)
        grouped = ",".join(pairs + [tail])
    return f"-{grouped}" if amount < 0 else grouped


def fmt_rupees_full(amount: Any) -> str:
    """Exact rupee amount with Indian grouping: '₹10,00,000'."""
    try:
        number = float(amount)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    return f"{RUPEE}{indian_group(number)}"


def fmt_rupees(amount: Any, *, decimals: int = 2) -> str:
    """Compact rupee amount: '₹12.5L', '₹1.24Cr', '₹12,345'."""
    try:
        number = float(amount)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    sign = "-" if number < 0 else ""
    magnitude = abs(number)
    if magnitude >= CRORE:
        return f"{sign}{RUPEE}{magnitude / CRORE:.{decimals}f}Cr"
    if magnitude >= LAKH:
        return f"{sign}{RUPEE}{magnitude / LAKH:.{decimals}f}L"
    return f"{sign}{RUPEE}{indian_group(magnitude)}"


def rupee_axis(ax: Any) -> None:
    """Label the y-axis as compact rupee amounts."""
    ax.yaxis.set_major_formatter(
        FuncFormatter(lambda value, _pos: fmt_rupees(value, decimals=1))
    )


def percent_axis(ax: Any, decimals: int = 0) -> None:
    """Label the y-axis as percentages given fractional data."""
    ax.yaxis.set_major_formatter(
        FuncFormatter(lambda value, _pos: f"{value * 100.0:.{decimals}f}%")
    )


def _axis_fraction(ax: Any, value: float) -> float:
    low, high = ax.get_ylim()
    if ax.get_yscale() == "log":
        if min(value, low, high) <= 0:
            return 0.5
        span = math.log(high) - math.log(low)
        return 0.5 if span == 0 else (math.log(value) - math.log(low)) / span
    span = high - low
    return 0.5 if span == 0 else (value - low) / span


def place_end_labels(
    ax: Any,
    entries: Sequence[tuple[str, str, float]],
    *,
    min_gap: float = 0.052,
) -> None:
    """Direct-label each series at its right edge, nudged apart to avoid overlap.

    `entries` is (text, colour, final y value). Works in axes fractions so it is
    resolution independent. Selective labelling like this is what lets the reader
    identify a line without hunting in the legend.
    """
    if not entries:
        return
    placed = sorted(
        ((_axis_fraction(ax, value), text, colour) for text, colour, value in entries),
        key=lambda item: item[0],
    )
    positions = [fraction for fraction, _text, _colour in placed]
    for index in range(1, len(positions)):  # push up from the bottom
        if positions[index] - positions[index - 1] < min_gap:
            positions[index] = positions[index - 1] + min_gap
    overflow = positions[-1] - 1.0
    if overflow > 0:  # then pull the whole stack back inside the axes
        positions = [position - overflow for position in positions]
        for index in range(len(positions) - 2, -1, -1):
            if positions[index + 1] - positions[index] < min_gap:
                positions[index] = positions[index + 1] - min_gap

    for position, (_fraction, text, colour) in zip(positions, placed):
        ax.text(
            1.008, position, text, transform=ax.transAxes, ha="left", va="center",
            fontsize=9.5, color=colour, fontweight="semibold",
            fontfamily=CHART_MONO, clip_on=False,
        )


def save_figure(fig: Figure, path: Path) -> Path:
    """Write a figure to disk (creating parents) and close it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight", facecolor=SURFACE)
    plt.close(fig)
    return path


def encode_image(path: Path) -> str:
    """Base64 data URI for a PNG so the HTML stays self-contained."""
    if not path.is_file():
        raise FileNotFoundError(f"cannot embed missing image: {path}")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


# --------------------------------------------------------------------------- #
# number formatting
# --------------------------------------------------------------------------- #

def fmt_pct(value: Any, decimals: int = 2, *, signed: bool = False) -> str:
    """Format a percent-unit number ('12.30%'); '—' when missing."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    sign = "+" if signed and number > 0 else ""
    return f"{sign}{number:.{decimals}f}%"


def fmt_num(value: Any, decimals: int = 2) -> str:
    """Format a plain number; infinities are spelled out, missing values are '—'."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—" if value in (None, "") else html.escape(str(value))
    if math.isnan(number):
        return "—"
    if math.isinf(number):
        return "∞" if number > 0 else "−∞"
    return f"{number:.{decimals}f}"


def fmt_text(value: Any) -> str:
    """HTML-escape a value; missing values render as an em dash."""
    if value is None or value == "":
        return "—"
    return html.escape(str(value))


def signed_class(value: Any) -> str:
    """CSS class marking a cell positive / negative / neutral."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    if not math.isfinite(number):
        return ""
    if number > 0:
        return "pos"
    if number < 0:
        return "neg"
    return ""


def signed_cell(value: Any, text: str) -> tuple[str, str]:
    """A table cell coloured by the sign of `value`."""
    return text, signed_class(value)


def diverging_cell_colors(value: float, scale: float) -> tuple[str, str]:
    """Background and text colour for one monthly heatmap cell.

    `scale` is the symmetric maximum magnitude, so 0 always lands on the neutral
    grey midpoint of the ramp.
    """
    if not math.isfinite(value) or scale <= 0:
        return "#F8F9FB", FAINT
    position = 0.5 + 0.5 * max(-1.0, min(1.0, value / scale))
    red, green, blue, _alpha = HEATMAP_CMAP(position)
    background = f"rgb({round(red * 255)},{round(green * 255)},{round(blue * 255)})"
    luminance = 0.299 * red + 0.587 * green + 0.114 * blue
    return background, "#FFFFFF" if luminance < 0.55 else INK
