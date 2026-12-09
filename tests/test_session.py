"""Sessao independente de plataforma (usada pelo app do Windows)."""
import os
import queue
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from verkomvpn import core, session  # noqa: E402

DATA = os.path.join(os.path.dirname(__file__), "data")
with open(os.path.join(DATA, "cert-rsa.der"), "rb") as f:
    DER = f.read()
with open(os.path.join(DATA, "cert-ec.der"), "rb") as f:
    DER_OTHER = f.read()
PIN = core.cert_spki_pin(DER)


class Loop:
    """post/call_later com relogio virtual; threads de probe postam na fila."""

    def __init__(self):
        self.q = queue.Queue()
        self.now = 0.0
        self.timers = {}
        self.next_id = 1

    def post(self, fn, *a):
        self.q.put((fn, a))

    def call_later(self, sec, fn, *a):
        tid = self.next_id
        self.next_id += 1
        self.timers[tid] = (self.now + sec, fn, a)
        return tid

    def cancel(self, tid):
        self.timers.pop(tid, None)

    def pump(self, until=lambda: False, timeout=3.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                fn, a = self.q.get(timeout=0.02)
                fn(*a)
                continue
            except queue.Empty:
                pass
            if until():
                return True
        return until()

    def advance(self, sec):
        self.now += sec
        for tid, (at, fn, a) in sorted(self.timers.items(), key=lambda kv: kv[1][0]):
            if at <= self.now and tid in self.timers:
                self.timers.pop(tid)
                fn(*a)
        self.pump(timeout=0.2)


class UI:
    def __init__(self):
        self.logs, self.statuses, self.notes = [], [], []
        self.token_asks = 0
        self.token_open = False
        self.finished_msg = None
        self.cert_answer = True
        self.cert_asked = None

    def log(self, t): self.logs.append(t)
    def status(self, t): self.statuses.append(t)
    def ask_token(self, s): self.token_asks += 1; self.token_open = True
    def close_token(self): self.token_open = False
    def notify(self, title, body): self.notes.append(title)
    def changed(self, s): pass
    def finished(self, s, msg): self.finished_msg = msg

    def confirm_cert(self, key, old, new, on_answer):
        self.cert_asked = key
        on_answer(self.cert_answer)


class Handle:
    def __init__(self, events, args):
        self.events, self.args = events, args
        self.written, self.stops = [], []

    def write(self, text): self.written.append(text)
    def stop(self, force): self.stops.append(force)
    def out(self, text): self.events.on_output(text)
    def exit(self, code=0): self.events.on_exit(code)


class Backend:
    def __init__(self):
        self.handles = []

    def start(self, events, *args):
        h = Handle(events, args)
        self.handles.append(h)
        return h


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = core.Config(os.path.join(self.tmp.name, "c.json")).load()
        self.loop, self.ui, self.backend = Loop(), UI(), Backend()

    def tearDown(self):
        self.tmp.cleanup()

    def make(self, gws=("a.com:4443",), persistent=False, probe=None):
        self.s = session.Session(
            name="Cliente", gateways=gws, user="joao", password="segredo",
            engine="openconnect", persistent=persistent, config=self.config,
            ui=self.ui, backend=self.backend, loop=self.loop,
            probe=probe or (lambda host, port: DER))
        return self.s

    def started(self, n=1):
        self.assertTrue(self.loop.pump(lambda: len(self.backend.handles) >= n),
                        "cliente VPN nao foi iniciado")
        return self.backend.handles[n - 1]

    def connect_with_token(self):
        s = self.make()
        s.start()
        h = self.started()
        h.out("\x1b[?25lPOST https://a.com:4443/remote/login\r\nPassword: ")
        self.loop.pump(lambda: h.written)
        self.assertEqual(h.written, ["segredo\n"])
        h.out("\r\nCode: ")
        self.loop.pump(lambda: self.ui.token_asks)
        self.assertEqual(self.ui.token_asks, 1)
        s.send_token("123456")
        self.assertEqual(h.written[-1], "123456\n")
        h.out("Configured as 10.0.0.9, with SSL disconnected and DTLS established\r\n")
        self.loop.pump(lambda: s.connected)
        return s, h

    def test_backend_args_and_connected(self):
        s, h = self.connect_with_token()
        self.assertEqual(h.args, ("openconnect", "a.com", 4443, "joao", core.cert_sha256(DER), PIN))
        self.assertTrue(s.connected)
        self.assertFalse(self.ui.token_open)
        self.assertIn("✅ Conectado — Cliente (link 1)", self.ui.statuses)
        for st in self.ui.statuses:
            self.assertNotIn("a.com", st)

    def test_disconnect_clean(self):
        s, h = self.connect_with_token()
        s.stop("Desconectado")
        self.assertEqual(h.stops, [False])          # logout limpo primeiro
        h.exit(0)
        self.loop.pump(lambda: self.ui.finished_msg)
        self.assertEqual(self.ui.finished_msg, "Desconectado")

    def test_disconnect_escalates_when_logout_hangs(self):
        s, h = self.connect_with_token()
        s.stop("Desconectado")
        self.loop.advance(session.LOGOUT_TIMEOUT)
        self.assertEqual(h.stops, [False, True])    # depois forca

    def test_cancel_token_is_immediate(self):
        s = self.make()
        s.start()
        h = self.started()
        h.out("Password: ")
        h.out("\nCode: ")
        self.loop.pump(lambda: self.ui.token_asks)
        s.stop("Cancelado.")
        self.assertEqual(h.stops, [True])           # sem esperar logout
        h.exit(1)
        self.loop.pump(lambda: self.ui.finished_msg)
        self.assertEqual(self.ui.finished_msg, "Cancelado.")

    def test_watchdog_frees_ui(self):
        s = self.make()
        s.start()
        self.started()
        s.stop("Cancelado.")
        self.loop.advance(session.STOP_WATCHDOG)
        self.assertIn("Encerramento não confirmado", self.ui.finished_msg)

    def test_failover_skips_offline_link(self):
        def probe(host, port):
            if host == "down.com":
                raise OSError("timeout")
            return DER
        s = self.make(gws=("down.com:443", "up.com:4443"), probe=probe)
        s.start()
        h = self.started()
        self.assertEqual(h.args[1:3], ("up.com", 4443))
        self.assertEqual(s.idx, 1)

    def test_next_link_when_first_fails_before_auth(self):
        s = self.make(gws=("a.com:443", "b.com:443"))
        s.start()
        self.started().exit(1)
        h2 = self.started(2)
        self.assertEqual(h2.args[1], "b.com")

    def test_no_next_link_after_token(self):
        s = self.make(gws=("a.com:443", "b.com:443"))
        s.start()
        h = self.started()
        h.out("Code: ")
        self.loop.pump(lambda: self.ui.token_asks)
        h.exit(1)
        self.loop.pump(lambda: self.ui.finished_msg)
        self.assertEqual(len(self.backend.handles), 1)
        self.assertIn("após o token", self.ui.finished_msg)

    def test_persistent_reconnects_after_drop(self):
        s = self.make(persistent=True)
        s.start()
        h = self.started()
        h.out("Configured as 10.0.0.9\n")
        self.loop.pump(lambda: s.connected)
        h.exit(0)
        self.loop.pump(lambda: s.timer is not None)
        self.loop.advance(core.RECONNECT_DELAY)
        self.started(2)

    def test_changed_cert_asks_and_can_refuse(self):
        self.config.certs["a.com:4443"] = core.cert_sha256(DER_OTHER)
        self.ui.cert_answer = False
        s = self.make()
        s.start()
        self.loop.pump(lambda: self.ui.finished_msg)
        self.assertEqual(self.ui.cert_asked, "a.com:4443")
        self.assertEqual(self.backend.handles, [])
        self.assertIn("certificado alterado", self.ui.finished_msg)

    def test_password_sent_once_never_in_loop(self):
        s = self.make(gws=("a.com:443", "b.com:443"))
        s.start()
        h = self.started()
        h.out("Password: ")
        self.loop.pump(lambda: h.written)
        h.out("POST https://a.com/remote/logincheck\nPassword: ")   # recusada
        self.loop.pump(lambda: h.stops)
        self.assertEqual(h.written, ["segredo\n"])      # uma vez so
        self.assertEqual(h.stops, [True])                # encerra na hora
        h.exit(1)
        self.loop.pump(lambda: self.ui.finished_msg)
        self.assertEqual(self.ui.finished_msg, core.PASSWORD_REJECTED)
        self.assertEqual(len(self.backend.handles), 1)   # nao tenta o link 2

    def test_new_cert_is_pinned(self):
        s = self.make()
        s.start()
        self.started()
        self.assertEqual(self.config.certs["a.com:4443"], core.cert_sha256(DER))


if __name__ == "__main__":
    unittest.main()
