"""HTML page shell and components built on the design tokens in design.py.

Every report is one page: a hero header, a sticky section nav, and a stack of
cards that share a single spacing scale, one accent colour and one type ramp.
Self-contained by construction — system fonts, inlined CSS, inlined base64
images, one small inline script for nav highlighting, and no network requests.
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Final, Iterable, Mapping, Sequence

from design import (
    ACCENT,
    ACCENT_DEEP,
    ACCENT_WASH,
    BORDER,
    FAINT,
    INK,
    INK_SOFT,
    MONO_FONT_STACK,
    MUTED,
    NEGATIVE,
    PAGE_BG,
    POSITIVE,
    SURFACE,
    UI_FONT_STACK,
    diverging_cell_colors,
    encode_image,
    fmt_pct,
    fmt_text,
)

Cell = str | tuple[str, str]

STYLESHEET: Final[str] = f"""
:root {{
  --accent: {ACCENT}; --accent-deep: {ACCENT_DEEP}; --accent-wash: {ACCENT_WASH};
  --pos: {POSITIVE}; --neg: {NEGATIVE};
  --ink: {INK}; --ink-soft: {INK_SOFT}; --muted: {MUTED}; --faint: {FAINT};
  --surface: {SURFACE}; --page: {PAGE_BG}; --border: {BORDER}; --hairline: #EFF1F4;
  --s1: 4px; --s2: 8px; --s3: 12px; --s4: 16px; --s5: 24px; --s6: 32px; --s7: 48px;
  --r-card: 12px; --r-sm: 8px;
  --shadow: 0 1px 2px rgba(16,24,40,.04), 0 1px 3px rgba(16,24,40,.05);
  --ui: {UI_FONT_STACK};
  --mono: {MONO_FONT_STACK};
}}
* {{ box-sizing: border-box; }}
html {{ -webkit-text-size-adjust: 100%; scroll-behavior: smooth; }}
body {{
  margin: 0; background: var(--page); color: var(--ink);
  font-family: var(--ui); font-size: 15px; line-height: 1.55;
  -webkit-font-smoothing: antialiased;
}}
.page {{ max-width: 1140px; margin: 0 auto; padding: 0 var(--s5); }}

/* ---------- hero ---------- */
.hero {{ padding: var(--s7) 0 var(--s5); }}
.eyebrow {{
  font-size: 11px; font-weight: 600; letter-spacing: .09em; text-transform: uppercase;
  color: var(--accent); margin-bottom: var(--s2);
}}
h1 {{ margin: 0; font-size: 27px; font-weight: 650; letter-spacing: -.02em; line-height: 1.2; }}
.meta {{
  display: flex; flex-wrap: wrap; gap: var(--s1) var(--s5);
  margin-top: var(--s4); padding: 0; list-style: none;
}}
.meta div {{ display: flex; flex-direction: column; gap: 1px; }}
.meta .k {{
  font-size: 10.5px; font-weight: 600; letter-spacing: .07em; text-transform: uppercase;
  color: var(--faint);
}}
.meta .v {{ font-size: 13.5px; color: var(--ink-soft); font-family: var(--mono); }}

/* ---------- sticky nav ---------- */
.navbar {{
  position: sticky; top: 0; z-index: 20; margin-bottom: var(--s5);
  background: rgba(245,246,248,.88); backdrop-filter: saturate(1.6) blur(10px);
  -webkit-backdrop-filter: saturate(1.6) blur(10px);
  border-top: 1px solid var(--border); border-bottom: 1px solid var(--border);
}}
.nav {{
  max-width: 1140px; margin: 0 auto; padding: 0 var(--s5);
  display: flex; gap: var(--s1); overflow-x: auto; scrollbar-width: none;
}}
.nav::-webkit-scrollbar {{ display: none; }}
.nav a {{
  flex: 0 0 auto; padding: 11px var(--s3) 9px; text-decoration: none;
  font-size: 13px; font-weight: 550; color: var(--muted);
  border-bottom: 2px solid transparent; white-space: nowrap;
}}
.nav a:hover {{ color: var(--ink); }}
.nav a.is-active {{ color: var(--accent); border-bottom-color: var(--accent); }}

