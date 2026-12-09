"""Teste de ponta a ponta do servico instalado (roda no CI do Windows, como admin).

Pre-requisito: VerkomVPN-Service.exe --install ja executado a partir da pasta
montada (service\\ e openconnect\\ lado a lado).

Confere: pipe acessivel, ping, recusa de opcao maliciosa, e o OpenConnect
rodando como SYSTEM dentro do ConPTY (conecta num endereco que recusa a
conexao e precisa terminar com saida e codigo de saida).
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from verkomvpn import core  # noqa: E402
from verkomvpn.protocol import LineReader, encode  # noqa: E402
from verkomvpn.windows import pipe  # noqa: E402

sys.path.insert(0, os.path.dirname(__file__))
from fake_fortigate import FakeFortiGate  # noqa: E402

PASSWORD = "Sénha 123!@#"

PIN = "pin-sha256:" + "A" * 43 + "="


def connect(retries=30):
    for _ in range(retries):
        try:
            return pipe.connect_client(timeout_ms=1000)
        except pipe.ServiceUnavailable as e:
            last = e
            time.sleep(1)
    raise SystemExit(f"servico nao respondeu: {last}")


def exchange(msg, until, timeout=90):
    conn = connect()
    conn.write(encode(msg))
    reader, got = LineReader(), []
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        data = conn.read()
        if not data:
            break
        for m in reader.feed(data):
            got.append(m)
            if until(m):
                conn.close()
                return got
    conn.close()
    raise SystemExit(f"sem resposta esperada; recebido: {got}")


def check_owner():
    """O pipe do servico instalado precisa ter dono SYSTEM (o app confere)."""
    conn = pipe.connect_client(timeout_ms=1000, verify_owner=True)
    conn.close()
    print("dono do pipe do servico: SYSTEM (verificado)")


def main():
    label = sys.argv[1] if len(sys.argv) > 1 else "padrao"
    print(f"===== e2e ({label}) =====")
    connect().close()  # espera o servico subir (o pipe aceita uma conexao por vez)
    check_owner()
    pong = exchange({"op": "ping"}, lambda m: m.get("ev") == "pong")[-1]
    print("ping:", pong)
    assert pong["running"] is False

    err = exchange({"op": "connect", "host": "127.0.0.1", "port": 9,
                    "user": "--script=calc.exe", "cert": PIN},
                   lambda m: m.get("ev") == "error")[-1]
    print("opcao maliciosa recusada:", err["msg"])

    msgs = exchange({"op": "connect", "host": "127.0.0.1", "port": 9, "user": "teste",
                     "cert": PIN}, lambda m: m.get("ev") == "exit")
    out = "".join(m.get("text", "") for m in msgs if m.get("ev") == "output")
    print(f"---- saida do OpenConnect ({label}) ----")
    print(out.strip())
    print("---- codigo de saida:", msgs[-1].get("code"))
    assert "127.0.0.1" in out, "o OpenConnect nao produziu a saida esperada"
    assert "\x1b" not in out, "sobraram codigos de terminal na saida"
    check_password(label)
    print(f"e2e ok ({label})")


def check_password(label):
    """A senha precisa chegar ao FortiGate exatamente como foi digitada."""
    import queue
    import threading
    fg = FakeFortiGate().start()
    conn = connect()
    events = queue.Queue()

    def reader():
        r = LineReader()
        while True:
            data = conn.read()
            if not data:
                events.put({"ev": "eof"})
                return
            for m in r.feed(data):
                events.put(m)

    threading.Thread(target=reader, daemon=True).start()
    conn.write(encode({"op": "connect", "host": "127.0.0.1", "port": fg.port, "user": "teste",
                       "cert": core.cert_spki_pin(fg.der)}))
    out, sent, stopped, code = "", False, False, None
    end = time.monotonic() + 60
    while time.monotonic() < end:
        try:
            m = events.get(timeout=0.5)
        except queue.Empty:
            m = {}
        if m.get("ev") == "output":
            out += m["text"]
        if m.get("ev") in ("exit", "eof", "error"):
            code = m.get("code", m.get("msg"))
            break
        if not sent and "Password:" in out:
            conn.write(encode({"op": "input", "text": PASSWORD + "\n"}))
            sent = True
        if fg.credentials and not stopped:
            conn.write(encode({"op": "stop", "force": True}))
            stopped = True
    conn.close()
    fg.stop()
    print(f"---- login no FortiGate falso ({label}) ----")
    print(core.strip_ansi(out).strip()[-2000:])
    print("requisicoes:", [(m, p) for m, p, _ in fg.requests])
    print("senha recebida:", [repr(c) for c in fg.credentials], "| esperada:", repr(PASSWORD))
    print("codigo de saida:", code)
    assert sent, "o OpenConnect nao pediu a senha"
    assert fg.credentials, "o OpenConnect nao enviou o login"
    assert fg.credentials[0] == PASSWORD, "a senha chegou diferente ao servidor"


if __name__ == "__main__":
    main()
