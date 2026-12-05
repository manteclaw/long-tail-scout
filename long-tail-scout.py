#!/usr/bin/env python3
"""Long-Tail Scout — a Solana new-pool screening + token due-diligence agent.

Fetches new and trending pools on Solana from the CoinGecko Onchain API,
screens each pool's base token against configurable safety/liquidity rules,
and writes a daily brief (Markdown + JSON) with a verdict per pool and a
short due-diligence memo for the top candidates.

Data by CoinGecko API.

Stdlib-only (urllib for HTTP). Run with --demo to use the bundled fixture
responses — no API key needed:

    python3 long-tail-scout.py --demo --out-md brief.md --out-json brief.json

Live mode:

    COINGECKO_API_KEY=... COINGECKO_API_PLAN=pro python3 long-tail-scout.py

Optional enrichment from a Solana x402 data service is OFF by default and
enabled only with X402_ENRICH=1 (those endpoints are pay-per-call).
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

ATTRIBUTION = "Data by CoinGecko API"

PRO_BASE = "https://pro-api.coingecko.com/api/v3"
DEMO_BASE = "https://api.coingecko.com/api/v3"

DEFAULT_X402_BASE = "https://manteclaw-x402-solana.fly.dev"

DEFAULT_CONFIG = {
    "network": "solana",
    "min_liquidity_usd": 10000.0,
    "max_pool_age_hours": 48.0,
    "min_pool_age_minutes": 0.0,
    "flag_mint_authority_live": True,
    "flag_freeze_authority_live": True,
    "min_holders": 100,        # 0 = do not screen on holders
    "top_memos": 3,
    "include_trending": True,
}


# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------

def load_config(path=None, overrides=None):
    cfg = dict(DEFAULT_CONFIG)
    if path:
        with open(path, "r", encoding="utf-8") as fh:
            cfg.update(json.load(fh))
    if overrides:
        for key, value in overrides.items():
            if value is not None:
                cfg[key] = value
    return cfg


# --------------------------------------------------------------------------
# CoinGecko client
# --------------------------------------------------------------------------

class CoinGeckoClient:
    """Minimal CoinGecko API client (Onchain endpoints).

    plan: "pro"  -> https://pro-api.coingecko.com/api/v3, header x-cg-pro-api-key
          "demo" -> https://api.coingecko.com/api/v3,     header x-cg-demo-api-key
    """

    def __init__(self, api_key=None, plan=None, fetcher=None):
        self.plan = (plan or os.environ.get("COINGECKO_API_PLAN") or "pro").lower()
        if self.plan not in ("pro", "demo"):
            raise ValueError("COINGECKO_API_PLAN must be 'pro' or 'demo'")
        self.api_key = api_key or os.environ.get("COINGECKO_API_KEY")
        self.base = PRO_BASE if self.plan == "pro" else DEMO_BASE
        self._fetcher = fetcher  # injectable for tests: fn(url, headers) -> dict

    def _headers(self):
        headers = {"accept": "application/json"}
        if self.api_key:
            if self.plan == "pro":
                headers["x-cg-pro-api-key"] = self.api_key
            else:
                headers["x-cg-demo-api-key"] = self.api_key
        return headers

    def _get(self, path):
        url = self.base + path
        if self._fetcher is not None:
            return self._fetcher(url, self._headers())
        req = urllib.request.Request(url, headers=self._headers())
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def new_pools(self, network="solana", page=1):
        return self._get(f"/onchain/networks/{network}/new_pools?page={page}")

    def trending_pools(self, network="solana", page=1):
        return self._get(f"/onchain/networks/{network}/trending_pools?page={page}")

    def token_info(self, network, address):
        return self._get(f"/onchain/networks/{network}/tokens/{address}")


class FixtureClient:
    """Serves CoinGecko-shaped responses from local fixture files (demo mode).

    Fixture layout in the fixtures directory:
      new_pools.json       -> response of /onchain/networks/{net}/new_pools
      trending_pools.json  -> response of /onchain/networks/{net}/trending_pools
      tokens.json          -> {address: response of /onchain/networks/{net}/tokens/{address}}
    """

    def __init__(self, fixtures_dir):
        with open(os.path.join(fixtures_dir, "new_pools.json"), encoding="utf-8") as fh:
            self._new = json.load(fh)
        trending_path = os.path.join(fixtures_dir, "trending_pools.json")
        self._trending = {"data": []}
        if os.path.exists(trending_path):
            with open(trending_path, encoding="utf-8") as fh:
                self._trending = json.load(fh)
        with open(os.path.join(fixtures_dir, "tokens.json"), encoding="utf-8") as fh:
            self._tokens = json.load(fh)

    def new_pools(self, network="solana", page=1):
        return self._new

    def trending_pools(self, network="solana", page=1):
        return self._trending

    def token_info(self, network, address):
        if address not in self._tokens:
            raise KeyError(f"no fixture token info for {address}")
        return self._tokens[address]


# --------------------------------------------------------------------------
# Parsing helpers (defensive: every figure comes straight from the response)
# --------------------------------------------------------------------------

def _f(value):
    """Parse an API numeric (often a string) to float, else None."""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_pool(raw, source):
    attrs = raw.get("attributes", {}) or {}
    rels = (raw.get("relationships", {}) or {})
    base_rel = ((rels.get("base_token") or {}).get("data") or {})
    base_token_id = base_rel.get("id", "")
    base_token_address = base_token_id.split("_", 1)[-1] if base_token_id else None
    dex_rel = ((rels.get("dex") or {}).get("data") or {})
    vol = attrs.get("volume_usd") or {}
    txns = (attrs.get("transactions") or {}).get("h24") or {}
    changes = attrs.get("price_change_percentage") or {}
    return {
        "pool_address": attrs.get("address"),
        "name": attrs.get("name"),
        "source": source,
        "dex": dex_rel.get("id"),
        "base_token_address": base_token_address,
        "created_at_timestamp": attrs.get("created_at_timestamp"),
        "base_token_price_usd": _f(attrs.get("base_token_price_usd")),
        "fdv_usd": _f(attrs.get("fdv_usd")),
        "reserve_in_usd": _f(attrs.get("reserve_in_usd")),
        "volume_h1_usd": _f(vol.get("h1")),
        "volume_h24_usd": _f(vol.get("h24")),
        "price_change_h24_pct": _f(changes.get("h24")),
        "buys_h24": txns.get("buys"),
        "sells_h24": txns.get("sells"),
        "buyers_h24": txns.get("buyers"),
        "sellers_h24": txns.get("sellers"),
    }


def parse_token(raw):
    attrs = (raw.get("data") or {}).get("attributes", {}) or {}
    vol = attrs.get("volume_usd") or {}
    return {
        "address": attrs.get("address"),
        "name": attrs.get("name"),
        "symbol": attrs.get("symbol"),
        "price_usd": _f(attrs.get("price_usd")),
        "total_supply": attrs.get("total_supply"),
        "fdv_usd": _f(attrs.get("fdv_usd")),
        "market_cap_usd": _f(attrs.get("market_cap_usd")),
        "volume_h24_usd": _f(vol.get("h24")),
        "holders": attrs.get("holders"),
        # Security fields: only present when the API exposes them.
        "mint_authority": attrs.get("mint_authority"),
        "freeze_authority": attrs.get("freeze_authority"),
        "security_fields_exposed": ("mint_authority" in attrs) or ("freeze_authority" in attrs),
    }


def merge_pools(new_resp, trending_resp):
    """Union of new + trending pools, deduped by pool address."""
    seen = {}
    for raw in (new_resp or {}).get("data", []) or []:
        pool = parse_pool(raw, "new")
        if pool["pool_address"]:
            seen[pool["pool_address"]] = pool
    for raw in (trending_resp or {}).get("data", []) or []:
        pool = parse_pool(raw, "trending")
        addr = pool["pool_address"]
        if addr and addr not in seen:
            seen[addr] = pool
        elif addr:
            seen[addr]["source"] = "new+trending"
    return list(seen.values())


# --------------------------------------------------------------------------
# Screening
# --------------------------------------------------------------------------

def screen_pool(pool, token, cfg, now_ts):
    """Return (verdict, reasons). verdict is 'PASS' or 'FLAG'."""
    reasons = []
    created = pool.get("created_at_timestamp")
    age_hours = None
    if created is not None:
        age_hours = (now_ts - created) / 3600.0
        if age_hours > cfg["max_pool_age_hours"]:
            reasons.append(
                f"pool age {age_hours:.1f}h exceeds max {cfg['max_pool_age_hours']:g}h window")
        if age_hours * 60.0 < cfg["min_pool_age_minutes"]:
            reasons.append(
                f"pool age {age_hours * 60.0:.0f}m below min {cfg['min_pool_age_minutes']:g}m")
    liquidity = pool.get("reserve_in_usd")
    if liquidity is None:
        reasons.append("liquidity (reserve_in_usd) not reported by API")
    elif liquidity < cfg["min_liquidity_usd"]:
        reasons.append(
            f"liquidity ${liquidity:,.0f} below minimum ${cfg['min_liquidity_usd']:,.0f}")
    if token is None:
        reasons.append("token info unavailable")
    else:
        if cfg["flag_mint_authority_live"] and token.get("mint_authority"):
            reasons.append("mint authority still live (new supply can be minted)")
        if cfg["flag_freeze_authority_live"] and token.get("freeze_authority"):
            reasons.append("freeze authority still live (holder balances can be frozen)")
        if cfg["min_holders"] and token.get("holders") is not None:
            if int(token["holders"]) < int(cfg["min_holders"]):
                reasons.append(
                    f"holders {token['holders']} below minimum {cfg['min_holders']}")
    verdict = "FLAG" if reasons else "PASS"
    return verdict, reasons, age_hours


# --------------------------------------------------------------------------
# Optional x402 enrichment (OFF by default, pay-per-call)
# --------------------------------------------------------------------------

def fetch_x402_enrichment(base=None, fetcher=None):
    """Best-effort enrichment from a Solana x402 data service.

    Returns (status, payload). Never raises: a 402 (payment required) or any
    network error is reported as a status string so the brief can note it.
    """
    if os.environ.get("X402_ENRICH") != "1":
        return "disabled", None
    base = base or os.environ.get("X402_BASE", DEFAULT_X402_BASE)
    url = base.rstrip("/") + "/premium/new-token-radar"
    try:
        if fetcher is not None:
            return "ok", fetcher(url, {})
        req = urllib.request.Request(url, headers={"accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return "ok", json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 402:
            return "payment_required", None
        return f"http_{exc.code}", None
    except Exception:  # network down, DNS, timeout — enrichment is optional
        return "unavailable", None


# --------------------------------------------------------------------------
# Brief generation
# --------------------------------------------------------------------------

def _money(value):
    if value is None:
        return "n/a"
    return f"${value:,.2f}"


def _price(value):
    """Money formatting that keeps sub-cent token prices readable."""
    if value is None:
        return "n/a"
    if value != 0 and abs(value) < 1:
        text = f"{value:.10f}".rstrip("0")
        if text.endswith("."):
            text += "0"
        return f"${text}"
    return _money(value)


def build_results(pools, tokens_by_addr, cfg, now_ts):
    results = []
    for pool in pools:
        token = tokens_by_addr.get(pool.get("base_token_address"))
        verdict, reasons, age_hours = screen_pool(pool, token, cfg, now_ts)
        results.append({
            "pool": pool,
            "token": token,
            "verdict": verdict,
            "reasons": reasons,
            "age_hours": age_hours,
        })
    return results


def render_brief(results, cfg, now_ts, enrichment_status="disabled"):
    date_str = datetime.fromtimestamp(now_ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = []
    lines.append(f"# Long-Tail Scout — Solana New-Pool Brief — {date_str}")
    lines.append("")
    lines.append(ATTRIBUTION)
    lines.append("")
    passed = [r for r in results if r["verdict"] == "PASS"]
    flagged = [r for r in results if r["verdict"] == "FLAG"]
    lines.append(
        f"Screened {len(results)} pools on {cfg['network']} "
        f"({len(passed)} PASS, {len(flagged)} FLAG). Thresholds: "
        f"min liquidity {_money(cfg['min_liquidity_usd'])}, "
        f"max pool age {cfg['max_pool_age_hours']:g}h, "
        f"min holders {cfg['min_holders'] or 'off'}.")
    lines.append("")
    lines.append("## Screened pools")
    lines.append("")
    lines.append("| Pool | Token | Liquidity | Volume 24h | Age | Verdict | Reasons |")
    lines.append("|---|---|---:|---:|---:|---|---|")
    for r in sorted(results, key=lambda x: (x["verdict"] != "PASS", -(x["pool"]["reserve_in_usd"] or 0))):
        pool, token = r["pool"], r["token"]
        symbol = (token or {}).get("symbol") or "?"
        age = f"{r['age_hours']:.1f}h" if r["age_hours"] is not None else "n/a"
        reasons = "; ".join(r["reasons"]) if r["reasons"] else "—"
        lines.append(
            f"| {pool['name']} | {symbol} | {_money(pool['reserve_in_usd'])} | "
            f"{_money(pool['volume_h24_usd'])} | {age} | **{r['verdict']}** | {reasons} |")
    lines.append("")
    lines.append("## Due-diligence memos — top candidates")
    lines.append("")
    top = sorted(passed, key=lambda x: -(x["pool"]["reserve_in_usd"] or 0))[: cfg["top_memos"]]
    if not top:
        lines.append("No pools passed screening in this run.")
        lines.append("")
    for r in top:
        pool, token = r["pool"], r["token"] or {}
        lines.append(f"### {token.get('name', pool['name'])} ({token.get('symbol', '?')})")
        lines.append("")
        lines.append(f"- Pool: `{pool['pool_address']}` on {pool['dex'] or 'unknown DEX'} "
                     f"(source: {pool['source']})")
        lines.append(f"- Token: `{token.get('address')}`")
        lines.append(f"- Price: {_price(token.get('price_usd'))} "
                     f"(pool base-token price {_price(pool['base_token_price_usd'])})")
        lines.append(f"- Liquidity (pool reserves): {_money(pool['reserve_in_usd'])}")
        lines.append(f"- Volume: {_money(pool['volume_h24_usd'])} (24h), "
                     f"{_money(pool['volume_h1_usd'])} (1h)")
        lines.append(f"- FDV: {_money(token.get('fdv_usd') or pool['fdv_usd'])}; "
                     f"market cap: {_money(token.get('market_cap_usd'))}")
        lines.append(f"- 24h activity: {pool['buys_h24']} buys / {pool['sells_h24']} sells, "
                     f"{pool['buyers_h24']} buyers / {pool['sellers_h24']} sellers, "
                     f"price change {pool['price_change_h24_pct']}% (24h)")
        lines.append(f"- Pool age: {r['age_hours']:.1f}h")
        if token.get("holders") is not None:
            lines.append(f"- Holders: {token['holders']}")
        if token.get("security_fields_exposed"):
            lines.append(
                f"- Mint authority: {token.get('mint_authority') or 'revoked / none'}; "
                f"freeze authority: {token.get('freeze_authority') or 'revoked / none'}")
        else:
            lines.append("- Mint/freeze authority: not exposed by the API for this token")
        lines.append(f"- Total supply: {token.get('total_supply')}")
        lines.append("")
    lines.append("## Enrichment")
    lines.append("")
    if enrichment_status == "disabled":
        lines.append("x402 enrichment: disabled (set X402_ENRICH=1 to enable; "
                     "those endpoints are pay-per-call). Brief produced from "
                     "CoinGecko data alone.")
    elif enrichment_status == "payment_required":
        lines.append("x402 enrichment: enabled but the service answered HTTP 402 "
                     "(payment required); brief produced from CoinGecko data alone.")
    elif enrichment_status == "ok":
        lines.append("x402 enrichment: enabled; supplementary new-token radar data "
                     "was fetched from the Solana x402 service.")
    else:
        lines.append(f"x402 enrichment: enabled but unavailable ({enrichment_status}); "
                     "brief produced from CoinGecko data alone.")
    lines.append("")
    lines.append("---")
    lines.append(ATTRIBUTION)
    lines.append("")
    return "\n".join(lines)


def results_to_json(results, cfg, now_ts, enrichment_status="disabled"):
    return {
        "generated_at": datetime.fromtimestamp(now_ts, tz=timezone.utc).isoformat(),
        "network": cfg["network"],
        "attribution": ATTRIBUTION,
        "config": cfg,
        "enrichment": enrichment_status,
        "results": [
            {
                "pool": r["pool"],
                "token": r["token"],
                "verdict": r["verdict"],
                "reasons": r["reasons"],
                "age_hours": r["age_hours"],
            }
            for r in results
        ],
    }


# --------------------------------------------------------------------------
# Pipeline + CLI
# --------------------------------------------------------------------------

def run(client, cfg, now_ts):
    new_resp = client.new_pools(cfg["network"])
    trending_resp = client.trending_pools(cfg["network"]) if cfg["include_trending"] else {"data": []}
    pools = merge_pools(new_resp, trending_resp)
    tokens = {}
    for pool in pools:
        addr = pool.get("base_token_address")
        if addr and addr not in tokens:
            try:
                tokens[addr] = parse_token(client.token_info(cfg["network"], addr))
            except Exception:
                tokens[addr] = None
    results = build_results(pools, tokens, cfg, now_ts)
    enrichment_status, _payload = fetch_x402_enrichment()
    return results, enrichment_status


def main(argv=None):
    parser = argparse.ArgumentParser(description="Long-Tail Scout — Solana new-pool screening agent")
    parser.add_argument("--demo", action="store_true",
                        help="run against bundled fixture responses (no API key needed)")
    parser.add_argument("--fixtures-dir", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures"))
    parser.add_argument("--config", default=None, help="JSON config file")
    parser.add_argument("--min-liquidity", type=float, default=None)
    parser.add_argument("--max-age-hours", type=float, default=None)
    parser.add_argument("--min-holders", type=int, default=None)
    parser.add_argument("--top", type=int, default=None, help="number of due-diligence memos")
    parser.add_argument("--now", type=int, default=None,
                        help="epoch seconds to treat as now (default: current time; "
                             "in demo mode, latest fixture pool creation + 1h)")
    parser.add_argument("--out-md", default="brief.md")
    parser.add_argument("--out-json", default="brief.json")
    args = parser.parse_args(argv)

    cfg = load_config(args.config, {
        "min_liquidity_usd": args.min_liquidity,
        "max_pool_age_hours": args.max_age_hours,
        "min_holders": args.min_holders,
        "top_memos": args.top,
    })

    if args.demo:
        client = FixtureClient(args.fixtures_dir)
    else:
        client = CoinGeckoClient()

    if args.now is not None:
        now_ts = args.now
    elif args.demo:
        pools_preview = merge_pools(client.new_pools(cfg["network"]),
                                    client.trending_pools(cfg["network"]))
        latest = max((p["created_at_timestamp"] or 0) for p in pools_preview)
        now_ts = latest + 3600
    else:
        now_ts = int(time.time())

    results, enrichment_status = run(client, cfg, now_ts)
    brief = render_brief(results, cfg, now_ts, enrichment_status)
    with open(args.out_md, "w", encoding="utf-8") as fh:
        fh.write(brief)
    with open(args.out_json, "w", encoding="utf-8") as fh:
        json.dump(results_to_json(results, cfg, now_ts, enrichment_status), fh, indent=2)
    passed = sum(1 for r in results if r["verdict"] == "PASS")
    print(f"Screened {len(results)} pools: {passed} PASS, {len(results) - passed} FLAG")
    print(f"Wrote {args.out_md} and {args.out_json}")
    print(ATTRIBUTION)
    return 0


if __name__ == "__main__":
    sys.exit(main())
