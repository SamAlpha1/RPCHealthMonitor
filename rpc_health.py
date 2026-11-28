#!/usr/bin/env python3
"""Read-only health checks for EVM-compatible JSON-RPC endpoints."""

from __future__ import annotations

import argparse
import json
import math
import os
import time
from datetime import datetime, timezone
from typing import Any
from urllib import parse, request

MAX_RESPONSE_BYTES = 1_048_576


def parse_quantity(value: Any, field: str) -> int:
    """Parse a canonical JSON-RPC QUANTITY value."""
    import re

    if not isinstance(value, str) or re.fullmatch(r"0x(?:0|[1-9a-fA-F][0-9a-fA-F]*)", value) is None:
        raise ValueError(f"{field} must be a valid 0x-prefixed JSON-RPC quantity")
    return int(value[2:], 16)


def safe_url(url: str) -> str:
    """Hide path, query, and fragment data that may contain provider credentials."""
    parsed = parse.urlsplit(url)
    host = parsed.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    try:
        port = parsed.port
    except ValueError:
        port = None
    if port is not None:
        host = f"{host}:{port}"
    return parse.urlunsplit((parsed.scheme, host, "/", "", ""))


def rpc_call(url: str, method: str, params: list[Any], timeout: float) -> Any:
    parsed_url = parse.urlsplit(url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
        raise ValueError("RPC URL must be an absolute HTTP(S) URL with a hostname")
    if parsed_url.username is not None or parsed_url.password is not None:
        raise ValueError("RPC URL must not embed credentials")
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be a finite positive number")
    if not isinstance(method, str) or not method or not isinstance(params, list):
        raise ValueError("JSON-RPC method and params are invalid")
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    req = request.Request(url, data=payload, headers={"Content-Type": "application/json", "User-Agent": "RPCHealthMonitor/1.0"})
    with request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise RuntimeError("RPC response exceeds the 1 MiB safety limit")
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("RPC endpoint returned invalid JSON") from exc
    if (
        not isinstance(body, dict)
        or body.get("jsonrpc") != "2.0"
        or type(body.get("id")) is not int
        or body.get("id") != 1
    ):
        raise RuntimeError("Invalid JSON-RPC response envelope")
    if body.get("error") is not None:
        error = body["error"]
        if not isinstance(error, dict) or isinstance(error.get("code"), bool) or not isinstance(error.get("code"), int) or not isinstance(error.get("message"), str):
            raise RuntimeError("Invalid JSON-RPC error object")
        safe_message = " ".join(error["message"].split())[:512] or "unspecified RPC error"
        raise RuntimeError(f"JSON-RPC error {error['code']}: {safe_message}")
    if "result" not in body:
        raise RuntimeError("JSON-RPC response is missing result")
    return body["result"]


def check_endpoint(
    url: str,
    stale_seconds: int,
    timeout: float,
    expected_chain_id: int | None = None,
    max_future_seconds: int = 30,
) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        chain_id = parse_quantity(rpc_call(url, "eth_chainId", [], timeout), "eth_chainId")
        block_hex = rpc_call(url, "eth_blockNumber", [], timeout)
        block_number = parse_quantity(block_hex, "eth_blockNumber")
        block = rpc_call(url, "eth_getBlockByNumber", [block_hex, False], timeout)
        if not isinstance(block, dict) or "timestamp" not in block:
            raise ValueError("eth_getBlockByNumber returned a malformed block")
        block_ts = parse_quantity(block["timestamp"], "block timestamp")
        age = int(time.time() - block_ts)
        latency_ms = round((time.perf_counter() - started) * 1000, 1)
        reason = None
        if age > stale_seconds:
            reason = f"latest block is stale ({age}s > {stale_seconds}s)"
        elif age < -max_future_seconds:
            reason = f"latest block timestamp is {-age}s in the future"
        elif expected_chain_id is not None and chain_id != expected_chain_id:
            reason = f"chain ID mismatch (expected {expected_chain_id}, got {chain_id})"
        healthy = reason is None
        return {
            "url": safe_url(url),
            "healthy": healthy,
            "chain_id": chain_id,
            "block_number": block_number,
            "block_time_utc": datetime.fromtimestamp(block_ts, tz=timezone.utc).isoformat(),
            "block_age_seconds": age,
            "latency_ms": latency_ms,
            "error": reason,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "url": safe_url(url),
            "healthy": False,
            "chain_id": None,
            "block_number": None,
            "block_time_utc": None,
            "block_age_seconds": None,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "error": str(exc).replace(url, safe_url(url)),
        }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check EVM JSON-RPC endpoint health.")
    parser.add_argument("urls", nargs="*", help="RPC URLs. If omitted, RPC_URLS is used.")
    parser.add_argument("--stale-seconds", type=int, default=180, help="Maximum acceptable latest-block age.")
    parser.add_argument("--timeout", type=float, default=10.0, help="HTTP timeout per RPC call in seconds.")
    parser.add_argument("--expected-chain-id", type=int, help="Fail endpoints that report a different chain ID.")
    parser.add_argument("--max-future-seconds", type=int, default=30, help="Maximum accepted future block timestamp skew.")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of a table.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    urls = list(args.urls)
    if not urls:
        urls = [item.strip() for item in os.getenv("RPC_URLS", "").split(",") if item.strip()]
    if not urls:
        raise SystemExit("Provide at least one RPC URL or set RPC_URLS.")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        raise SystemExit("--timeout must be a finite number greater than zero.")
    if args.stale_seconds < 0 or args.max_future_seconds < 0:
        raise SystemExit("Block age thresholds must be zero or greater.")
    if args.expected_chain_id is not None and args.expected_chain_id < 0:
        raise SystemExit("--expected-chain-id must be zero or greater.")

    results = [
        check_endpoint(url, args.stale_seconds, args.timeout, args.expected_chain_id, args.max_future_seconds)
        for url in urls
    ]
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for item in results:
            state = "OK" if item["healthy"] else "FAIL"
            if item["error"]:
                print(f"[{state}] {item['url']}  latency={item['latency_ms']}ms  error={item['error']}")
            else:
                print(
                    f"[{state}] {item['url']}  chain={item['chain_id']}  block={item['block_number']}  "
                    f"age={item['block_age_seconds']}s  latency={item['latency_ms']}ms"
                )
    return 0 if all(item["healthy"] for item in results) else 2


if __name__ == "__main__":
    raise SystemExit(main())
