"""O helper root deve recusar qualquer argumento fora do formato esperado."""
import os
import subprocess
import sys
import unittest

HELPER = os.path.join(os.path.dirname(__file__), "..", "packaging", "linux", "verkomvpn-helper")
CERT = "a" * 64


def run(*args):
    return subprocess.run([sys.executable, "-I", HELPER, *args],
                          capture_output=True, text=True)


class HelperValidationTests(unittest.TestCase):
    def assertRejected(self, *args):
        r = run(*args)
        self.assertEqual(r.returncode, 2, (args, r.stderr))

    def test_wrong_arg_count(self):
        self.assertRejected("vpn.x.com", "443", "joao")
        self.assertRejected("vpn.x.com", "443", "joao", CERT, "--extra")

    def test_option_injection(self):
        self.assertRejected("-c", "443", "joao", CERT)
        self.assertRejected("vpn.x.com", "443", "--pppd-plugin=/tmp/x.so", CERT)
        self.assertRejected("vpn.x.com", "-1", "joao", CERT)
        self.assertRejected("vpn.x.com", "443", "joao", "--trusted-cert")

    def test_bad_values(self):
        self.assertRejected("a;b", "443", "joao", CERT)
        self.assertRejected("vpn.x.com", "70000", "joao", CERT)
        self.assertRejected("vpn.x.com", "443", "jo ao", CERT)
        self.assertRejected("vpn.x.com", "443", "joao", "ABC")

    @unittest.skipIf(os.geteuid() == 0, "como root o helper tentaria executar o openfortivpn")
    def test_requires_root(self):
        r = run("vpn.x.com", "443", "joao", CERT)
        self.assertEqual(r.returncode, 2)
        self.assertIn("root", r.stderr)


if __name__ == "__main__":
    unittest.main()
