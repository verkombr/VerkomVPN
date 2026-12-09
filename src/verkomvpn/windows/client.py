"""Backend da Session no Windows: fala com o servico VerkomVPN pelo named pipe."""
import threading

from ..protocol import LineReader, ProtocolError, encode
from . import pipe


class ServiceBackend:
    def start(self, events, engine, host, port, user, cert_sha256, cert_pin):
        conn = pipe.connect_client()          # ServiceUnavailable e OSError
        handle = ServiceHandle(conn, events)
        handle.send({"op": "connect", "host": host, "port": port, "user": user,
                     "cert": cert_pin})
        return handle


class ServiceHandle:
    def __init__(self, conn, events):
        self.conn = conn
        self.events = events
        self.exited = False
        self.lock = threading.Lock()
        threading.Thread(target=self._read_loop, daemon=True).start()

    def send(self, msg):
        try:
            self.conn.write(encode(msg))
        except (pipe.PipeClosed, OSError):
            self._exit(-1)

    def write(self, text):
        self.send({"op": "input", "text": text})

    def stop(self, force):
        self.send({"op": "stop", "force": bool(force)})

    def _exit(self, code):
        with self.lock:
            if self.exited:
                return
            self.exited = True
        self.events.on_exit(code)
        self.conn.close()

    def _read_loop(self):
        reader = LineReader()
        while True:
            try:
                data = self.conn.read()
            except OSError:
                data = b""
            if not data:
                self.events.on_output("ERROR: conexão com o serviço VerkomVPN encerrada\n")
                self._exit(-1)
                return
            try:
                msgs = reader.feed(data)
            except ProtocolError as e:
                self.events.on_output(f"ERROR: resposta inválida do serviço: {e}\n")
                self._exit(-1)
                return
            for msg in msgs:
                ev = msg.get("ev")
                if ev == "output":
                    self.events.on_output(str(msg.get("text", "")))
                elif ev == "exit":
                    code = msg.get("code")
                    self._exit(code if isinstance(code, int) else -1)
                    return
                elif ev == "error":
                    self.events.on_output(f"ERROR: {msg.get('msg')}\n")
                    self._exit(-1)
                    return
