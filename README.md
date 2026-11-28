# RPC Health Monitor

[![CI](https://github.com/SamAlpha1/RPCHealthMonitor/actions/workflows/ci.yml/badge.svg)](https://github.com/SamAlpha1/RPCHealthMonitor/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

A lightweight, read-only command-line health checker for EVM-compatible JSON-RPC endpoints. It measures request latency, verifies chain identity, checks the latest block, and detects stale or future-dated block timestamps.

## Features

- Check one or multiple EVM JSON-RPC endpoints in one invocation
- Measure end-to-end latency for the three required RPC calls
- Read chain ID, latest block number, and latest block timestamp
- Enforce an expected chain ID and configurable stale/future-clock thresholds
- Emit human-readable output or structured JSON for scripts and monitoring
- Bound response bodies to 1 MiB and sanitize endpoint URLs in reports
- Standard-library only; no third-party Python runtime dependencies

## Requirements

- Python 3.10+

## Quick start

```bash
git clone https://github.com/SamAlpha1/RPCHealthMonitor.git
cd RPCHealthMonitor
python rpc_health.py https://ethereum-rpc.publicnode.com
```

Check several endpoints:

```bash
python rpc_health.py \
  https://ethereum-rpc.publicnode.com \
  https://eth.llamarpc.com
```

Use environment configuration:

```bash
cp .env.example .env
export RPC_URLS="https://ethereum-rpc.publicnode.com,https://eth.llamarpc.com"
python rpc_health.py
```

## Operational checks

Require Ethereum mainnet (chain ID 1), reject blocks older than five minutes, and allow at most 15 seconds of future clock skew:

```bash
python rpc_health.py https://ethereum-rpc.publicnode.com \
  --expected-chain-id 1 \
  --stale-seconds 300 \
  --max-future-seconds 15 \
  --timeout 8
```

A future-dated latest block is unhealthy; it is never silently clamped to age zero. Invalid thresholds and non-finite/non-positive timeouts are rejected before network requests.

## JSON output

Use `--json` for automation:

```bash
python rpc_health.py https://ethereum-rpc.publicnode.com --expected-chain-id 1 --json
```

Each endpoint produces one object with a stable set of fields:

```json
[
  {
    "url": "https://ethereum-rpc.publicnode.com/",
    "healthy": true,
    "chain_id": 1,
    "block_number": 21000000,
    "block_time_utc": "2024-07-01T12:00:00+00:00",
    "block_age_seconds": 12,
    "latency_ms": 84.6,
    "error": null
  }
]
```

The values above are illustrative, not a live service measurement. Endpoint paths, query strings, and fragments are intentionally omitted from the reported URL because RPC providers sometimes place credentials in those components.

## Exit codes

- `0`: every endpoint passed
- `2`: at least one endpoint failed, returned a stale/future block, or reported an unexpected chain ID
- Invalid command-line configuration exits before endpoint checks

## Development and tests

```bash
python -m unittest discover -s tests -v
python -m py_compile rpc_health.py
```

CI tests Python 3.11, 3.12, and 3.13. Tests use mocked JSON-RPC responses; they do not depend on public RPC availability.

## Security and scope

This utility only performs read-only JSON-RPC calls. It never needs a wallet, seed phrase, or private key. It does not submit transactions or guarantee endpoint correctness; a healthy response only confirms that the endpoint passed the configured checks at the time of the request.

---

## More from SamAlpha1

Before running unfamiliar GitHub or Web3 code, scan the account and its public repositories with **[GitHub Trust Auditor](https://samalpha1.github.io/GitHubTrustAuditor/)**.

Maintained by **[SamAlpha1](https://github.com/SamAlpha1)** · Follow **[@samalpha_ on X](https://x.com/samalpha_)**
