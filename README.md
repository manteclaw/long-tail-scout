# Long-Tail Scout

A Solana new-pool screening and token due-diligence agent. It pulls the
newest and trending pools on Solana, screens every pool's base token against
configurable safety and liquidity rules, and writes a daily brief —
Markdown plus JSON — with a verdict for each pool and a short
due-diligence memo for the top candidates. Every figure in the brief is
taken directly from the API response; nothing is estimated.

Built for the Superteam × CoinGecko "Long Tail" hackathon (AI Agents track),
December 2026.

Data by CoinGecko API.

## What it does

1. Fetches new pools and trending pools on Solana from the CoinGecko
   Onchain API and merges them (deduped by pool address).
2. Fetches token info for each pool's base token.
3. Screens each pool against configurable rules:
   - minimum liquidity (pool reserves, USD)
   - pool age window (minimum / maximum age)
   - mint authority still live → FLAG (new supply can be minted)
   - freeze authority still live → FLAG (holder balances can be frozen)
   - minimum holder count, where the API exposes it
4. Emits a verdict per pool — **PASS** or **FLAG** with reasons — and a
   due-diligence memo (price, liquidity, volume, FDV/market cap, 24h
   buy/sell activity, holders, mint/freeze authority status, total supply)
   for the top passing candidates.

## Screenshots

Demo mode — bundled sample responses, no API key. Live mode runs the
identical pipeline on live CoinGecko Onchain data.

![Demo run and test suite](screenshots/01-demo-run.png)

![Screened pools: PASS/FLAG verdicts with reasons](screenshots/02-brief-table.png)

![Due-diligence memo for a passing candidate](screenshots/03-memo.png)

Data by CoinGecko API.

## Setup

Requirements: Python 3.9+, standard library only — nothing to install.

```bash
git clone <this repo>
cd long-tail-scout
cp .env.example .env   # then fill in your key (see below)
```

Environment variables:

| Variable | Required | Meaning |
|---|---|---|
| `COINGECKO_API_KEY` | live mode only | Your CoinGecko API key. Never commit a real key. |
| `COINGECKO_API_PLAN` | no | `pro` (Analyst/Pro keys, default) or `demo` (free Demo keys). |
| `X402_ENRICH` | no | Set to `1` to enable the optional pay-per-call x402 enrichment layer. Off by default. |
| `X402_BASE` | no | Override the x402 service base URL. |

The shell does not source `.env` automatically; export the variables (or
use a tool like `direnv`) before running:

```bash
export COINGECKO_API_KEY="your-key-here"
export COINGECKO_API_PLAN="pro"     # or "demo" for a free Demo key
```

## How to run

### Demo mode — no key at all

Runs the full pipeline against the bundled sample API responses in
`fixtures/`:

```bash
python3 long-tail-scout.py --demo --out-md brief.md --out-json brief.json
```

Real output produced this way is checked in at
[`examples/sample-brief.md`](examples/sample-brief.md) and
[`examples/sample-brief.json`](examples/sample-brief.json) — demo-mode
output on the bundled fixtures, not live market data.

### Live mode

```bash
python3 long-tail-scout.py --out-md brief.md --out-json brief.json
```

### Options

```bash
python3 long-tail-scout.py \
  --config config.example.json \  # JSON thresholds file (see config.example.json)
  --min-liquidity 25000 \         # override: minimum pool liquidity (USD)
  --max-age-hours 24 \            # override: maximum pool age
  --min-holders 250 \             # override: minimum holder count
  --top 5                         # number of due-diligence memos
```

### Tests

```bash
python3 -m unittest test_long_tail_scout -v
```

The suite is fixture-driven and makes no network calls: it covers the
screening rules (liquidity, age, mint/freeze authority, holders), pool
merging/dedup, brief generation, the CoinGecko client plan/URL/header
selection, and the x402 enrichment gating.

## How CoinGecko API is used

All market data comes from the CoinGecko API's Onchain endpoints
(network `solana`):

- `GET /onchain/networks/solana/new_pools` — newly created pools
- `GET /onchain/networks/solana/trending_pools` — trending pools
- `GET /onchain/networks/solana/tokens/{address}` — token info: price,
  supply, FDV, market cap, volume, holder count, and — where the API
  exposes them — mint and freeze authority fields used by the security
  screening rules

Plan handling: with `COINGECKO_API_PLAN=pro` the client calls
`https://pro-api.coingecko.com/api/v3` and sends the key as
`x-cg-pro-api-key` (this is the shape an Analyst-plan key uses). With
`COINGECKO_API_PLAN=demo` it calls `https://api.coingecko.com/api/v3`
with `x-cg-demo-api-key`, so the same code also runs on a free Demo key.

Every output file (Markdown brief and JSON) carries the attribution line
**"Data by CoinGecko API"**.

## How Solana is used

Solana is the chain under analysis: every pool, token, liquidity figure,
and transaction count in the brief describes Solana on-chain activity
(Solana DEX pools such as Raydium and Orca), retrieved through the
CoinGecko Onchain API's Solana network endpoints.

Optionally, the agent can enrich a run with a Solana-native x402 data
service (`/premium/new-token-radar` on a pay-per-call Solana x402 API).
That layer is **off by default** (`X402_ENRICH=1` to enable) because the
endpoints are pay-per-call; the agent runs end-to-end on CoinGecko data
alone, and if the service answers HTTP 402 the brief simply notes that
enrichment was unavailable and continues.

## What was built from 1 Dec — prior-work disclosure

- **Long-Tail Scout itself is new**: the screening engine, the
  due-diligence memo generator, the brief pipeline, the CoinGecko Onchain
  client, fixtures, and tests were all built in December 2026 for this
  hackathon.
- **Prior work (disclosed)**: the Solana x402 data service referenced by
  the optional enrichment layer — a pay-per-call API of 199 endpoints,
  live since November 2026 — predates the hackathon. It is used only as
  an optional data source, is disabled by default, and no part of the
  screening or brief logic depends on it. The entry does not resubmit
  that service as the hackathon project.

## License

MIT — see `LICENSE`.

---
<!-- manteclaw-funnel -->
**More from Manteclaw:** free MCP server with 100 tools (no API key) — add `https://manteclaw-mcp-lite.fly.dev/mcp` to your MCP client. Paid per-call x402 APIs (signed receipts, five chains): https://manteclaw-x402.fly.dev/ · Offline dev-tool bundles: [Protocol Dev Toolkit](https://payhip.com/b/ek1vQ) and more at https://payhip.com/Manteclaw
