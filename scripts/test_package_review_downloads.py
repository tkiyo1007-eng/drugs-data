import io
import socket
import ssl
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import audit_package_watch as audit


URL = "https://example.org/notice.pdf"


class Response(io.BytesIO):
    status = 200
    headers = {}


class PackageDownloadTests(unittest.TestCase):
    def setUp(self):
        self.report = {}
        self.open = self.enter_patch("urlopen")
        self.sleep = self.enter_patch("time.sleep")
        self.clock = self.enter_patch("time.monotonic")
        self.clock.return_value = 0
        self.downloads = audit.Downloads(self.report)

    def enter_patch(self, name):
        target = patch("audit_package_watch." + name)
        self.addCleanup(target.stop)
        return target.start()

    def test_normal_response_needs_no_retry(self):
        self.open.return_value = Response(b"original")
        self.assertEqual(self.downloads.get("資料", URL), b"original")
        self.open.assert_called_once()
        self.sleep.assert_not_called()
        self.assertFalse(self.report["retries"])

    def test_retry_once_on_same_url_after_connection_or_read_error(self):
        class SlowResponse(Response):
            def read(self, size):
                raise TimeoutError("read timed out")

        short = Response(b"cut")
        short.headers = {"Content-Length": "99"}
        interrupted = Response(b"")
        interrupted.headers = {"Content-Length": "99"}
        for fault in (URLError(TimeoutError("timed out")), socket.timeout(), ConnectionResetError(),
                      URLError(socket.gaierror(socket.EAI_AGAIN, "temporary")),
                      HTTPError(URL, 503, "unavailable", {}, io.BytesIO()), SlowResponse(), short, interrupted):
            with self.subTest(fault=fault):
                self.open.reset_mock()
                self.sleep.reset_mock()
                self.open.side_effect = [fault, Response(b"restored")]
                self.assertEqual(audit.Downloads({}).get("資料", URL), b"restored")
                self.sleep.assert_called_once_with(15)
                self.assertEqual([call.args[0].full_url for call in self.open.call_args_list], [URL, URL])

    def test_no_retry_for_denied_missing_rate_limited_or_invalid_responses(self):
        for fault in (HTTPError(URL, 403, "denied", {}, None), HTTPError(URL, 404, "gone", {}, None),
                      HTTPError(URL, 429, "limited", {}, None),
                      HTTPError(URL, 503, "busy", {"Retry-After": "60"}, None),
                      URLError(ssl.SSLCertVerificationError()), URLError("unknown url type"),
                      URLError(socket.gaierror(socket.EAI_NONAME, "not found")), Response(b"")):
            with self.subTest(fault=fault):
                self.open.reset_mock()
                self.open.side_effect = [fault]
                with self.assertRaises((URLError, ValueError)):
                    audit.Downloads({}).get("資料", URL)
                self.open.assert_called_once()
                self.sleep.assert_not_called()

    def test_keep_time_for_remaining_sources_and_record_skipped_retry(self):
        self.clock.return_value = 450
        self.open.side_effect = [TimeoutError("timed out")]
        with self.assertRaises(TimeoutError):
            self.downloads.get("資料", URL)
        self.sleep.assert_not_called()
        self.open.assert_called_once()
        self.assertFalse(self.report["retries"]["資料"]["attempted"])
