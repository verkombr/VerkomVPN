"""O helper root deve recusar qualquer argumento fora do formato esperado."""
import os
import subprocess
import sys
import unittest

HELPER = os.path.join(os.path.dirname(__file__), "..", "packaging", "linux", "verkomvpn-helper")
SHA = "a" * 64
PIN = "pin-sha256:" + "A" * 43 + "="


def run(*args):
    return subprocess.run([sys.executable, "-I", HELPER, *args],
                          capture_output=True, text=True)


class HelperValidationTests(unittest.TestCase):
    def assertRejected(self, *args):
        r = run(*args)
        self.assertEqual(r.returncode, 2, (args, r.stderr))

    def test_wrong_arg_count(self):
        self.assertRejected("openconnect", "vpn.x.com", "443", "joao")
        self.assertRejected("openconnect", "vpn.x.com", "443", "joao", PIN, "--extra")

    def test_engine(self):
        self.assertRejected("pppd", "vpn.x.com", "443", "joao", SHA)
        self.assertRejected("--script=/tmp/x", "vpn.x.com", "443", "joao", PIN)

    def test_cert_must_be_a_pin(self):
        self.assertRejected("openconnect", "vpn.x.com", "443", "joao", SHA)

    def test_openfortivpn_is_gone(self):
        # 1.0.0: so' o OpenConnect (nem com argumentos validos)
        self.assertRejected("openfortivpn", "vpn.x.com", "443", "joao", SHA)
        self.assertRejected("openfortivpn", "vpn.x.com", "443", "joao", PIN)

    def test_option_injection(self):
        for engine, cert in (("openconnect", PIN),):
            self.assertRejected(engine, "-c", "443", "joao", cert)
            self.assertRejected(engine, "vpn.x.com", "443", "--script=/tmp/x", cert)
            self.assertRejected(engine, "vpn.x.com", "443", "--pppd-plugin=/tmp/x.so", cert)
            self.assertRejected(engine, "vpn.x.com", "-1", "joao", cert)
            self.assertRejected(engine, "vpn.x.com", "443", "joao", "--servercert")

    def test_bad_values(self):
        self.assertRejected("openconnect", "a;b", "443", "joao", PIN)
        self.assertRejected("openconnect", "vpn.x.com", "70000", "joao", PIN)
        self.assertRejected("openconnect", "vpn.x.com", "\u0664\u0664\u0663", "joao", PIN)
        self.assertRejected("openconnect", "vpn.x.com", "443", "jo ao", PIN)
        self.assertRejected("openconnect", "vpn.x.com", "443", "joao", "pin-sha256:abc")

    @unittest.skipIf(os.geteuid() == 0, "como root o helper tentaria executar o cliente VPN")
    def test_requires_root(self):
        r = run("openconnect", "vpn.x.com", "443", "joao", PIN)
        self.assertEqual(r.returncode, 2)
        self.assertIn("root", r.stderr)


if __name__ == "__main__":
    unittest.main()