/* ---------- cards ---------- */
section {{
  background: var(--surface); border: 1px solid var(--border); border-radius: var(--r-card);
  box-shadow: var(--shadow); padding: var(--s5); margin-bottom: var(--s5);
  scroll-margin-top: 62px;
}}
.sec-head {{ margin-bottom: var(--s4); }}
h2 {{ margin: 0; font-size: 18px; font-weight: 650; letter-spacing: -.01em; }}
h3 {{
  margin: var(--s5) 0 var(--s3); font-size: 11px; font-weight: 650;
  letter-spacing: .08em; text-transform: uppercase; color: var(--faint);
}}
.sec-sub, .note {{ color: var(--muted); font-size: 12.5px; margin: var(--s2) 0 0; }}
.note code {{ font-family: var(--mono); font-size: 12px; }}
ul.note {{ margin-top: var(--s1); padding-left: var(--s5); }}

/* ---------- stat tiles ---------- */
.tiles {{
  display: grid; grid-template-columns: repeat(auto-fit, minmax(148px, 1fr)); gap: var(--s3);
}}
.tile {{
  border: 1px solid var(--border); border-radius: var(--r-sm); padding: var(--s3) var(--s4);
  background: linear-gradient(180deg, #FCFCFD, #F8F9FB);
}}
.tile .k {{
  font-size: 10.5px; font-weight: 650; letter-spacing: .08em; text-transform: uppercase;
  color: var(--faint);
}}
/* proportional figures: tabular-nums makes display-size numbers look loose */
.tile .v {{
  font-size: 25px; font-weight: 650; letter-spacing: -.02em; margin-top: 2px;
  font-variant-numeric: proportional-nums;
}}
.tile .s {{
  font-size: 11.5px; color: var(--muted); font-family: var(--mono);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}}
.tile.accent {{ background: var(--accent-wash); border-color: #D8DCF7; }}
.tile.accent .v {{ color: var(--accent-deep); }}

/* ---------- tables ---------- */
.scroll {{ overflow-x: auto; }}
table {{ border-collapse: collapse; width: 100%; font-size: 13px; }}
th, td {{
  padding: 8px 10px; text-align: right; white-space: nowrap;
  border-bottom: 1px solid var(--hairline);
}}
td {{ font-family: var(--mono); font-variant-numeric: tabular-nums; color: var(--ink-soft); }}
th {{
  font-size: 10.5px; font-weight: 650; letter-spacing: .07em; text-transform: uppercase;
  color: var(--muted); background: #FAFBFC; border-bottom: 1px solid var(--border);
  position: sticky; top: 0;
}}
th:first-child, td:first-child {{
  text-align: left; font-family: var(--ui); font-weight: 550; color: var(--ink);
}}
tbody tr:last-child td {{ border-bottom: none; }}
tbody tr:hover td {{ background: #FBFCFD; }}
td.pos {{ color: var(--pos); }}
td.neg {{ color: var(--neg); }}
td.lead {{ background: #FAFAFE; color: var(--accent-deep); font-weight: 650; }}
td.muted, th.muted {{ color: var(--faint); }}
/* long run names must not push the metric columns off the page */
.cmp th, .cmp td {{ padding-left: 7px; padding-right: 7px; }}
.cmp td:first-child {{ max-width: 165px; }}
.cmp td:first-child span {{ display: block; overflow: hidden; text-overflow: ellipsis; }}

/* ---------- monthly heatmap (native table) ---------- */
.heat td {{ text-align: center; padding: 7px 4px; font-size: 12px; border: 2px solid var(--surface); }}
.heat th {{ text-align: center; background: transparent; border-bottom: none; }}
.heat td:first-child, .heat th:first-child {{
  text-align: left; background: transparent; font-family: var(--ui);
  color: var(--muted); font-weight: 600; border: none; padding-right: var(--s3);
}}
.heat .total {{ border-left: 2px solid var(--surface); font-weight: 650; }}
.heat th.total {{ color: var(--ink); }}
.legend {{
  display: flex; align-items: center; gap: var(--s2); margin-top: var(--s4);
  font-size: 11.5px; color: var(--muted);
}}
.ramp {{ display: flex; border-radius: 3px; overflow: hidden; }}
.ramp i {{ width: 20px; height: 10px; display: block; }}

/* ---------- lead line ---------- */
.lead {{
  margin: 0 0 var(--s4); font-size: 16.5px; line-height: 1.5; color: var(--ink);
}}
.lead b {{ font-weight: 650; color: var(--accent-deep); font-variant-numeric: proportional-nums; }}

/* ---------- toggles ---------- */
.controls {{ display: flex; flex-wrap: wrap; gap: var(--s3); margin-bottom: var(--s4); }}
.seg {{
  display: inline-flex; padding: 3px; gap: 2px; background: #F1F2F5;
  border: 1px solid var(--border); border-radius: var(--r-sm);
}}
.seg button {{
  appearance: none; border: 1px solid transparent; background: transparent;
  font-family: var(--ui); font-size: 12.5px; font-weight: 550; color: var(--muted);
  padding: 5px 11px; border-radius: 5px; cursor: pointer; white-space: nowrap;
}}
.seg button:hover {{ color: var(--ink); }}
.seg button.on {{
  background: var(--surface); color: var(--accent-deep); border-color: var(--border);
  box-shadow: 0 1px 2px rgba(16,24,40,.06);
}}
.seg button:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 1px; }}
/* a UA [hidden] rule loses to `img {{ display: block }}`, so state it explicitly */
[hidden] {{ display: none !important; }}

/* ---------- info popup ---------- */
.info {{ position: relative; display: inline-flex; vertical-align: middle; }}
.info-btn {{
  appearance: none; cursor: pointer; width: 17px; height: 17px; padding: 0;
  border-radius: 50%; border: 1px solid #C7CBD6; background: var(--surface);
  color: var(--muted); font-family: var(--ui); font-size: 11px; font-weight: 700;
  line-height: 1; display: inline-flex; align-items: center; justify-content: center;
}}
.info-btn:hover {{ color: var(--accent); border-color: var(--accent); }}
.info-btn:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 1px; }}
.pop {{
  display: none; position: absolute; z-index: 30; top: calc(100% + 7px); left: 0;
  min-width: 330px; max-width: min(430px, 78vw); padding: var(--s4);
  background: var(--surface); border: 1px solid var(--border); border-radius: var(--r-sm);
  box-shadow: 0 8px 24px rgba(16,24,40,.14); text-align: left; white-space: normal;
}}
.info:hover .pop, .info.open .pop {{ display: block; }}
.pop h4 {{
  margin: 0 0 var(--s3); font-size: 11px; font-weight: 650; letter-spacing: .07em;
  text-transform: uppercase; color: var(--faint);
}}
.pop table {{ font-size: 12.5px; }}
.pop td {{ padding: 5px 6px; }}
.pop td:first-child {{ font-weight: 550; }}
.pop td.why {{
  font-family: var(--ui); font-size: 11.5px; color: var(--muted);
  text-align: left; white-space: normal; min-width: 150px;
}}
.pop tr.sum td {{ border-top: 1px solid var(--border); font-weight: 650; color: var(--ink); }}
.pop .foot {{ margin: var(--s3) 0 0; font-size: 11.5px; color: var(--muted); }}

/* ---------- figures & code ---------- */
figure {{ margin: 0; }}
img {{ width: 100%; height: auto; display: block; border-radius: var(--r-sm); }}
pre {{
  margin: 0; background: #FAFBFC; border: 1px solid var(--border); border-radius: var(--r-sm);
  padding: var(--s4); overflow-x: auto; font-family: var(--mono); font-size: 12.5px;
  line-height: 1.6; color: var(--ink-soft);
}}
footer {{
  color: var(--faint); font-size: 12px; text-align: center;
  padding: var(--s5) 0 var(--s7);
}}

@media (max-width: 760px) {{
  .page, .nav {{ padding: 0 var(--s4); }}
  .hero {{ padding-top: var(--s5); }}
  h1 {{ font-size: 22px; }}
  section {{ padding: var(--s4); }}
}}
@media print {{
  body {{ background: #fff; }}
  .navbar {{ display: none; }}
  section {{ box-shadow: none; break-inside: avoid; }}
}}
"""

# Highlights the nav entry for the section being read: the last section whose top has
# passed under the sticky bar. Intersection ratios are the wrong measure here, because a
# tall section keeps a higher ratio than a short one that is fully in view.
NAV_SCRIPT: Final[str] = """
(function () {
  var pairs = Array.prototype.slice.call(document.querySelectorAll('.nav a'))
    .map(function (link) {
      return { link: link, target: document.getElementById(link.getAttribute('href').slice(1)) };
    })
    .filter(function (pair) { return pair.target; });
  if (!pairs.length) { return; }
  var scheduled = false;
  function update() {
    scheduled = false;
    var active = 0;
    for (var index = 0; index < pairs.length; index++) {
      if (pairs[index].target.getBoundingClientRect().top <= 96) { active = index; }
    }
    var root = document.documentElement;
    if (window.innerHeight + window.pageYOffset >= root.scrollHeight - 4) {
      active = pairs.length - 1;
    }
    pairs.forEach(function (pair, index) {
      pair.link.classList.toggle('is-active', index === active);
    });
  }
  function schedule() {
    if (!scheduled) { scheduled = true; window.requestAnimationFrame(update); }
  }
  window.addEventListener('scroll', schedule, { passive: true });
  window.addEventListener('resize', schedule, { passive: true });
  update();
})();
"""

# Drives the view toggles. Each segmented control owns one axis of state (`scale`,
# `basis`); anything carrying `data-variant` is shown only when all of the state keys
# it names match, and anything carrying `data-swap` rewrites its text from the
# matching data attribute. Without JS the default variant stays visible, because the
# others are emitted with the `hidden` attribute already set.
TOGGLE_SCRIPT: Final[str] = """
(function () {
  var state = {};
  var segments = Array.prototype.slice.call(document.querySelectorAll('.seg[data-toggle]'));

  function matches(el) {
    for (var key in state) {
      var want = el.getAttribute('data-' + key);
      if (want !== null && want !== state[key]) { return false; }
    }
    return true;
  }

  function apply() {
    Array.prototype.forEach.call(document.querySelectorAll('[data-variant]'), function (el) {
      el.hidden = !matches(el);
    });
    Array.prototype.forEach.call(document.querySelectorAll('[data-swap]'), function (el) {
      var value = el.getAttribute('data-' + state[el.getAttribute('data-swap')]);
      if (value !== null) { el.textContent = value; }
    });
  }

  segments.forEach(function (seg) {
    var key = seg.getAttribute('data-toggle');
    var buttons = Array.prototype.slice.call(seg.querySelectorAll('button'));
    var active = seg.querySelector('button.on') || buttons[0];
    if (active) { state[key] = active.getAttribute('data-value'); }
    buttons.forEach(function (button) {
      button.addEventListener('click', function () {
        state[key] = button.getAttribute('data-value');
        buttons.forEach(function (other) {
          var on = other === button;
          other.classList.toggle('on', on);
          other.setAttribute('aria-pressed', on ? 'true' : 'false');
        });
        apply();
      });
    });
  });
  if (segments.length) { apply(); }

  // Info popups: hover is CSS; click and Escape are here so touch and keyboard work.
  var popups = Array.prototype.slice.call(document.querySelectorAll('.info'));
  popups.forEach(function (info) {
    var button = info.querySelector('.info-btn');
    if (!button) { return; }
    button.addEventListener('click', function (event) {
      event.stopPropagation();
      var open = !info.classList.contains('open');
      popups.forEach(function (other) {
        other.classList.remove('open');
        var btn = other.querySelector('.info-btn');
        if (btn) { btn.setAttribute('aria-expanded', 'false'); }
      });
      info.classList.toggle('open', open);
      button.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
  });
  function closeAll() {
    popups.forEach(function (info) {
      info.classList.remove('open');
      var btn = info.querySelector('.info-btn');
      if (btn) { btn.setAttribute('aria-expanded', 'false'); }
    });
  }
  if (popups.length) {
    document.addEventListener('click', closeAll);
    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape') { closeAll(); }
    });
  }
})();
"""


# --------------------------------------------------------------------------- #
# components
# --------------------------------------------------------------------------- #

def hero(eyebrow: str, title: str, meta: Sequence[tuple[str, str]]) -> str:
    """Page header: one accent eyebrow, the title, and a row of key/value meta."""
    items = "".join(
        f'<div><span class="k">{html.escape(key)}</span>'
        f'<span class="v">{value}</span></div>'
        for key, value in meta
    )
    return (
        f'<header class="hero"><div class="eyebrow">{html.escape(eyebrow)}</div>'
        f"<h1>{html.escape(title)}</h1>"
        f'<div class="meta">{items}</div></header>'
    )


def navbar(items: Sequence[tuple[str, str]]) -> str:
    """Sticky section nav; the first entry starts active."""
    parts: list[str] = []
    for index, (anchor, label) in enumerate(items):
        active = ' class="is-active"' if index == 0 else ""
        parts.append(f'<a href="#{html.escape(anchor)}"{active}>{html.escape(label)}</a>')
    return f'<div class="navbar"><nav class="nav">{"".join(parts)}</nav></div>'


def card(anchor: str, title: str, body: str, subtitle: str = "", note: str = "") -> str:
    """One section card with a consistent heading block."""
    subtitle_html = f'<p class="sec-sub">{html.escape(subtitle)}</p>' if subtitle else ""
    note_html = f'<p class="note">{note}</p>' if note else ""
    return (
        f'<section id="{html.escape(anchor)}">'
        f'<div class="sec-head"><h2>{html.escape(title)}</h2>{subtitle_html}</div>'
        f"{body}{note_html}</section>"
    )


def stat_tiles(items: Sequence[tuple[str, str, str, str]]) -> str:
    """Key-stats row. Each item is (label, value, sub-label, css modifier)."""
    tiles = "".join(
        f'<div class="tile {modifier}"><div class="k">{html.escape(label)}</div>'
        f'<div class="v">{value}</div>'
        f'<div class="s">{sub}</div></div>'
        for label, value, sub, modifier in items
    )
    return f'<div class="tiles">{tiles}</div>'


def table(
    header: Sequence[str],
    rows: Iterable[Sequence[Cell]],
    *,
    css_class: str = "",
    lead_column: int | None = None,
) -> str:
    """Render a table from pre-formatted cells.

    A cell is either text or a `(text, css_class)` pair. Text is emitted verbatim,
    so callers escape their own strings with `fmt_text`. `lead_column` marks the
    column that carries the strategy, so it reads ahead of the benchmarks.
    """
    head = "".join(f"<th>{html.escape(str(column))}</th>" for column in header)
    body: list[str] = []
    for row in rows:
        cells: list[str] = []
        for position, cell in enumerate(row):
            text, css = cell if isinstance(cell, tuple) else (cell, "")
            classes = [name for name in (css,) if name]
            if lead_column is not None and position == lead_column:
                classes.append("lead")
            attrs = f' class="{" ".join(classes)}"' if classes else ""
            cells.append(f"<td{attrs}>{text}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    classes = f' class="{css_class}"' if css_class else ""
    return (
        f'<div class="scroll"><table{classes}><thead><tr>{head}</tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table></div>'
    )


def heatmap_table(
    row_labels: Sequence[str],
    column_labels: Sequence[str],
    values: Sequence[Sequence[float | None]],
    total_labels: Sequence[str],
    totals: Sequence[float | None],
) -> str:
    """Monthly P&L as a native HTML table, coloured by a diverging ramp.

    Values are percent units. Months and the yearly total get their own colour
    scales (a year's magnitude dwarfs a month's), and every cell prints its
    number, so colour is never the only encoding.
    """
    month_values = [value for row in values for value in row if value is not None]
    total_values = [value for value in totals if value is not None]
    month_scale = max((abs(value) for value in month_values), default=0.0)
    total_scale = max((abs(value) for value in total_values), default=0.0)

    head = "".join(f"<th>{html.escape(label)}</th>" for label in column_labels)
    head_total = "".join(
        f'<th class="total">{html.escape(label)}</th>' for label in total_labels
    )
    body: list[str] = []
    for row_index, label in enumerate(row_labels):
        cells = [f"<td>{html.escape(label)}</td>"]
        for column_index, value in enumerate(values[row_index]):
            cells.append(
                _heat_cell(value, month_scale, label, column_labels[column_index], "")
            )
        cells.append(
            _heat_cell(totals[row_index], total_scale, label, "full year", "total")
        )
        body.append("<tr>" + "".join(cells) + "</tr>")

    ramp = "".join(
        f'<i style="background:{diverging_cell_colors(step * month_scale, month_scale)[0]}"></i>'
        for step in (-1.0, -0.6, -0.25, 0.0, 0.25, 0.6, 1.0)
    )
    legend = (
        f'<div class="legend"><span>{fmt_pct(-month_scale, 1)}</span>'
        f'<span class="ramp">{ramp}</span><span>{fmt_pct(month_scale, 1)}</span>'
        "<span>· values are percent returns</span></div>"
    )
    return (
        '<div class="scroll"><table class="heat"><thead><tr><th></th>'
        f'{head}{head_total}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'
        f"{legend}"
    )


def _heat_cell(
    value: float | None, scale: float, row_label: str, column_label: str, extra: str
) -> str:
    classes = f' class="{extra}"' if extra else ""
    if value is None:
        return f'<td{classes} style="background:#F8F9FB;color:{FAINT}">·</td>'
    background, color = diverging_cell_colors(value, scale)
    tooltip = f"{row_label} {column_label}: {fmt_pct(value, 2, signed=True)}"
    return (
        f'<td{classes} style="background:{background};color:{color}" '
        f'title="{html.escape(tooltip)}">{value:.1f}</td>'
    )


def lead_line(html_text: str) -> str:
    """The plain-English sentence that opens a section."""
    return f'<p class="lead">{html_text}</p>'


def swap_value(axis: str, values: Mapping[str, str], default: str) -> str:
    """A number that rewrites itself when the `axis` toggle changes.

    `values` maps each state of the axis (e.g. rupee/unit) to the text to show.
    """
    attrs = "".join(
        f' data-{html.escape(state)}="{html.escape(text)}"' for state, text in values.items()
    )
    return f'<b data-swap="{html.escape(axis)}"{attrs}>{html.escape(default)}</b>'


def segmented(axis: str, options: Sequence[tuple[str, str]], active: str) -> str:
    """A segmented control owning one axis of view state."""
    buttons: list[str] = []
    for value, label in options:
        on = value == active
        css = ' class="on"' if on else ""
        pressed = "true" if on else "false"
        buttons.append(
            f'<button type="button" data-value="{html.escape(value)}"{css} '
            f'aria-pressed="{pressed}">{html.escape(label)}</button>'
        )
    return f'<div class="seg" data-toggle="{html.escape(axis)}">{"".join(buttons)}</div>'


def controls(*segments: str) -> str:
    """Row of toggles above the thing they scope."""
    present = [segment for segment in segments if segment]
    return f'<div class="controls">{"".join(present)}</div>' if present else ""


def variant_figures(variants: Sequence[tuple[Mapping[str, str], Path]], caption: str = "") -> str:
    """Several renderings of one chart; the toggles decide which is visible.

    The first variant is the default and is the only one not marked `hidden`, so a
    reader with JavaScript disabled still sees a chart.
    """
    if not variants:
        raise ValueError("variant_figures: at least one variant is required")
    images: list[str] = []
    for position, (state, path) in enumerate(variants):
        attrs = "".join(
            f' data-{html.escape(key)}="{html.escape(value)}"' for key, value in state.items()
        )
        hidden = "" if position == 0 else " hidden"
        images.append(
            f'<img data-variant{attrs}{hidden} src="{encode_image(path)}" '
            f'alt="{html.escape(caption or "chart")}">'
        )
    caption_html = f'<figcaption class="note">{caption}</figcaption>' if caption else ""
    return f'<figure>{"".join(images)}{caption_html}</figure>'


def info_popup(title: str, rows: Sequence[tuple[str, str, str]], total: tuple[str, str],
               footnote: str = "") -> str:
    """An ⓘ button revealing an itemised table on hover, click or keyboard focus."""
    body = "".join(
        f"<tr><td>{fmt_text(head)}</td><td>{fmt_text(amount)}</td>"
        f'<td class="why">{fmt_text(why)}</td></tr>'
        for head, amount, why in rows
    )
    total_row = (
        f'<tr class="sum"><td>{fmt_text(total[0])}</td><td>{fmt_text(total[1])}</td>'
        '<td class="why"></td></tr>'
    )
    foot = f'<p class="foot">{fmt_text(footnote)}</p>' if footnote else ""
    return (
        '<span class="info"><button class="info-btn" type="button" aria-expanded="false" '
        f'aria-label="{html.escape(title)}">i</button>'
        f'<span class="pop"><h4>{html.escape(title)}</h4>'
        f'<table><tbody>{body}{total_row}</tbody></table>{foot}</span></span>'
    )


def truncating_name(name: str) -> str:
    """A first-column label that ellipsises when long, with the full text on hover."""
    escaped = html.escape(str(name))
    return f'<span title="{escaped}">{escaped}</span>'


def figure(image_path: Path, caption: str = "") -> str:
    """A chart, inlined as base64, with an optional caption."""
    caption_html = f'<figcaption class="note">{html.escape(caption)}</figcaption>' if caption else ""
    return (
        f'<figure><img src="{encode_image(image_path)}" alt="{html.escape(caption or "chart")}">'
        f"{caption_html}</figure>"
    )


def code_block(text: str) -> str:
    return f"<pre>{fmt_text(text)}</pre>"


def document(title: str, body: str) -> str:
    """Assemble the complete standalone HTML document."""
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{html.escape(title)}</title><style>{STYLESHEET}</style></head>"
        f'<body><div class="page">{body}</div>'
        f"<script>{NAV_SCRIPT}{TOGGLE_SCRIPT}</script></body></html>\n"
    )


def shell(
    eyebrow: str,
    title: str,
    meta: Sequence[tuple[str, str]],
    nav_items: Sequence[tuple[str, str]],
    sections: Sequence[str],
    footer: str,
) -> str:
    """Hero + sticky nav + section cards + footer, as one document."""
    body = (
        hero(eyebrow, title, meta)
        + navbar(nav_items)
        + "".join(sections)
        + f"<footer>{html.escape(footer)}</footer>"
    )
    return document(title, body)
