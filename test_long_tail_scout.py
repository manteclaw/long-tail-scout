#!/usr/bin/env python3
"""Tests for Long-Tail Scout. Fixture-driven only — no live network calls."""

import importlib.util
import json
import os
import sys
import unittest
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

spec = importlib.util.spec_from_file_location(
    "long_tail_scout", os.path.join(HERE, "long-tail-scout.py"))
scout = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scout)

FIXTURES = os.path.join(HERE, "fixtures")
NOW = 1796299200  # matches fixtures: 2026-12-03 12:00 UTC


def fixture_results(cfg_overrides=None):
    cfg = scout.load_config(overrides=cfg_overrides)
    client = scout.FixtureClient(FIXTURES)
    results, status = scout.run(client, cfg, NOW + 3600)
    return cfg, results, status


def by_symbol(results):
    out = {}
    for r in results:
        sym = (r["token"] or {}).get("symbol")
        out[sym] = r
    return out


class ConfigTests(unittest.TestCase):
    def test_defaults(self):
        cfg = scout.load_config()
        self.assertEqual(cfg["network"], "solana")
        self.assertEqual(cfg["min_liquidity_usd"], 10000.0)
        self.assertEqual(cfg["max_pool_age_hours"], 48.0)

    def test_overrides_win(self):
        cfg = scout.load_config(overrides={"min_liquidity_usd": 500.0})
        self.assertEqual(cfg["min_liquidity_usd"], 500.0)

    def test_none_overrides_ignored(self):
        cfg = scout.load_config(overrides={"min_liquidity_usd": None})
        self.assertEqual(cfg["min_liquidity_usd"], 10000.0)


class ClientTests(unittest.TestCase):
    def test_pro_plan_base_and_header(self):
        c = scout.CoinGeckoClient(api_key="KEY", plan="pro")
        self.assertEqual(c.base, "https://pro-api.coingecko.com/api/v3")
        self.assertEqual(c._headers()["x-cg-pro-api-key"], "KEY")

    def test_demo_plan_base_and_header(self):
        c = scout.CoinGeckoClient(api_key="KEY", plan="demo")
        self.assertEqual(c.base, "https://api.coingecko.com/api/v3")
        self.assertEqual(c._headers()["x-cg-demo-api-key"], "KEY")

    def test_bad_plan_rejected(self):
        with self.assertRaises(ValueError):
            scout.CoinGeckoClient(api_key="KEY", plan="enterprise")

    def test_new_pools_url(self):
        seen = {}

        def fake_fetch(url, headers):
            seen["url"] = url
            return {"data": []}

        c = scout.CoinGeckoClient(api_key="K", plan="pro", fetcher=fake_fetch)
        c.new_pools("solana")
        self.assertEqual(
            seen["url"],
            "https://pro-api.coingecko.com/api/v3/onchain/networks/solana/new_pools?page=1")


class MergeTests(unittest.TestCase):
    def test_dedupe_new_and_trending(self):
        client = scout.FixtureClient(FIXTURES)
        pools = scout.merge_pools(client.new_pools(), client.trending_pools())
        self.assertEqual(len(pools), 6)
        sources = {p["name"]: p["source"] for p in pools}
        self.assertEqual(sources["CLEAN / SOL"], "new+trending")
        self.assertEqual(sources["MINTY / SOL"], "new")


