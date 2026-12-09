"""Cliente do servico (Windows), testado em qualquer SO com pywin32 simulado."""
import os
import queue
import sys
import threading
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

if sys.platform != "win32":
    # pywin32 simulado: so o necessario para importar pipe.py
    winerror = types.ModuleType("winerror")
    for i, n in enumerate(["ERROR_BROKEN_PIPE", "ERROR_PIPE_NOT_CONNECTED",
                           "ERROR_OPERATION_ABORTED", "ERROR_INVALID_HANDLE", "ERROR_NO_DATA",
                           "ERROR_PIPE_CONNECTED", "ERROR_IO_PENDING", "ERROR_FILE_NOT_FOUND",
                           "ERROR_PIPE_BUSY", "ERROR_SEM_TIMEOUT"]):
        setattr(winerror, n, 1000 + i)
    for name in ("pywintypes", "win32event", "win32file", "win32pipe", "win32security"):
        sys.modules.setdefault(name, types.ModuleType(name))
    sys.modules.setdefault("winerror", winerror)

from verkomvpn import protocol  # noqa: E402
from verkomvpn.windows import client  # noqa: E402


class FakeConn:
    def __init__(self):
        self.incoming = queue.Queue()
        self.sent = []
        self.closed = False

    def read(self, size=65536):
        return self.incoming.get(timeout=3)

    def write(self, data):
        self.sent.append(data)

    def close(self):
        self.closed = True

    def push(self, msg):
        self.incoming.put(protocol.encode(msg))


class Events:
    def __init__(self):
        self.out = []
        self.exits = []
        self.done = threading.Event()

    def on_output(self, text):
        self.out.append(text)

    def on_exit(self, code):
        self.exits.append(code)
        self.done.set()


class ClientTests(unittest.TestCase):
    def start(self):
        self.conn, self.ev = FakeConn(), Events()
        orig = client.pipe.connect_client
        client.pipe.connect_client = lambda: self.conn
        try:
            h = client.ServiceBackend().start(self.ev, "openconnect", "vpn.x.com", 4443,
                                              "joao", "a" * 64, "pin-sha256:" + "A" * 43 + "=")
        finally:
            client.pipe.connect_client = orig
        return h

    def sent(self):
        r = protocol.LineReader()
        return [m for d in self.conn.sent for m in r.feed(d)]

    def test_sends_pin_not_sha(self):
        self.start()
        self.assertEqual(self.sent()[0], {"op": "connect", "host": "vpn.x.com", "port": 4443,
                                          "user": "joao", "cert": "pin-sha256:" + "A" * 43 + "="})

    def test_output_input_exit(self):
        h = self.start()
        self.conn.push({"ev": "output", "text": "Password: "})
        h.write("segredo\n")
        h.stop(force=True)
        self.conn.push({"ev": "exit", "code": 0})
        self.assertTrue(self.ev.done.wait(3))
        self.assertEqual(self.ev.out, ["Password: "])
        self.assertEqual(self.ev.exits, [0])
        self.assertEqual(self.sent()[1:], [{"op": "input", "text": "segredo\n"},
                                           {"op": "stop", "force": True}])
        self.assertTrue(self.conn.closed)

    def test_service_error_ends_session(self):
        self.start()
        self.conn.push({"ev": "error", "msg": "usuário inválido"})
        self.assertTrue(self.ev.done.wait(3))
        self.assertEqual(self.ev.exits, [-1])
        self.assertIn("usuário inválido", self.ev.out[0])

    def test_service_disappears(self):
        self.start()
        self.conn.incoming.put(b"")
        self.assertTrue(self.ev.done.wait(3))
        self.assertEqual(self.ev.exits, [-1])

    def test_exit_reported_once(self):
        h = self.start()
        self.conn.push({"ev": "exit", "code": 3})
        self.assertTrue(self.ev.done.wait(3))
        h._exit(-1)
        self.assertEqual(self.ev.exits, [3])


if __name__ == "__main__":
    unittest.main()
