"""Testes da logica independente de plataforma: python3 -m unittest -v"""
import json
import os
import sys
import tempfile
import textwrap
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from verkomvpn import core  # noqa: E402


class GatewayTests(unittest.TestCase):
    def test_split_default_port(self):
        self.assertEqual(core.split_gw("vpn.exemplo.com"), ("vpn.exemplo.com", 443))
        self.assertEqual(core.split_gw("200.1.2.3:10443"), ("200.1.2.3", 10443))

    def test_valid(self):
        for ok in ("vpn.exemplo.com", "vpn.exemplo.com:10443", "10.0.0.1:443"):
            self.assertTrue(core.valid_gw(ok), ok)
        for bad in ("", "-c", "host com espaco", "x:0", "x:65536", "x:abc", "a;b:443"):
            self.assertFalse(core.valid_gw(bad), bad)

    def test_parse_list(self):
        self.assertEqual(core.parse_gateway_list("a:1\n b:2 ;c,\n\n"), ["a:1", "b:2", "c"])


class PromptTests(unittest.TestCase):
    def test_classify(self):
        self.assertEqual(core.classify_prompt("VPN account password: "), "password")
        self.assertEqual(core.classify_prompt("Two-factor authentication token: "), "otp")
        self.assertIsNone(core.classify_prompt("INFO:   Connected to gateway."))

    def test_auth_failure(self):
        self.assertTrue(core.is_auth_failure("ERROR:  Could not authenticate to gateway."))
        self.assertTrue(core.is_auth_failure("Error executing command as another user: "
                                             "Not authorized"))
        self.assertFalse(core.is_auth_failure("INFO:   Tunnel is up and running."))


class UserTests(unittest.TestCase):
    def test_user_regex(self):
        for ok in ("joao", "joao.silva", "joao@empresa.com", "DOMINIO\\joao"):
            self.assertTrue(core.USER_RE.match(ok), ok)
        for bad in ("", "-u", "--pppd-plugin=/x.so", "a b", "a;b"):
            self.assertFalse(core.USER_RE.match(bad), bad)


class FailoverDecisionTests(unittest.TestCase):
    base = dict(was_up=False, persistent=False, ever_connected=False,
                auth_failed=False, otp_prompted=False, more_links=False)

    def d(self, **kw):
        return core.decide_after_exit(**{**self.base, **kw})

    def test_next_link_before_auth(self):
        self.assertEqual(self.d(more_links=True), ("next_link",))

    def test_never_skip_link_after_token(self):
        self.assertEqual(self.d(more_links=True, otp_prompted=True), ("stop", "after_otp"))

    def test_wrong_password_stops(self):
        self.assertEqual(self.d(more_links=True, auth_failed=True), ("stop", "auth"))

    def test_persistent_reconnect(self):
        self.assertEqual(self.d(was_up=True, persistent=True),
                         ("reconnect", core.RECONNECT_DELAY))
        self.assertEqual(self.d(was_up=True), ("stop", "dropped"))

    def test_persistent_retry_when_all_links_fail(self):
        self.assertEqual(self.d(persistent=True, ever_connected=True),
                         ("retry", core.OFFLINE_RETRY))
        self.assertEqual(self.d(persistent=True), ("stop", "failed"))


class CertPinTests(unittest.TestCase):
    def test_pin(self):
        certs = {"a:443": "x" * 64}
        self.assertEqual(core.check_pin(certs, "b:443", "y" * 64), "new")
        self.assertEqual(core.check_pin(certs, "a:443", "x" * 64), "ok")
        self.assertEqual(core.check_pin(certs, "a:443", "y" * 64), "changed")


class ConfigTests(unittest.TestCase):
    def test_roundtrip_and_permissions(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "sub", "config.json")
            cfg = core.Config(path).load()
            cfg.profiles["Cliente"] = {"gateways": ["a:443"], "user": "u"}
            cfg.save()
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            again = core.Config(path).load()
            self.assertEqual(again.profiles["Cliente"]["gateways"], ["a:443"])
            self.assertEqual(again.certs, {})

    def test_legacy_migration(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.path.join(d, "old")
            os.makedirs(old)
            with open(os.path.join(old, "config.json"), "w") as f:
                json.dump({"profiles": {"X": {"gateways": ["h"], "user": "u"}}}, f)
            saved = core.LEGACY_CONFIG_DIRS
            core.LEGACY_CONFIG_DIRS = [old]
            try:
                cfg = core.Config(os.path.join(d, "new", "config.json")).load()
            finally:
                core.LEGACY_CONFIG_DIRS = saved
            self.assertIn("X", cfg.profiles)


class ForticlientImportTests(unittest.TestCase):
    XML = textwrap.dedent("""\
        <?xml version="1.0" encoding="UTF-8"?>
        <forticlient_configuration>
          <vpn><sslvpn><connections>
            <connection>
              <name>Cliente A</name>
              <server>vpn1.a.com:10443;vpn2.a.com:10443</server>
              <username>joao</username>
            </connection>
            <connection>
              <name>Cliente B</name>
              <server>200.1.2.3</server>
            </connection>
            <connection><name>Sem servidor</name></connection>
          </connections></sslvpn></vpn>
        </forticlient_configuration>
        """)

    def test_parse_and_merge(self):
        with tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False) as f:
            f.write(self.XML)
        try:
            imported = core.parse_forticlient_backup(f.name)
        finally:
            os.unlink(f.name)
        self.assertEqual(imported["Cliente A"],
                         {"gateways": ["vpn1.a.com:10443", "vpn2.a.com:10443"], "user": "joao"})
        self.assertEqual(imported["Cliente B"]["user"], "")
        self.assertNotIn("Sem servidor", imported)

        existing = {"Cliente A": {"gateways": ["editado:443"], "user": "maria"}}
        new = core.merge_profiles(existing, imported)
        self.assertEqual(new, ["Cliente B"])
        self.assertEqual(existing["Cliente A"]["user"], "maria")  # nao sobrescreve


if __name__ == "__main__":
    unittest.main()
