"""Fluxo do app: teste do link -> certificado -> comando passado ao pkexec.

Roda sem GTK: o modulo gi e substituido por um stub. Cobre o bug da 0.2.0,
em que o resultado da checagem do certificado ("ok"/"new") sobrescrevia o
pin-sha256 e o helper recebia "ok" no lugar do certificado.
"""
import os
import sys
import tempfile
import types
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))


def _install_fake_gi():
    if "gi" in sys.modules and not getattr(sys.modules["gi"], "_verkom_fake", False):
        return  # gi real disponivel: tambem serve

    class _Any:
        def __init__(self, *a, **k):
            pass

        def __call__(self, *a, **k):
            return _Any()

        def __getattr__(self, name):
            return _Any()

        def __mro_entries__(self, bases):
            return (object,)

    gi = types.ModuleType("gi")
    gi._verkom_fake = True
    gi.require_version = lambda *a: None
    repo = types.ModuleType("gi.repository")
    for name in ("Gtk", "Gdk", "Gio", "GLib", "Secret", "GdkPixbuf", "Pango", "Graphene"):
        mod = types.ModuleType(name)
        mod.__getattr__ = lambda n: _Any()
        setattr(repo, name, mod)
        sys.modules["gi.repository." + name] = mod
    gi.repository = repo
    sys.modules["gi"] = gi
    sys.modules["gi.repository"] = repo


try:
    import gi  # noqa: F401
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk  # noqa: F401
except (ImportError, ValueError):
    for m in [m for m in sys.modules if m == "gi" or m.startswith("gi.")]:
        del sys.modules[m]
    _install_fake_gi()

from verkomvpn import core  # noqa: E402
from verkomvpn.linux import app, backend  # noqa: E402

DATA = os.path.join(os.path.dirname(__file__), "data")
with open(os.path.join(DATA, "cert-rsa.der"), "rb") as f:
    DER = f.read()
SHA = core.cert_sha256(DER)
PIN = core.cert_spki_pin(DER)


class AppFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.captured = {}
        captured = self.captured

        class FakePopen:
            def __init__(self, cmd, **kw):
                captured["cmd"] = cmd
                self.pid = 1

            def poll(self):
                return 0

        self.patches = [
            (backend, "using_helper", lambda: True),
            (backend, "engine_installed", lambda e: True),
            (app, "get_server_cert", lambda host, port: DER),
            (app, "GLib", types.SimpleNamespace(
                idle_add=lambda f, *a, **k: f(*a),
                timeout_add_seconds=lambda *a: 0, source_remove=lambda *a: None)),
            (app.subprocess, "Popen", FakePopen),
            (app.threading, "Thread", lambda target, args, daemon: types.SimpleNamespace(
                start=(lambda: target(*args)) if target.__name__ == "_probe_thread"
                else (lambda: None))),
        ]
        self.saved = [(obj, name, getattr(obj, name)) for obj, name, _ in self.patches]
        for obj, name, value in self.patches:
            setattr(obj, name, value)

    def tearDown(self):
        for obj, name, value in self.saved:
            setattr(obj, name, value)
        self.tmp.cleanup()

    def run_flow(self, engine, pinned):
        w = app.VpnWindow.__new__(app.VpnWindow)
        w.config = core.Config(os.path.join(self.tmp.name, "c.json")).load()
        w.cfg = w.config.data
        if pinned:
            w.config.certs["vpn.exemplo.com:4443"] = SHA
        w.proc = w.master = w.otp_win = None
        w.timer = 0
        w.log_lines = []
        w.statuses = []
        w._log = w.log_lines.append
        w._set_status = w.statuses.append
        w._notify = lambda *a: None
        w.sess = {"name": "X", "gws": ["vpn.exemplo.com:4443"], "user": "joao.silva",
                  "pw": "x", "persistent": False, "idx": -1, "connected": False,
                  "ever_connected": False, "otp_prompted": False, "auth_failed": False,
                  "stopping": False, "engine": engine}
        w._probe(0)
        self.window = w
        return self.captured.get("cmd")

    def test_command_for_each_engine_and_pin_state(self):
        expected_cert = {"openconnect": PIN, "openfortivpn": SHA}
        for engine in ("openconnect", "openfortivpn"):
            for pinned in (False, True):
                with self.subTest(engine=engine, pinned=pinned):
                    self.captured.clear()
                    cmd = self.run_flow(engine, pinned)
                    self.assertEqual(cmd, ["pkexec", backend.HELPER, engine, "vpn.exemplo.com",
                                           "4443", "joao.silva", expected_cert[engine]])


    def test_status_never_shows_gateway_address(self):
        self.run_flow("openconnect", pinned=True)
        w = self.window
        w._on_line(w.sess, "Configured as 10.212.134.14, with SSL disconnected and DTLS established")
        self.assertTrue(w.sess["connected"])
        self.assertTrue(w.statuses, "nenhum status emitido")
        for st in w.statuses:
            self.assertNotIn("vpn.exemplo.com", st)
            self.assertNotIn("4443", st)
            self.assertNotIn("10.212.134.14", st)
        self.assertIn("✅ Conectado — X (link 1)", w.statuses[-1])


class TrayMenuTests(unittest.TestCase):
    def make_window(self, sess=None):
        w = app.VpnWindow.__new__(app.VpnWindow)
        w.cfg = {"profiles": {"Beta": {"gateways": ["b"]}, "alfa": {"gateways": ["a"]}},
                 "last": "Beta"}
        w.sess = sess
        w.status = types.SimpleNamespace(get_text=lambda: "Desconectado")
        w.got = {}
        w.tray = types.SimpleNamespace(update=lambda icon, title, text, items:
                                       w.got.update(icon=icon, items=items))
        return w

    def test_menu_offers_last_and_all_connections(self):
        w = self.make_window()
        w._update_tray()
        items = w.got["items"]
        labels = [i.get("label") for i in items]
        self.assertIn("Conectar: Beta", labels)
        sub = next(i for i in items if i.get("id") == app.MENU_CONNECT_SUB)
        self.assertEqual([c["label"] for c in sub["children"]], ["alfa", "Beta"])
        self.assertEqual(w.tray_profiles[sub["children"][1]["id"]], "Beta")
        self.assertEqual(w.got["icon"], "verkomvpn-off")
        self.assertNotIn("Desconectar", labels)

    def test_menu_while_connected_only_disconnects(self):
        w = self.make_window(sess={"connected": True})
        w._update_tray()
        labels = [i.get("label") for i in w.got["items"]]
        self.assertIn("Desconectar", labels)
        self.assertFalse(any(str(l).startswith("Conectar") for l in labels if l))
        self.assertEqual(w.got["icon"], "verkomvpn-on")

    def test_tree_helpers(self):
        from verkomvpn.linux.tray import find_item, flatten_items
        items = [{"id": 1, "label": "a"},
                 {"id": 8, "label": "sub", "children": [{"id": 1000, "label": "x"}]}]
        root = {"id": 0, "children": items}
        self.assertEqual([i["id"] for i in flatten_items(items)], [1, 8, 1000])
        self.assertEqual(find_item(root, 1000)["label"], "x")
        self.assertIs(find_item(root, 0), root)
        self.assertIsNone(find_item(root, 42))


if __name__ == "__main__":
    unittest.main()
