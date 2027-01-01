"""Rebuild the NSE market comparison without reading post-cutoff strategy results."""
import argparse
import csv
import hashlib
import io
import re
import urllib.request
from datetime import date
from decimal import Decimal
from pathlib import Path

import build

HERE = Path(__file__).resolve().parent
START = date(2026, 7, 24)
END = date(2027, 1, 1)
INDICES = ("Nifty500 Momentum 50", "Nifty 500", "Nifty200 Momentum 30", "Nifty 50", "Nifty India Internet")
BEGIN, FINISH = "<!-- market:start -->", "<!-- market:end -->"


def source(day):
    return f"https://archives.nseindia.com/content/indices/ind_close_all_{day:%d%m%Y}.csv"


def ledger():
    entries = []
    for line in (HERE / "market.sha256").read_text().splitlines():
        checksum, filename = line.split()
        day = date.fromisoformat(filename.removesuffix(".csv"))
        build.require(filename == f"{day}.csv" and re.fullmatch("[0-9a-f]{64}", checksum),
                      "Expected a dated NSE report checksum")
        entries.append((day, checksum))
    days = [d for d, _ in entries]
    build.require(days == sorted(set(days)), "Duplicate or unsorted reports")
    build.require(len(days) == 111 and days[0] == START and days[-1] == END, "Wrong market window")
    return entries


def report(raw, day, previous):
    quotes = {}
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        key = row["Index Name"]
        if key not in INDICES:
            continue
        build.require(key not in quotes and row["Index Date"] == day.strftime("%d-%m-%Y"),
                      f"Duplicate or misdated {key} on {day}")
        low, close, high, change = (Decimal(row[name]) for name in
            ("Low Index Value", "Closing Index Value", "High Index Value", "Points Change"))
        build.require(0 < low <= close <= high, f"Invalid {key} close on {day}")
        if previous:
            build.require(abs(close - change - previous[key]) <= Decimal("0.05"),
                          f"{key} does not reconcile with preceding close on {day}")
        quotes[key] = close
    build.require(set(quotes) == set(INDICES), f"Missing index on {day}")
    return quotes


def read_reports(folder, fetch):
    prices = {name: [] for name in INDICES}
    previous = {}
    for day, checksum in ledger():
        path = folder / f"{day}.csv"
        if not path.exists() and fetch:
            with urllib.request.urlopen(source(day), timeout=20) as response:
                raw = response.read(2_000_000)
        else:
            raw = path.read_bytes()
        build.require(hashlib.sha256(raw).hexdigest() == checksum, f"Checksum mismatch on {day}")
        previous = report(raw, day, previous)
        if not path.exists():
            path.write_bytes(raw)
        for name in INDICES:
            prices[name].append(previous[name])
    return prices


def percent(value):
    return f"{value * 100:+.2f}%".replace("-", "−")


def stats(values):
    peak, worst = values[0], Decimal(0)
    for close in values:
        peak = max(close, peak)
        worst = min(worst, close / peak - 1)
    return [percent(values[-1] / values[-1 - days] - 1) for days in (1, 21, len(values)-1)] + [percent(worst)]


def render(prices):
    results = {name: stats(values) for name, values in prices.items()}
    headings = ("1 day", "21 days", f"Since {START.day} {START:%b}", "Max fall")
    rows = []
    for name in INDICES:
        cells = "".join(f'<td><span aria-hidden="true">{label}</span>{value}</td>'
                        for label, value in zip(headings, results[name]))
        rows.append(f'        <tr><th scope="row">{name}</th>{cells}</tr>')
    rows = "\n".join(rows)
    titles = "".join(f'<th scope="col">{label}</th>' for label in headings)
    end = f"{END.day} {END:%b %Y}"
    start = f"{START.day} {START:%b %Y}"
    sessions = len(prices[INDICES[0]]) - 1
    return f"""  <details class="market" id="market">
    <summary>
      <span>NSE indices since {start} <time datetime="{END}">through {end}</time></span>
      <span>{INDICES[0]} <strong>{results[INDICES[0]][2]}</strong></span>
      <span>{INDICES[1]} <strong>{results[INDICES[1]][2]}</strong></span>
      <span class="market-toggle">All five indices</span>
    </summary>
    <p>I stopped the backtests on {start}. Here’s how five NSE indices moved over the next {sessions} trading sessions. These returns are separate from the strategy results below.</p>
    <table aria-label="NSE price indices from the {start} close through {end}">
      <thead><tr><th scope="col">NSE price index</th>{titles}</tr></thead>
      <tbody>
{rows}
      </tbody>
    </table>
    <p>Returns use closing prices and exclude dividends. Days count trading sessions. Max fall measures the steepest drop from a previous closing high since {start}.</p>
    <div class="sources"><span>NSE daily reports</span> <a href="{source(START)}">{start} ↗</a> <a href="{source(END)}">{end} ↗</a></div>
  </details>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Directory of daily NSE index reports named YYYY-MM-DD.csv")
    parser.add_argument("--fetch", action="store_true", help="Download missing reports from the NSE archive")
    parser.add_argument("--check", action="store_true", help="Check the existing HTML without overwriting it")
    args = parser.parse_args()
    if args.fetch:
        args.folder.mkdir(parents=True, exist_ok=True)
    build.require(build.extract()["dates"][-1] == START.isoformat(), "Backtest cutoff changed")
    prices = read_reports(args.folder, args.fetch)
    target = HERE / "site" / "index.html"
    current = target.read_text(encoding="utf-8")
    build.require(current.count(BEGIN) == current.count(FINISH) == 1 and current.index(BEGIN) < current.index(FINISH),
                  "Missing or duplicate market section")
    new = current.split(BEGIN)[0] + BEGIN + "\n" + render(prices) + "\n  " + FINISH + current.split(FINISH)[1]
    if args.check:
        build.require(current == new, "Stale market section")
    else:
        target.write_text(new, encoding="utf-8")
    print(f"Verified {len(prices)} indices and {len(ledger())} daily NSE reports through {END}")


if __name__ == "__main__":
    main()
