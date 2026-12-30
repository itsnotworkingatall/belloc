"""catalog.download па сетцы: абрыў сувязі, дакачка з Range, стары .part, памылкі сервера.

Сетка — падробная: catalog._opener аддае адказы з гэтага файла, а не з інтэрнэту."""
import hashlib
import io
import os
import shutil
import ssl
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from belloc import catalog

URL = "https://github.com/x/releases/download/v1/pkg-1.0.zip"
DATA = bytes(range(256)) * 40                    # 10 КБ


class Response(io.BytesIO):
    def __init__(self, body: bytes, status=200, headers=None, cut=None):
        """cut — колькі байтаў аддаць, пакуль «сувязь абарвецца» (read верне b"", як http.client)."""
        super().__init__(body[:cut] if cut is not None else body)
        self.status, self.headers = status, headers or {}


class Server:
    """Адказвае паводле Range; plan — спіс на кожны запыт: None (як трэба), лік (абарваць
    пасля стольких байтаў), "norange" (Range ігнараваць), "norange_cut" (ігнараваць Range
    і абарваць пасля 4000 байтаў), выключэнне (кінуць)."""
    def __init__(self, data: bytes, plan=()):
        self.data, self.plan, self.ranges = data, list(plan), []

    def open(self, req, timeout=None):
        rng = req.get_header("Range")
        self.ranges.append(rng)
        step = self.plan.pop(0) if self.plan else None
        if isinstance(step, BaseException):
            raise step
        if step == "norange_cut":
            step, rng = 4000, None
        start = int(rng[6:-1]) if rng and step != "norange" else 0
        if start >= len(self.data) and start:
            raise urllib.error.HTTPError(req.full_url, 416, "Range Not Satisfiable", {}, None)
        body = self.data[start:]
        headers = {"Content-Length": str(len(body))}
        status = 200
        if start:
            status = 206
            headers["Content-Range"] = f"bytes {start}-{len(self.data) - 1}/{len(self.data)}"
        return Response(body, status, headers, step if isinstance(step, int) else None)


