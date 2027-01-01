"""Test source integrity and browser calculations without fetching market data."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

import build
import market
from decimal import Decimal

SITE = Path(__file__).parent / "site"


class ExplorerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = build.extract()

    def test_bundle_is_reproducible(self):
        expected = "const HISTORY = " + json.dumps(self.source, separators=(",", ":")) + ";\n"
        self.assertEqual((SITE / "history.js").read_text(), expected)

    def test_run_selection_and_evidence(self):
        runs = self.source["runs"]
        self.assertEqual(len(runs), 22)
        self.assertEqual(len({r["directory"] for r in runs}), 22)
        self.assertEqual(len(self.source["dates"]), 3598)
        self.assertEqual(sum(r["kind"] == "matrix" for r in runs), 15)
        self.assertEqual(sum(r["kind"] == "diagnostic" for r in runs), 3)
        self.assertEqual(sum(r["kind"] == "repair" for r in runs), 3)
        self.assertEqual([r["size"] for r in runs if r["kind"] == "allocation"], [500])
        for run in runs:
            self.assertEqual(set(run), {"name", "size", "description", "kind", "directory", "nav"})
            self.assertEqual(len(run["nav"]), len(self.source["dates"]))
            self.assertEqual(run["nav"][0], 1.0)

    @unittest.skipUnless(shutil.which("node"), "Install Node to check browser metric parity")
    def test_browser_formulas_against_each_published_report(self):
        program = (SITE / "history.js").read_text() + (SITE / "metrics.js").read_text() + """
const {dates,runs}=HISTORY;
const results=runs.map(run=>{
  const m=metrics(run,dates,0,dates.length-1);
  const ann=[...calendar(m,dates,0,dates.length-1).values()];
  const short=metrics(run,dates,0,1);
  const recent=metrics(run,dates,dates.indexOf('2020-07-01'),dates.length-1);
  return {cagr:m.cagr,sharpe:m.sharpe,dd:m.dd,initial:m.growth[0],
    fromAnnual:ann.reduce((v,x)=>v*(1+x/100),1),shortCAGR:short.cagr,
    shortSharpe:short.sharpe,subset:recent.cagr};
});
process.stdout.write(JSON.stringify(results));
"""
        result = subprocess.run(["node", "-"], input=program, capture_output=True, check=True, text=True)
        rows = json.loads(result.stdout)
        self.assertEqual(len(rows), 22)
        for run, metrics in zip(self.source["runs"], rows):
            with self.subTest(directory=run["directory"]):
                report = build.validate(build.OUT / run["directory"])
                self.assertEqual(metrics["initial"], 100)
                self.assertAlmostEqual(metrics["cagr"], report["cagr_pct"], places=4)
                self.assertAlmostEqual(metrics["sharpe"], report["sharpe"], places=4)
                self.assertAlmostEqual(metrics["dd"], report["max_drawdown_pct"], places=4)
                self.assertAlmostEqual(metrics["fromAnnual"], run["nav"][-1], places=8)
                self.assertIsNone(metrics["shortCAGR"])
                self.assertIsNone(metrics["shortSharpe"])
                if run["kind"] == "allocation":
                    self.assertAlmostEqual(metrics["subset"], 31.1449, places=4)



class MarketTests(unittest.TestCase):
    def test_report_window_and_separation(self):
        entries = market.ledger()
        self.assertEqual(len(entries) - 1, 110)
        self.assertEqual(entries[0][0].isoformat(), build.extract()["dates"][-1])
        html = (SITE / "index.html").read_text()
        panel = html.split(market.BEGIN)[1].split(market.FINISH)[0]
        self.assertIn(f'datetime="{entries[-1][0]}"', panel)
        self.assertIn("110 trading sessions", panel)
        self.assertIn("separate from the strategy results", panel)
        self.assertEqual(panel.count('<th scope="row">'), len(market.INDICES))
        for name in market.INDICES:
            self.assertIn(f'<th scope="row">{name}</th>', panel)
        for day, _ in (entries[0], entries[-1]):
            self.assertIn(market.source(day), panel)

    def test_rolling_window_and_maximum_drawdown(self):
        values = [Decimal(v) for v in [100, 120] + [108]*20 + [135]]
        self.assertEqual(market.stats(values), ["+25.00%", "+12.50%", "+35.00%", "−10.00%"])

    def test_guard_against_invalid_market_reports(self):
        header = "Index Name,Index Date,Low Index Value,Closing Index Value,High Index Value,Points Change"
        rows = [f"{name},01-01-2027,98,101,103,1" for name in market.INDICES]
        previous = dict.fromkeys(market.INDICES, Decimal(100))
        def parse(content):
            raw = "\n".join([header] + content).encode()
            return market.report(raw, market.END, previous)
        self.assertEqual(parse(rows), dict.fromkeys(market.INDICES, Decimal(101)))
        for bad in (rows[:-1], rows + rows[:1], [rows[0].replace("2027", "2026")] + rows[1:],
                    [rows[0].replace(",101,", ",104,")] + rows[1:],
                    [rows[0].replace(",101,", ",99,")] + rows[1:]):
            with self.assertRaises(ValueError):
                parse(bad)


if __name__ == "__main__":
    unittest.main()
