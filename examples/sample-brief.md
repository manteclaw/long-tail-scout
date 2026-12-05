# Long-Tail Scout — Solana New-Pool Brief — 2026-12-03 11:00 UTC

Data by CoinGecko API

Screened 6 pools on solana (2 PASS, 4 FLAG). Thresholds: min liquidity $10,000.00, max pool age 48h, min holders 100.

## Screened pools

| Pool | Token | Liquidity | Volume 24h | Age | Verdict | Reasons |
|---|---|---:|---:|---:|---|---|
| CLEAN / SOL | CLEAN | $85,000.00 | $120,000.00 | 2.0h | **PASS** | — |
| STEADY / SOL | STEADY | $25,000.00 | $31,000.00 | 9.0h | **PASS** | — |
| OLDIE / SOL | OLDIE | $150,000.00 | $201,000.00 | 95.0h | **FLAG** | pool age 95.0h exceeds max 48h window |
| FROST / SOL | FROST | $60,000.00 | $88,000.00 | 7.0h | **FLAG** | freeze authority still live (holder balances can be frozen) |
| MINTY / SOL | MINTY | $42,000.00 | $66,000.00 | 4.0h | **FLAG** | mint authority still live (new supply can be minted) |
| THIN / SOL | THIN | $3,200.00 | $4,100.00 | 1.0h | **FLAG** | liquidity $3,200 below minimum $10,000; holders 12 below minimum 100 |

## Due-diligence memos — top candidates

### Clean Token (CLEAN)

- Pool: `PoolA777777777777777777777777777777777777777` on raydium (source: new+trending)
- Token: `TokenA11111111111111111111111111111111111111`
- Price: $0.0042 (pool base-token price $0.0042)
- Liquidity (pool reserves): $85,000.00
- Volume: $120,000.00 (24h), $8,000.00 (1h)
- FDV: $420,000.00; market cap: $398,000.00
- 24h activity: 940 buys / 610 sells, 402 buyers / 288 sellers, price change 18.5% (24h)
- Pool age: 2.0h
- Holders: 412
- Mint authority: revoked / none; freeze authority: revoked / none
- Total supply: 100000000

### Steady Token (STEADY)

- Pool: `PoolF777777777777777777777777777777777777777` on orca (source: new+trending)
- Token: `TokenF66666666666666666666666666666666666666`
- Price: $0.0009 (pool base-token price $0.0009)
- Liquidity (pool reserves): $25,000.00
- Volume: $31,000.00 (24h), $1,900.00 (1h)
- FDV: $132,000.00; market cap: $121,000.00
- 24h activity: 388 buys / 240 sells, 171 buyers / 120 sellers, price change 5.7% (24h)
- Pool age: 9.0h
- Holders: 180
- Mint authority: revoked / none; freeze authority: revoked / none
- Total supply: 146666666

## Enrichment

x402 enrichment: disabled (set X402_ENRICH=1 to enable; those endpoints are pay-per-call). Brief produced from CoinGecko data alone.

---
Data by CoinGecko API
