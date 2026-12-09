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

from verkomvpn.protocol import LineReader, encode  # noqa: E402
from verkomvpn.windows import pipe  # noqa: E402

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


def main():
    label = sys.argv[1] if len(sys.argv) > 1 else "padrao"
    print(f"===== e2e ({label}) =====")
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
    print(f"e2e ok ({label})")


if __name__ == "__main__":
    main()