class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.cache = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cache, True)
        real_opener, real_delay = catalog._opener, catalog.RETRY_DELAY
        catalog.RETRY_DELAY = 0
        self.addCleanup(setattr, catalog, "_opener", real_opener)
        self.addCleanup(setattr, catalog, "RETRY_DELAY", real_delay)

    def serve(self, *plan, data=DATA):
        catalog._opener = Server(data, plan)
        return catalog._opener

    def entry(self, data=DATA):
        return {"package": {"url": URL, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}}

    def part(self):
        return os.path.join(self.cache, "pkg-1.0.zip.part")

    def test_cut_connection_resumes(self):
        """http.client пры абрыве моўчкі вяртае менш байтаў — дакачваем з Range."""
        server = self.serve(4000, 3000)
        seen = []
        path = catalog.download(self.entry(), self.cache, progress=seen.append)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), DATA)
        self.assertEqual(server.ranges, [None, "bytes=4000-", "bytes=7000-"])
        self.assertEqual(seen[-1], len(DATA))
        self.assertFalse(os.path.exists(self.part()))

    def test_range_ignored_restarts(self):
        server = self.serve(4000, "norange")
        path = catalog.download(self.entry(), self.cache)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), DATA)
        self.assertEqual(server.ranges, [None, "bytes=4000-"])

    def test_errors_without_progress_give_up_and_keep_part(self):
        server = self.serve(4000, *[ConnectionResetError("reset")] * 10)
        with self.assertRaises(SystemExit) as cm:
            catalog.download(self.entry(), self.cache)
        self.assertIn("Праверце сувязь", str(cm.exception))
        self.assertIn("спампавана 0,0 з 0,0 МБ", str(cm.exception))     # 4000 з 10240 байтаў
        self.assertEqual(len(server.ranges), 1 + catalog.RETRIES)
        self.assertEqual(os.path.getsize(self.part()), 4000)      # наступны раз — адсюль
        server = self.serve()
        catalog.download(self.entry(), self.cache)
        self.assertEqual(server.ranges, ["bytes=4000-"])

    def test_stale_part_is_redone_from_scratch(self):
        with open(self.part(), "wb") as f:
            f.write(b"x" * 5000)                    # ад іншага zip з тым жа імем
        server = self.serve()
        path = catalog.download(self.entry(), self.cache)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), DATA)
        self.assertEqual(server.ranges, ["bytes=5000-", None])

    def test_oversized_part_restarts(self):
        with open(self.part(), "wb") as f:
            f.write(b"x" * (len(DATA) + 10))        # сервер адкажа 416
        server = self.serve()
        catalog.download(self.entry(), self.cache)
        self.assertEqual(server.ranges, [f"bytes={len(DATA) + 10}-", None])

    def test_range_ignored_and_cut_every_time_gives_up(self):
        """Сервер без Range абрывае кожны адказ на адным месцы: гэта не праграс — не бясконца."""
        server = self.serve(4000, *["norange_cut"] * 20)
        with self.assertRaises(SystemExit) as cm:
            catalog.download(self.entry(), self.cache)
        self.assertIn("Праверце сувязь", str(cm.exception))
        self.assertEqual(len(server.ranges), 1 + catalog.RETRIES)

    def test_certificate_failure_stops_and_keeps_part(self):
        """Сертыфікат адхілены пасля абрыву. Не паўтараць запыт і не губляць .part."""
        cert = ssl.SSLCertVerificationError("certificate has expired")
        server = self.serve(4000, urllib.error.URLError(cert))
        with self.assertRaises(SystemExit) as cm:
            catalog.download(self.entry(), self.cache)
        self.assertIn("сертыфікат", str(cm.exception).lower())
        self.assertIn("certificate has expired", str(cm.exception))
        self.assertNotIn("VPN", str(cm.exception))
        self.assertEqual(server.ranges, [None, "bytes=4000-"])
        with open(self.part(), "rb") as f:
            self.assertEqual(f.read(), DATA[:4000])
        self.assertFalse(os.path.exists(os.path.join(self.cache, "pkg-1.0.zip")))

    def test_direct_certificate_failure_is_not_a_disk_error(self):
        server = self.serve(ssl.SSLCertVerificationError("hostname mismatch"))
        with self.assertRaisesRegex(SystemExit, "TLS.*hostname mismatch"):
            catalog.download(self.entry(), self.cache)
        self.assertEqual(server.ranges, [None])

    def test_network_error_in_urlerror_still_retries(self):
        server = self.serve(urllib.error.URLError(TimeoutError()))
        catalog.download(self.entry(), self.cache)
        self.assertEqual(server.ranges, [None, None])

    def test_https_context(self):
        """Праверка імя і сертыфіката патрэбная ўсім тром кліентам, у тым ліку на Windows."""
        for opener in (catalog._opener, catalog._cover_opener, catalog._external_opener):
            handler, = [h for h in opener.handlers if isinstance(h, urllib.request.HTTPSHandler)]
            with patch.object(handler, "do_open") as send:
                handler.https_open(urllib.request.Request(URL))
            context = send.call_args.kwargs["context"]
            if sys.platform == "win32":
                import truststore
                self.assertIsInstance(context, truststore.SSLContext)
            else:
                self.assertIsInstance(context, ssl.SSLContext)
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            self.assertTrue(context.check_hostname)

    def test_disk_error_is_not_retried(self):
        server = self.serve()
        real_open = open

        class Full:
            def __init__(self, f):
                self.f = f

            def __getattr__(self, name):
                return getattr(self.f, name)

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                self.f.close()

            def write(self, data):
                raise OSError(28, "No space left on device")

        def fake_open(path, mode="r", *args, **kw):
            f = real_open(path, mode, *args, **kw)
            return Full(f) if str(path).endswith(".part") else f
        with patch.object(catalog, "open", fake_open, create=True), self.assertRaises(SystemExit) as cm:
            catalog.download(self.entry(), self.cache)
        self.assertIn("месца на дыску", str(cm.exception))
        self.assertEqual(len(server.ranges), 1)

    def test_not_found_is_not_retried(self):
        server = self.serve(urllib.error.HTTPError(URL, 404, "Not Found", {}, None))
        with self.assertRaises(SystemExit):
            catalog.download(self.entry(), self.cache)
        self.assertEqual(len(server.ranges), 1)

    def test_wrong_file_reported(self):
        self.serve()
        e = self.entry()
        e["package"]["sha256"] = "0" * 64
        with self.assertRaises(SystemExit) as cm:
            catalog.download(e, self.cache)
        self.assertIn("sha256", str(cm.exception))
        self.assertFalse(os.path.exists(self.part()))
        self.assertFalse(os.path.exists(os.path.join(self.cache, "pkg-1.0.zip")))

    def test_short_file_without_length_reported_as_incomplete(self):
        """Сервер без Content-Length: абрыў не відаць, але памер з каталога выдае яго."""
        catalog._opener = type("S", (), {"open": lambda self, req, timeout=None: Response(DATA, cut=3000)})()
        with self.assertRaises(SystemExit) as cm:
            catalog.download(self.entry(), self.cache)
        self.assertIn("не цалкам", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
