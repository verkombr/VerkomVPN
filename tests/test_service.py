"""Protocolo app <-> servico e nucleo do servico (Windows), testados em qualquer SO."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from verkomvpn import protocol, servicecore  # noqa: E402
from verkomvpn.protocol import ProtocolError  # noqa: E402

PIN = "pin-sha256:" + "A" * 43 + "="
OK = {"op": "connect", "host": "vpn.exemplo.com", "port": 4443, "user": "joao.silva", "cert": PIN}


class ProtocolTests(unittest.TestCase):
    def test_line_reader_handles_partial_chunks(self):
        r = protocol.LineReader()
        data = protocol.encode({"op": "ping"}) + protocol.encode({"op": "stop", "force": True})
        self.assertEqual(r.feed(data[:5]), [])
        self.assertEqual(r.feed(data[5:]), [{"op": "ping"}, {"op": "stop", "force": True}])

    def test_line_reader_rejects_garbage(self):
        with self.assertRaises(ProtocolError):
            protocol.LineReader().feed(b"{nao e json\n")
        with self.assertRaises(ProtocolError):
            protocol.LineReader().feed(b"[1,2]\n")
        with self.assertRaises(ProtocolError):
            protocol.LineReader().feed(b"x" * (protocol.MAX_LINE + 1))

    def test_validate_connect(self):
        self.assertEqual(protocol.validate_connect(OK), ("vpn.exemplo.com", 4443, "joao.silva", PIN))
        bad = [dict(OK, host="-c"), dict(OK, host="a b"), dict(OK, port="443"),
               dict(OK, port=True), dict(OK, port=0), dict(OK, port=70000),
               dict(OK, user="--script=x"), dict(OK, user=""), dict(OK, cert="a" * 64),
               dict(OK, cert=PIN + " --script=x"), {"op": "connect"}]
        for msg in bad:
            with self.assertRaises(ProtocolError, msg=msg):
                protocol.validate_connect(msg)

    def test_argv_is_fixed(self):
        self.assertEqual(
            protocol.openconnect_argv("C:\\oc\\openconnect.exe", "vpn.exemplo.com", 4443, "joao", PIN),
            ["C:\\oc\\openconnect.exe", "--protocol=fortinet", "vpn.exemplo.com:4443",
             "--user", "joao", "--servercert", PIN, "--reconnect-timeout", "30"])

    def test_validate_input_blocks_control_chars(self):
        self.assertEqual(protocol.validate_input({"text": "123456\n"}), "123456\n")
        for bad in ("\x03", "a\x1cb", "\r\n", 5, "x" * 5000):
            with self.assertRaises(ProtocolError):
                protocol.validate_input({"text": bad})


class FakeRunner:
    def __init__(self, argv, on_output, on_exit):
        self.argv, self.on_output, self.on_exit = argv, on_output, on_exit
        self.written, self.interrupts, self.kills = [], 0, 0

    def write(self, text): self.written.append(text)
    def interrupt(self): self.interrupts += 1
    def kill(self): self.kills += 1


class FakeTimer:
    created = []

    def __init__(self, sec, fn, args):
        self.sec, self.fn, self.args, self.cancelled = sec, fn, args, False
        FakeTimer.created.append(self)

    def start(self): pass
    def cancel(self): self.cancelled = True
    def fire(self): self.fn(*self.args)


class ServiceCoreTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.runners = []
        FakeTimer.created = []

        def factory(argv, on_output, on_exit):
            r = FakeRunner(argv, on_output, on_exit)
            self.runners.append(r)
            return r

        self.core = servicecore.ServiceCore(factory, self.sent.append, "C:\\oc\\openconnect.exe",
                                            timer_factory=FakeTimer)

    def errors(self):
        return [m["msg"] for m in self.sent if m.get("ev") == "error"]

    def test_connect_input_output_exit(self):
        self.core.handle(OK)
        r = self.runners[0]
        self.assertEqual(r.argv[2], "vpn.exemplo.com:4443")
        r.on_output("Password: ")
        self.core.handle({"op": "input", "text": "segredo\n"})
        self.assertEqual(r.written, ["segredo\n"])
        r.on_exit(0)
        self.assertEqual(self.sent, [{"ev": "output", "text": "Password: "}, {"ev": "exit", "code": 0}])
        self.assertIsNone(self.core.runner)

    def test_rejects_bad_requests(self):
        self.core.handle(dict(OK, user="--script=calc.exe"))
        self.core.handle({"op": "input", "text": "x\n"})
        self.core.handle({"op": "formatar_c"})
        self.assertEqual(self.runners, [])
        self.assertEqual(len(self.errors()), 3)

    def test_only_one_tunnel(self):
        self.core.handle(OK)
        self.core.handle(OK)
        self.assertEqual(len(self.runners), 1)
        self.assertIn("já existe", self.errors()[0])

    def test_stop_logout_then_kill(self):
        self.core.handle(OK)
        r = self.runners[0]
        self.core.handle({"op": "stop", "force": False})
        self.assertEqual((r.interrupts, r.kills), (1, 0))
        FakeTimer.created[0].fire()
        self.assertEqual(r.kills, 1)

    def test_stop_force_kills_now(self):
        self.core.handle(OK)
        self.core.handle({"op": "stop", "force": True})
        self.assertEqual(self.runners[0].kills, 1)

    def test_exit_cancels_pending_kill(self):
        self.core.handle(OK)
        r = self.runners[0]
        self.core.handle({"op": "stop", "force": False})
        r.on_exit(0)
        self.assertTrue(FakeTimer.created[0].cancelled)

    def test_client_gone_stops_tunnel(self):
        self.core.handle(OK)
        self.core.client_gone()
        self.assertEqual(self.runners[0].interrupts, 1)

    def test_ping(self):
        self.core.handle({"op": "ping"})
        self.assertEqual(self.sent[-1]["ev"], "pong")
        self.assertFalse(self.sent[-1]["running"])


if __name__ == "__main__":
    unittest.main()
