"""Cancelar/desconectar nunca pode travar a tela (bug da 0.3.0).

Usa um terminal (pty) real e um cliente VPN falso rodando sob o mesmo
supervisor do verkomvpn-helper. O cliente falso imita o OpenConnect:
pede senha, pede token e, no caso ruim, ignora SIGINT/SIGTERM.
"""
import importlib.machinery
import importlib.util
import os
import queue
import sys
import time
import types
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import test_app_flow  # noqa: E402,F401  (instala o gi falso se preciso)
from verkomvpn.linux import app, backend  # noqa: E402

HELPER = os.path.join(os.path.dirname(__file__), "..", "packaging", "linux", "verkomvpn-helper")

RUNNER = f"""
import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("helper", {os.path.abspath(HELPER)!r})
spec = importlib.util.spec_from_loader("helper", loader)
h = importlib.util.module_from_spec(spec); loader.exec_module(h)
h.KILL_AFTER = 1.0
sys.exit(h.run_supervised(sys.executable, [sys.executable, "-c", sys.argv[1]],
                          dict(PATH="/usr/bin:/bin")))
"""

CLIENT_STUCK_ON_TOKEN = r"""
import signal, sys, time
signal.signal(signal.SIGINT, signal.SIG_IGN); signal.signal(signal.SIGTERM, signal.SIG_IGN)
sys.stdout.write("Password: "); sys.stdout.flush(); sys.stdin.readline()
while True:
    sys.stdout.write("\nCode: "); sys.stdout.flush()
    sys.stdin.readline()      # EOF/linha vazia: pede de novo, como o OpenConnect
    time.sleep(0.2)
"""

CLIENT_CONNECTED_CLEAN = r"""
import signal, sys, time
signal.signal(signal.SIGINT, lambda *a: (print("Logout successful."), sys.exit(0)))
sys.stdout.write("Password: "); sys.stdout.flush(); sys.stdin.readline()
print("Configured as 10.0.0.9, with SSL disconnected and DTLS established", flush=True)
while True: time.sleep(1)
"""

CLIENT_CONNECTED_DEAF = r"""
import signal, sys, time
signal.signal(signal.SIGINT, signal.SIG_IGN); signal.signal(signal.SIGTERM, signal.SIG_IGN)
sys.stdout.write("Password: "); sys.stdout.flush(); sys.stdin.readline()
print("Configured as 10.0.0.9, with SSL disconnected and DTLS established", flush=True)
while True: time.sleep(1)
"""


CLIENT_REJECTS_PASSWORD = r"""
import sys
while True:
    sys.stdout.write("Password: "); sys.stdout.flush()
    if not sys.stdin.readline():
        break
    print("POST https://x/remote/logincheck", flush=True)
"""


class FakeLoop:
    """Substitui o GLib: idle_add/timeout_add_seconds processados por pump()."""

    def __init__(self):
        self.q = queue.Queue()
        self.timers = {}
        self.next_id = 1

    def idle_add(self, f, *a, **k):
        self.q.put((f, a))
        return 0

    def timeout_add_seconds(self, sec, f, *a):
        tid = self.next_id
        self.next_id += 1
        self.timers[tid] = (time.monotonic() + sec, f, a)
        return tid

    def source_remove(self, tid):
        self.timers.pop(tid, None)

    def pump(self, until, timeout):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if until():
                return True
            try:
                f, a = self.q.get(timeout=0.05)
                f(*a)
            except queue.Empty:
                pass
            now = time.monotonic()
            for tid, (at, f, a) in list(self.timers.items()):
                if at <= now:
                    self.timers.pop(tid, None)
                    f(*a)
        return until()


@unittest.skipUnless(hasattr(os, "fork"), "precisa de pty/fork")
class StopFlowTests(unittest.TestCase):
    def setUp(self):
        self.loop = FakeLoop()
        self.saved = [(app, "GLib", app.GLib), (backend, "engine_installed", backend.engine_installed),
                      (backend, "build_command", backend.build_command),
                      (app, "LOGOUT_TIMEOUT", app.LOGOUT_TIMEOUT)]
        app.GLib = self.loop
        backend.engine_installed = lambda e: True
        app.LOGOUT_TIMEOUT = 1

    def tearDown(self):
        w = getattr(self, "w", None)
        if w is not None and w.proc is not None and w.proc.poll() is None:
            w.proc.kill()
        for obj, name, value in self.saved:
            setattr(obj, name, value)

    def start(self, client, on_token=None):
        backend.build_command = lambda *a: [sys.executable, "-c", RUNNER, client]
        w = app.VpnWindow.__new__(app.VpnWindow)
        self.w = w
        w.proc = w.master = w.otp_win = None
        w.timer = 0
        w.quit_after = False
        w.finished = []
        w.statuses = []
        w.btn = types.SimpleNamespace(set_sensitive=lambda v: None)
        w._log = lambda t: None
        w._notify = lambda *a: None
        w._set_busy = lambda b: None
        w._set_status = w.statuses.append
        w._ask_otp = on_token or (lambda s: None)
        real_finish = app.VpnWindow._finish_session
        w._finish_session = lambda msg: (w.finished.append(msg), real_finish(w, msg))
        w.sess = {"name": "X", "gws": ["vpn.exemplo.com:4443"], "user": "u", "pw": "senha",
                  "persistent": False, "idx": -1, "connected": False, "ever_connected": False,
                  "otp_prompted": False, "auth_failed": False, "stopping": False,
                  "engine": "openconnect"}
        w._start_vpn(w.sess, 0, "vpn.exemplo.com", 4443, "a" * 64, "pin-sha256:" + "A" * 43 + "=")
        return w

    def test_cancel_on_token_is_fast(self):
        w = self.start(CLIENT_STUCK_ON_TOKEN,
                       on_token=lambda s: self.w._stop_session("Cancelado."))
        t = time.monotonic()
        self.assertTrue(self.loop.pump(lambda: w.finished, timeout=8), "tela ficou travada")
        took = time.monotonic() - t
        self.assertEqual(w.finished, ["Cancelado."])
        self.assertIsNone(w.sess)
        self.assertIsNone(w.proc)
        self.assertLess(took, 4, f"cancelar levou {took:.1f}s")

    def test_disconnect_clean_logout(self):
        w = self.start(CLIENT_CONNECTED_CLEAN)
        self.assertTrue(self.loop.pump(lambda: w.sess["connected"], timeout=5))
        t = time.monotonic()
        w._stop_session("Desconectado")
        self.assertTrue(self.loop.pump(lambda: w.finished, timeout=8))
        self.assertEqual(w.finished, ["Desconectado"])
        self.assertLess(time.monotonic() - t, 2)

    def test_disconnect_when_client_ignores_everything(self):
        w = self.start(CLIENT_CONNECTED_DEAF)
        self.assertTrue(self.loop.pump(lambda: w.sess["connected"], timeout=5))
        t = time.monotonic()
        w._stop_session("Desconectado")
        self.assertTrue(self.loop.pump(lambda: w.finished, timeout=10), "tela ficou travada")
        self.assertEqual(w.finished, ["Desconectado"])
        # logout (1s no teste) + SIGTERM ignorado + SIGKILL apos 1s
        self.assertLess(time.monotonic() - t, 5)


    def test_rejected_password_is_not_resent(self):
        w = self.start(CLIENT_REJECTS_PASSWORD)
        self.assertTrue(self.loop.pump(lambda: w.finished, timeout=8), "tela ficou travada")
        self.assertEqual(w.finished, [app.PASSWORD_REJECTED])


if __name__ == "__main__":
    unittest.main()