class ScreeningTests(unittest.TestCase):
    def setUp(self):
        _cfg, self.results, _status = fixture_results()
        self.by = by_symbol(self.results)

    def test_clean_pool_passes(self):
        r = self.by["CLEAN"]
        self.assertEqual(r["verdict"], "PASS")
        self.assertEqual(r["reasons"], [])

    def test_second_clean_pool_passes(self):
        self.assertEqual(self.by["STEADY"]["verdict"], "PASS")

    def test_mint_authority_flagged(self):
        r = self.by["MINTY"]
        self.assertEqual(r["verdict"], "FLAG")
        self.assertTrue(any("mint authority" in x for x in r["reasons"]))

    def test_freeze_authority_flagged(self):
        r = self.by["FROST"]
        self.assertEqual(r["verdict"], "FLAG")
        self.assertTrue(any("freeze authority" in x for x in r["reasons"]))

    def test_low_liquidity_and_holders_flagged(self):
        r = self.by["THIN"]
        self.assertEqual(r["verdict"], "FLAG")
        self.assertTrue(any("liquidity" in x for x in r["reasons"]))
        self.assertTrue(any("holders" in x for x in r["reasons"]))

    def test_old_pool_flagged(self):
        r = self.by["OLDIE"]
        self.assertEqual(r["verdict"], "FLAG")
        self.assertTrue(any("age" in x for x in r["reasons"]))

    def test_thresholds_configurable(self):
        _cfg, results, _s = fixture_results({"min_liquidity_usd": 1000.0,
                                             "min_holders": 0})
        thin = by_symbol(results)["THIN"]
        self.assertEqual(thin["verdict"], "PASS")

    def test_missing_security_fields_do_not_flag(self):
        pool = {"pool_address": "x", "name": "N / SOL", "source": "new",
                "created_at_timestamp": NOW, "reserve_in_usd": 50000.0,
                "base_token_address": "t"}
        token = {"mint_authority": None, "freeze_authority": None,
                 "security_fields_exposed": False, "holders": None}
        cfg = scout.load_config()
        verdict, reasons, _age = scout.screen_pool(pool, token, cfg, NOW + 60)
        self.assertEqual(verdict, "PASS")
        self.assertEqual(reasons, [])

    def test_age_computed(self):
        clean = self.by["CLEAN"]
        self.assertAlmostEqual(clean["age_hours"], 4.0, places=1)


class BriefTests(unittest.TestCase):
    def setUp(self):
        self.cfg, self.results, self.status = fixture_results()
        self.brief = scout.render_brief(self.results, self.cfg, NOW + 3600, self.status)

    def test_attribution_present(self):
        self.assertIn("Data by CoinGecko API", self.brief)
        self.assertGreaterEqual(self.brief.count("Data by CoinGecko API"), 2)

    def test_verdicts_in_brief(self):
        self.assertIn("**PASS**", self.brief)
        self.assertIn("**FLAG**", self.brief)
        self.assertIn("mint authority still live", self.brief)

    def test_memo_figures_traceable_to_fixtures(self):
        # CLEAN fixture: liquidity 85000, holders 412, price 0.0042
        self.assertIn("$85,000.00", self.brief)
        self.assertIn("Holders: 412", self.brief)
        self.assertIn("Mint authority: revoked / none", self.brief)

    def test_memos_only_for_passing_pools(self):
        self.assertIn("### Clean Token (CLEAN)", self.brief)
        self.assertIn("### Steady Token (STEADY)", self.brief)
        self.assertNotIn("### Minty Token", self.brief)

    def test_sub_cent_price_rendered_precisely(self):
        self.assertIn("$0.0042", self.brief)

    def test_enrichment_disabled_noted(self):
        self.assertIn("x402 enrichment: disabled", self.brief)

    def test_json_output(self):
        payload = scout.results_to_json(self.results, self.cfg, NOW + 3600, "disabled")
        self.assertEqual(payload["attribution"], "Data by CoinGecko API")
        self.assertEqual(len(payload["results"]), 6)
        verdicts = {r["token"]["symbol"]: r["verdict"] for r in payload["results"]}
        self.assertEqual(verdicts["CLEAN"], "PASS")
        self.assertEqual(verdicts["MINTY"], "FLAG")
        json.dumps(payload)  # must be serialisable


class EnrichmentTests(unittest.TestCase):
    def test_disabled_by_default(self):
        os.environ.pop("X402_ENRICH", None)
        status, payload = scout.fetch_x402_enrichment()
        self.assertEqual(status, "disabled")
        self.assertIsNone(payload)

    def test_payment_required_handled(self):
        os.environ["X402_ENRICH"] = "1"
        try:
            def fake_fetch(url, headers):
                raise urllib.error.HTTPError(url, 402, "Payment Required", {}, None)

            status, payload = scout.fetch_x402_enrichment(fetcher=fake_fetch)
            self.assertEqual(status, "payment_required")
            self.assertIsNone(payload)
        finally:
            os.environ.pop("X402_ENRICH", None)


if __name__ == "__main__":
    unittest.main()
