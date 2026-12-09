"""Verificacao de atualizacoes (sem rede: respostas simuladas)."""
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from verkomvpn import updates  # noqa: E402

BASE = updates.DOWNLOAD_PREFIX + "v9.9.9/"
PAYLOAD = b"instalador de mentira" * 1000
SHA = hashlib.sha256(PAYLOAD).hexdigest()


class Resp(io.BytesIO):
    def __init__(self, data):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def opener_for(release, files):
    def opener(req, timeout=None):
        url = req.full_url
        if url == updates.API_LATEST:
            return Resp(json.dumps(release).encode())
        if url in files:
            return Resp(files[url])
        raise OSError(f"404 {url}")
    return opener


def release(tag="v9.9.9", assets=("verkomvpn_latest_all.deb", "SHA256SUMS"), **extra):
    data = {"tag_name": tag, "html_url": "https://github.com/x", "body": "notas",
            "assets": [{"name": n, "browser_download_url": BASE + n} for n in assets]}
    data.update(extra)
    return data


class VersionTests(unittest.TestCase):
    def test_compare(self):
        self.assertTrue(updates.is_newer("v0.10.0", "0.9.9"))
        self.assertTrue(updates.is_newer("1.0.0", "0.99.99"))
        self.assertFalse(updates.is_newer("v0.4.1", "0.4.1"))
        self.assertFalse(updates.is_newer("v0.4.0", "0.4.1"))
        self.assertFalse(updates.is_newer("lixo", "0.4.1"))


class CheckTests(unittest.TestCase):
    def test_newer_release_found(self):
        info = updates.check(opener=opener_for(release(), {}))
        self.assertEqual(info.version, "9.9.9")
        self.assertIn("verkomvpn_latest_all.deb", info.assets)

    def test_up_to_date(self):
        self.assertIsNone(updates.check(opener=opener_for(release(tag="v0.0.1"), {})))

    def test_ignores_prerelease_and_foreign_urls(self):
        self.assertIsNone(updates.check(opener=opener_for(release(prerelease=True), {})))
        r = release()
        r["assets"].append({"name": "evil.exe", "browser_download_url": "https://evil.example/x"})
        self.assertNotIn("evil.exe", updates.check(opener=opener_for(r, {})).assets)

    def test_network_error(self):
        def broken(req, timeout=None):
            raise OSError("sem internet")
        with self.assertRaises(updates.UpdateError):
            updates.check(opener=broken)


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def run_download(self, sums_text, payload=PAYLOAD):
        files = {BASE + "SHA256SUMS": sums_text.encode(), BASE + "verkomvpn_latest_all.deb": payload}
        op = opener_for(release(), files)
        info = updates.check(opener=op)
        return updates.download_verified(info, "verkomvpn_latest_all.deb", self.tmp.name, opener=op)

    def test_ok(self):
        path = self.run_download(f"{SHA}  verkomvpn_latest_all.deb\n{'0' * 64}  outro.exe\n")
        with open(path, "rb") as f:
            self.assertEqual(f.read(), PAYLOAD)

    def test_corrupted_download_rejected(self):
        with self.assertRaises(updates.UpdateError):
            self.run_download(f"{SHA}  verkomvpn_latest_all.deb\n", payload=PAYLOAD + b"x")
        self.assertEqual(os.listdir(self.tmp.name), [])

    def test_missing_from_sums(self):
        with self.assertRaises(updates.UpdateError):
            self.run_download(f"{SHA}  outro.deb\n")


if __name__ == "__main__":
    unittest.main()
