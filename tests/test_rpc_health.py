import unittest
from unittest.mock import patch

import rpc_health


class RPCHealthTests(unittest.TestCase):
    def _rpc(self, chain_id=1, timestamp=1000):
        def fake(_url, method, _params, _timeout):
            if method == "eth_chainId":
                return hex(chain_id)
            if method == "eth_blockNumber":
                return "0x10"
            if method == "eth_getBlockByNumber":
                return {"timestamp": hex(timestamp)}
            raise AssertionError(method)
        return fake



    def test_rpc_error_omits_untrusted_data_and_bounds_message(self):
        import json
        from unittest.mock import MagicMock, patch
        import rpc_health as target

        secret_payload = "PRIVATE_RPC_DIAGNOSTIC_" + ("x" * 2000)
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({
            "jsonrpc": "2.0",
            "id": 1,
            "error": {"code": -32000, "message": "  " + ("failure " * 100), "data": secret_payload},
        }).encode()
        with patch.object(target.request, "urlopen", return_value=response):
            with self.assertRaises(RuntimeError) as caught:
                target.rpc_call("https://rpc.invalid", "eth_chainId", [], 2)

        message = str(caught.exception)
        self.assertIn("JSON-RPC error -32000:", message)
        self.assertNotIn(secret_payload, message)
        self.assertLessEqual(len(message.split(": ", 1)[1]), 512)

    def test_rpc_call_rejects_invalid_envelope(self):
        import json
        response = unittest.mock.MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(
            {"jsonrpc": "1.0", "id": 1, "result": "0x1"}
        ).encode()
        with patch.object(rpc_health.request, "urlopen", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "envelope"):
                rpc_health.rpc_call("https://rpc.invalid", "eth_chainId", [], 2)

    def test_rpc_call_rejects_missing_result(self):
        import json
        response = unittest.mock.MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(
            {"jsonrpc": "2.0", "id": 1}
        ).encode()
        with patch.object(rpc_health.request, "urlopen", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "missing result"):
                rpc_health.rpc_call("https://rpc.invalid", "eth_chainId", [], 2)

    def test_rpc_call_rejects_oversized_response(self):
        response = unittest.mock.MagicMock()
        response.__enter__.return_value.read.return_value = b"x" * (rpc_health.MAX_RESPONSE_BYTES + 1)
        with patch.object(rpc_health.request, "urlopen", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "1 MiB safety limit"):
                rpc_health.rpc_call("https://rpc.invalid", "eth_chainId", [], 2)

    def test_rpc_call_reports_invalid_utf8_or_json(self):
        for raw in (b"\\xff", b"not-json"):
            response = unittest.mock.MagicMock()
            response.__enter__.return_value.read.return_value = raw
            with patch.object(rpc_health.request, "urlopen", return_value=response):
                with self.subTest(raw=raw), self.assertRaisesRegex(RuntimeError, "invalid JSON"):
                    rpc_health.rpc_call("https://rpc.invalid", "eth_chainId", [], 2)

    def test_rpc_call_rejects_malformed_error(self):
        import json
        response = unittest.mock.MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(
            {"jsonrpc": "2.0", "id": 1, "error": "invalid"}
        ).encode()
        with patch.object(rpc_health.request, "urlopen", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "error object"):
                rpc_health.rpc_call("https://rpc.invalid", "eth_chainId", [], 2)

    def test_rpc_call_rejects_unsafe_urls_and_timeouts(self):
        for url in ("file:///tmp/rpc", "https://user:secret@rpc.invalid"):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "RPC URL"):
                rpc_health.rpc_call(url, "eth_chainId", [], 2)
        for timeout in (0, -1, float("nan"), float("inf"), True):
            with self.subTest(timeout=timeout), self.assertRaisesRegex(ValueError, "timeout"):
                rpc_health.rpc_call("https://rpc.invalid", "eth_chainId", [], timeout)

    def test_parse_quantity_rejects_malformed_rpc_values(self):
        for value in (None, 16, "0x", "0x00", "10", "0xgg"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "quantity"):
                rpc_health.parse_quantity(value, "block")

    def test_parse_quantity_accepts_canonical_values(self):
        self.assertEqual(rpc_health.parse_quantity("0x0", "block"), 0)
        self.assertEqual(rpc_health.parse_quantity("0x10", "block"), 16)

    def test_safe_url_redacts_provider_path_and_query(self):
        self.assertEqual(
            rpc_health.safe_url("https://rpc.example/secret/token?key=private#fragment"),
            "https://rpc.example/",
        )

    def test_failure_result_redacts_provider_credentials(self):
        endpoint = "https://rpc.example/secret/path?token=private"
        with patch.object(rpc_health, "rpc_call", side_effect=RuntimeError(endpoint)):
            result = rpc_health.check_endpoint(endpoint, 180, 2)
        self.assertEqual(result["url"], "https://rpc.example/")
        self.assertNotIn("private", result["error"])
        self.assertIn("https://rpc.example/", result["error"])

    def test_safe_url_handles_malformed_port_without_leaking_path(self):
        self.assertEqual(
            rpc_health.safe_url("https://rpc.example:bad/private?token=secret"),
            "https://rpc.example/",
        )

    def test_main_rejects_nonfinite_timeout(self):
        from argparse import Namespace
        for timeout in (float("nan"), float("inf"), 0):
            args = Namespace(urls=["https://rpc.invalid"], timeout=timeout,
                             stale_seconds=180, max_future_seconds=30,
                             expected_chain_id=None, json=True)
            with self.subTest(timeout=timeout), patch.object(
                rpc_health, "parse_args", return_value=args
            ):
                with self.assertRaisesRegex(SystemExit, "finite number"):
                    rpc_health.main()

    def test_healthy_endpoint(self):
        with patch.object(rpc_health, "rpc_call", side_effect=self._rpc()), patch.object(rpc_health.time, "time", return_value=1100):
            result = rpc_health.check_endpoint("https://rpc.invalid", 180, 2, expected_chain_id=1)
        self.assertTrue(result["healthy"])
        self.assertEqual(result["block_age_seconds"], 100)
        self.assertIsNone(result["error"])

    def test_rejects_stale_block(self):
        with patch.object(rpc_health, "rpc_call", side_effect=self._rpc()), patch.object(rpc_health.time, "time", return_value=1300):
            result = rpc_health.check_endpoint("https://rpc.invalid", 180, 2)
        self.assertFalse(result["healthy"])
        self.assertIn("stale", result["error"])

    def test_rejects_future_timestamp_beyond_skew(self):
        with patch.object(rpc_health, "rpc_call", side_effect=self._rpc(timestamp=1000)), patch.object(rpc_health.time, "time", return_value=900):
            result = rpc_health.check_endpoint("https://rpc.invalid", 180, 2, max_future_seconds=30)
        self.assertFalse(result["healthy"])
        self.assertIn("future", result["error"])

    def test_rejects_wrong_chain_id(self):
        with patch.object(rpc_health, "rpc_call", side_effect=self._rpc(chain_id=5)), patch.object(rpc_health.time, "time", return_value=1100):
            result = rpc_health.check_endpoint("https://rpc.invalid", 180, 2, expected_chain_id=1)
        self.assertFalse(result["healthy"])
        self.assertIn("chain ID mismatch", result["error"])

    def test_rpc_failure_is_reported_as_unhealthy(self):
        with patch.object(rpc_health, "rpc_call", side_effect=TimeoutError("timed out")):
            result = rpc_health.check_endpoint("https://rpc.invalid", 180, 2)
        self.assertFalse(result["healthy"])
        self.assertIn("timed out", result["error"])


if __name__ == "__main__":
    unittest.main()
