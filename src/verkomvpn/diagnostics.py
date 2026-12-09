"""Texto de diagnostico para suporte, sem dados sensiveis.

Junta versao, sistema e os logs, trocando IPs, enderecos de gateway e nomes de
usuario por marcadores. Senha e token nunca estao nos logs (o app so registra
"********"), mas os nomes das conexoes (clientes) tambem sao omitidos.
"""
import platform
import re

from . import __version__, core

IPV4_RE = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")
IPV6_RE = re.compile(r"\b(?:[0-9a-fA-F]{1,4}:){3,7}[0-9a-fA-F]{1,4}\b")
SHA_RE = re.compile(r"\b[0-9a-f]{64}\b")


def redact(text, profiles):
    secrets = []   # (texto, marcador), maiores primeiro para nao cortar no meio
    for name, p in profiles.items():
        for gw in p.get("gateways", []):
            host = core.split_gw(gw)[0] if core.valid_gw(gw) else gw
            secrets.append((host, "<gateway>"))
        if p.get("user"):
            secrets.append((p["user"], "<usuario>"))
        secrets.append((name, "<conexao>"))
    for value, mark in sorted(set(secrets), key=lambda x: -len(x[0])):
        if len(value) >= 3:
            text = re.sub(re.escape(value), mark, text, flags=re.I)
    text = IPV4_RE.sub("x.x.x.x", text)
    text = IPV6_RE.sub("x:x:x:x", text)
    text = SHA_RE.sub("<hash>", text)
    return text


def build(app_log, profiles, *, extra_logs=(), settings=None, system=None):
    """extra_logs: [(titulo, texto)]; settings: dict com preferencias nao sensiveis."""
    system = system or f"{platform.system()} {platform.release()} ({platform.machine()})"
    lines = [
        f"VerkomVPN {__version__}",
        f"Sistema: {system}",
        f"Python: {platform.python_version()}",
        f"Conexões cadastradas: {len(profiles)}",
    ]
    for k, v in (settings or {}).items():
        lines.append(f"{k}: {v}")
    out = "\n".join(lines) + "\n\n===== Log do app =====\n" + (app_log.strip() or "(vazio)")
    for title, text in extra_logs:
        out += f"\n\n===== {title} =====\n" + (text.strip() or "(vazio)")
    return redact(out, profiles) + "\n"


def tail(path, max_bytes=60_000):
    """Fim de um arquivo de log (ou texto explicando por que nao deu para ler)."""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            return f.read().decode("utf-8", errors="replace")
    except OSError as e:
        return f"(não foi possível ler {path}: {e.strerror})"
