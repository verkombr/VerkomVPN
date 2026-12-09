"""Protocolo entre o app (usuario comum) e o servico privilegiado (Windows).

Mensagens JSON, uma por linha (UTF-8), num named pipe.

App -> servico:
    {"op": "connect", "host": "...", "port": 4443, "user": "...", "cert": "pin-sha256:..."}
    {"op": "input", "text": "senha ou token\\n"}
    {"op": "stop", "force": false}      # false: logout limpo (Ctrl+C); true: encerra
    {"op": "ping"}

Servico -> app:
    {"ev": "output", "text": "..."}     # saida do OpenConnect (sem codigos de terminal)
    {"ev": "exit", "code": 0}
    {"ev": "error", "msg": "..."}
    {"ev": "pong", "version": "...", "running": false}
"""
import json

from .core import HOST_RE, PIN_RE, USER_RE

MAX_LINE = 64 * 1024
MAX_INPUT = 4096


class ProtocolError(ValueError):
    pass


def encode(msg):
    return (json.dumps(msg, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


class LineReader:
    """Junta pedacos lidos do pipe e devolve mensagens completas."""

    def __init__(self):
        self.buf = b""

    def feed(self, data):
        self.buf += data
        if len(self.buf) > MAX_LINE and b"\n" not in self.buf:
            self.buf = b""
            raise ProtocolError("mensagem grande demais")
        msgs = []
        while b"\n" in self.buf:
            line, self.buf = self.buf.split(b"\n", 1)
            if not line.strip():
                continue
            try:
                msg = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as e:
                raise ProtocolError(f"mensagem invalida: {e}") from None
            if not isinstance(msg, dict):
                raise ProtocolError("mensagem invalida")
            msgs.append(msg)
        return msgs


def validate_connect(msg):
    """Confere um pedido de conexao. Devolve (host, port, user, cert)."""
    host = msg.get("host")
    port = msg.get("port")
    user = msg.get("user")
    cert = msg.get("cert")
    if not isinstance(host, str) or not HOST_RE.match(host):
        raise ProtocolError("host inválido")
    if isinstance(port, bool) or not isinstance(port, int) or not 0 < port < 65536:
        raise ProtocolError("porta inválida")
    if not isinstance(user, str) or not USER_RE.match(user):
        raise ProtocolError("usuário inválido")
    if not isinstance(cert, str) or not PIN_RE.match(cert):
        raise ProtocolError("pin do certificado inválido")
    return host, port, user, cert


def openconnect_argv(exe, host, port, user, cert):
    """Comando fixo do OpenConnect; nada vem do app alem dos 4 valores validados."""
    return [exe, "--protocol=fortinet", f"{host}:{port}",
            "--user", user,
            "--servercert", cert,
            "--reconnect-timeout", "30"]


def validate_input(msg):
    text = msg.get("text")
    if not isinstance(text, str) or len(text) > MAX_INPUT:
        raise ProtocolError("entrada inválida")
    # so texto digitavel e quebra de linha: nada de Ctrl+C/Ctrl+\ etc. por aqui
    if any(ord(c) < 32 and c != "\n" for c in text):
        raise ProtocolError("entrada inválida")
    return text
