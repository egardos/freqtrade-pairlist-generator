"""Regression tests for synthetic pre-launch zero-volume candles and ranking filters."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import pandas as pd
import generate_pairlists_exchange as g

def candles(root, symbol, rows):
    p = root / "hyperliquid" / "futures" / (symbol + "-1d-futures.feather")
    p.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=["date", "close", "volume"]).to_feather(p)

class GeneratorTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        p = patch.multiple(g, EXCHANGE="hyperliquid", DATA_ROOT=self.root,
            OUTPUT_DIR=self.root / "output", TOP_N=30, MIN_PRICE=0.01,
            QUOTE=None, MARKET_FILTER="all",
            HIP3_PREFIXES=("XYZ-", "CASH-", "IO-", "PARA-", "MKTS-", "FLX-", "VNTL-", "HYNA-", "KM-", "ABCD-"),
            RWA_PREFIXES=(),
            MIN_MONTHLY_QUOTE_VOLUME=100.0, MIN_MONTHLY_ACTIVE_DAYS=2,
            MIN_YEARLY_QUOTE_VOLUME=100.0, MIN_YEARLY_ACTIVE_DAYS=2)
        p.start()
        self.addCleanup(p.stop)

    def test_synthetic_prehistory_removed(self):
        candles(self.root, "BTC_USDC_USDC", [
            ("2020-08-19", 100, 0), ("2021-01-01", 100, 0),
            ("2022-01-01", 100, 0), ("2023-02-25", 100, 0),
            ("2023-02-26", 100, 2), ("2023-02-27", 110, 3),
            ("2023-03-01", 120, 4)])
        monthly, annual, combined = g.build_reports(g.collect(True))
        self.assertEqual(list(annual), ["2023"])
        self.assertEqual(monthly["2023-03"], ["BTC/USDC:USDC"])
        self.assertEqual(monthly["2023-04"], [])
        self.assertNotIn("2022", combined)

    def test_crypto_and_rwa_modes(self):
        for symbol in ("BTC_USDC_USDC", "XYZ-NVDA_USDC_USDC",
                       "IO-NVDA_USDC_USDC", "IO-ANTH_USDC_USDC",
                       "IO-SNDK_USDC_USDC", "PARA-NVDA_USDC_USDC",
                       "MKTS-US500_USDC_USDC", "CASH-USA500_USDT0_USDT0"):
            candles(self.root, symbol, [
                ("2026-02-01", 100, 5), ("2026-02-02", 101, 5)])
        self.assertEqual(len(g.collect(True)), 8)
        g.MARKET_FILTER = "crypto"
        self.assertEqual(g.collect(True).pair.tolist(), ["BTC/USDC:USDC"])
        g.MARKET_FILTER = "rwa"
        self.assertEqual(set(g.collect(True).pair), {
            "XYZ-NVDA/USDC:USDC", "CASH-USA500/USDT0:USDT0",
            "IO-NVDA/USDC:USDC", "IO-ANTH/USDC:USDC",
            "IO-SNDK/USDC:USDC", "PARA-NVDA/USDC:USDC",
            "MKTS-US500/USDC:USDC"})
        g.QUOTE = "USDC"
        self.assertEqual(set(g.collect(True).pair), {
            "XYZ-NVDA/USDC:USDC", "IO-NVDA/USDC:USDC",
            "IO-ANTH/USDC:USDC", "IO-SNDK/USDC:USDC",
            "PARA-NVDA/USDC:USDC", "MKTS-US500/USDC:USDC"})

    def test_active_days_and_minimum_volume(self):
        candles(self.root, "BTC_USDC_USDC", [
            ("2026-01-01", 100, 0), ("2026-01-02", 100, 1),
            ("2026-01-03", 100, 1)])
        candles(self.root, "ETH_USDC_USDC", [("2026-01-02", 100, 4)])
        data = g.collect(True)
        self.assertEqual(g.build_reports(data)[1]["2026"], ["BTC/USDC:USDC"])
        g.MIN_YEARLY_QUOTE_VOLUME = 300
        self.assertEqual(g.build_reports(data)[1]["2026"], [])

    def test_previous_month_only(self):
        candles(self.root, "BTC_USDC_USDC", [
            ("2026-01-02", 100, 5), ("2026-01-03", 100, 5),
            ("2026-02-02", 100, 1), ("2026-02-03", 100, 1)])
        candles(self.root, "ETH_USDC_USDC", [
            ("2026-01-02", 100, 1), ("2026-01-03", 100, 1),
            ("2026-02-02", 100, 10), ("2026-02-03", 100, 10)])
        monthly = g.build_reports(g.collect(True))[0]
        self.assertEqual(monthly["2026-02"][0], "BTC/USDC:USDC")
        self.assertEqual(monthly["2026-03"][0], "ETH/USDC:USDC")

    def test_december_rollover_written_to_all_reports(self):
        candles(self.root, "BTC_USDC_USDC", [
            ("2026-12-29", 100, 5), ("2026-12-30", 100, 5)])
        g.main()
        prefix = g.OUTPUT_DIR / "hyperliquid_futures"
        monthly = json.loads(prefix.with_name(prefix.name + "_monthly.json").read_text())
        annual = json.loads(prefix.with_name(prefix.name + "_yearly.json").read_text())
        combined = json.loads(prefix.with_name(prefix.name + "_monthly_yearly.json").read_text())
        self.assertEqual(monthly, {"2027-01": ["BTC/USDC:USDC"]})
        self.assertEqual(annual, {"2026": ["BTC/USDC:USDC"]})
        self.assertEqual(combined, {
            "2026": {"year_top_30": ["BTC/USDC:USDC"]},
            "2027": {"2027-01": ["BTC/USDC:USDC"]},
        })

    def test_combined_preserves_months_in_inactive_year(self):
        candles(self.root, "BTC_USDC_USDC", [
            ("2024-12-29", 100, 5), ("2024-12-30", 100, 5),
            ("2026-01-01", 100, 5), ("2026-01-02", 100, 5)])
        monthly, annual, combined = g.build_reports(g.collect(True))
        self.assertEqual(monthly["2025-01"], ["BTC/USDC:USDC"])
        self.assertEqual(monthly["2025-02"], [])
        self.assertNotIn("2025", annual)
        self.assertEqual(combined["2025"], {
            month: pairs for month, pairs in monthly.items()
            if month.startswith("2025-")
        })

if __name__ == "__main__":
    unittest.main()
