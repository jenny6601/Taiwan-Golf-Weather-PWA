import gzip
import io
import json
import unittest
from email.message import Message
from unittest.mock import patch
import urllib.error
import importlib.util
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "visual_crossing_pilot.py"
SPEC = importlib.util.spec_from_file_location("visual_crossing_pilot", MODULE_PATH)
vc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vc)


class FakeResponse:
    def __init__(self, payload, headers=None):
        self.payload = payload
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


class VisualCrossingRetryTests(unittest.TestCase):
    def test_429_gzip_error_body_is_decoded_and_retried(self):
        headers = Message()
        headers["Content-Encoding"] = "gzip"
        headers["Retry-After"] = "2"
        error = urllib.error.HTTPError(
            "https://example.invalid", 429, "Too Many Requests",
            headers, io.BytesIO(gzip.compress(b"rate limit exceeded"))
        )
        success = FakeResponse(json.dumps({"ok": True}).encode(), {})
        with patch.object(vc.urllib.request, "urlopen", side_effect=[error, success]) as opened, \
             patch.object(vc.time, "sleep") as sleep:
            result = vc.get_json("https://example.invalid")
        self.assertEqual(result, {"ok": True})
        self.assertEqual(opened.call_count, 2)
        sleep.assert_called_once_with(2.0)

    def test_429_gzip_error_body_is_decoded_without_content_encoding_header(self):
        def make_error():
            return urllib.error.HTTPError(
                "https://example.invalid", 429, "Too Many Requests",
                Message(), io.BytesIO(gzip.compress(b"maximum concurrent jobs exceeded"))
            )
        with patch.object(
            vc.urllib.request, "urlopen",
            side_effect=[make_error() for _ in range(5)]
        ):
            with patch.object(vc.time, "sleep"):
                with self.assertRaisesRegex(RuntimeError, "maximum concurrent jobs exceeded"):
                    vc.get_json("https://example.invalid")

    def test_429_without_retry_after_uses_backoff(self):
        headers = Message()
        error = urllib.error.HTTPError(
            "https://example.invalid", 429, "Too Many Requests",
            headers, io.BytesIO(b"rate limit")
        )
        success = FakeResponse(json.dumps({"ok": True}).encode(), {})
        with patch.object(vc.urllib.request, "urlopen", side_effect=[error, success]), \
             patch.object(vc.time, "sleep") as sleep:
            result = vc.get_json("https://example.invalid")
        self.assertEqual(result, {"ok": True})
        sleep.assert_called_once_with(15.0)


if __name__ == "__main__":
    unittest.main()
