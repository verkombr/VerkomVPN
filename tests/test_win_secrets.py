"""Logica de onde a senha e guardada no Windows (com armazenamentos falsos)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from verkomvpn.windows import secrets  # noqa: E402


class Fake:
    def __init__(self, name, fail=False, corrupt=False):
        self.name, self.fail, self.corrupt, self.data = name, fail, corrupt, {}

    def get(self, k):
        if self.fail:
            raise secrets.PasswordError("recusado")
        return self.data.get(k)

    def set(self, k, v):
        if self.fail:
            raise secrets.PasswordError("erro 1312 (sessão de logon não existe)")
        self.data[k] = v + ("x" if self.corrupt else "")

    def clear(self, k):
        if self.fail:
            raise secrets.PasswordError("recusado")
        self.data.pop(k, None)


class PasswordsTests(unittest.TestCase):
    def test_uses_credential_manager_and_removes_fallback_copy(self):
        cm, dp = Fake("cm"), Fake("dp")
        dp.data["Cliente"] = "antiga"
        logs = []
        pw = secrets.Passwords([cm, dp], log=logs.append)
        self.assertEqual(pw.set("Cliente", "nova"), "cm")
        self.assertEqual(pw.get("Cliente"), "nova")
        self.assertNotIn("Cliente", dp.data)
        self.assertEqual(logs, [])

    def test_falls_back_when_credential_manager_refuses(self):
        cm, dp = Fake("cm", fail=True), Fake("dp")
        logs = []
        pw = secrets.Passwords([cm, dp], log=logs.append)
        self.assertEqual(pw.set("Cliente", "Sénha!"), "dp")
        self.assertEqual(pw.get("Cliente"), "Sénha!")
        self.assertTrue(any("1312" in m for m in logs))
        self.assertFalse(any("Sénha" in m for m in logs))      # senha nunca no log

    def test_readback_mismatch_counts_as_failure(self):
        cm, dp = Fake("cm", corrupt=True), Fake("dp")
        pw = secrets.Passwords([cm, dp])
        self.assertEqual(pw.set("C", "abc"), "dp")

    def test_all_fail_raises_without_password(self):
        pw = secrets.Passwords([Fake("cm", fail=True), Fake("dp", fail=True)])
        with self.assertRaises(secrets.PasswordError) as ctx:
            pw.set("C", "segredo-xyz")
        self.assertNotIn("segredo-xyz", str(ctx.exception))

    def test_empty_password_clears_everywhere(self):
        cm, dp = Fake("cm"), Fake("dp")
        cm.data["C"] = dp.data["C"] = "x"
        secrets.Passwords([cm, dp]).set("C", "")
        self.assertEqual((cm.data, dp.data), ({}, {}))

    def test_decode_blob_legacy_formats(self):
        self.assertEqual(secrets.decode_blob("Sénha".encode("utf-16-le")), "Sénha")
        self.assertEqual(secrets.decode_blob(b"abc"), "abc")     # tamanho impar: utf-8
        self.assertEqual(secrets.decode_blob(b""), "")

    def test_no_stores_on_linux_does_not_crash(self):
        pw = secrets.Passwords()
        self.assertIsNone(pw.get("C"))


if __name__ == "__main__":
    unittest.main()
