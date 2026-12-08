"""Logica independente de plataforma.

Tudo aqui usa so a biblioteca padrao do Python, para poder ser reaproveitado
por versoes Windows/macOS. Nada de interface grafica nem de privilegios.
"""
import hashlib
import json
import os
import re
import shutil
import socket
import ssl
import sys
import xml.etree.ElementTree as ET

PROBE_TIMEOUT = 3        # s por link no teste de failover
RECONNECT_DELAY = 5      # s depois que o tunel cai (modo persistente)
OFFLINE_RETRY = 15       # s entre rodadas quando nenhum link responde

OTP_PROMPT = re.compile(r"(token|otp|two-factor|2fa|code|c[oó]digo)[^\n]*:\s*$", re.I)
PW_PROMPT = re.compile(r"password[^\n]*:\s*$", re.I)

HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.\-]{0,251}[A-Za-z0-9])?$")
CERT_RE = re.compile(r"^[0-9a-f]{64}$")
USER_RE = re.compile(r"^[A-Za-z0-9._@\\][A-Za-z0-9._@\\\-]{0,127}$")


# ------------------------------------------------------------- caminhos -----
def config_dir():
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "VerkomVPN")
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/VerkomVPN")
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "verkomvpn")


LEGACY_CONFIG_DIRS = [os.path.expanduser("~/.config/vpn-verkom")]


# --------------------------------------------------------------- config -----
class Config:
    """config.json: conexoes, certificados fixados e preferencias."""

    def __init__(self, path=None):
        self.dir = os.path.dirname(path) if path else config_dir()
        self.path = path or os.path.join(self.dir, "config.json")
        self.data = {}

    def load(self):
        self._migrate_legacy()
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}
        self.data.setdefault("profiles", {})
        self.data.setdefault("certs", {})
        return self

    def save(self):
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2, ensure_ascii=False)
        os.replace(tmp, self.path)

    def _migrate_legacy(self):
        """Traz a configuracao da versao pre-1.0 (~/.config/vpn-verkom)."""
        if os.path.exists(self.path):
            return
        for old in LEGACY_CONFIG_DIRS:
            old_cfg = os.path.join(old, "config.json")
            if os.path.isfile(old_cfg):
                os.makedirs(self.dir, mode=0o700, exist_ok=True)
                shutil.copy2(old_cfg, self.path)
                os.chmod(self.path, 0o600)
                return

    @property
    def profiles(self):
        return self.data["profiles"]

    @property
    def certs(self):
        return self.data["certs"]


# ------------------------------------------------ backup do FortiClient -----
def parse_forticlient_backup(path):
    """Le o backup XML exportado pelo FortiClient.

    Retorna {nome: {"gateways": [...], "user": ...}}. Senhas do backup sao
    ignoradas (vem cifradas pelo FortiClient).
    """
    profiles = {}
    tree = ET.parse(path)
    for conn in tree.findall(".//sslvpn/connections/connection"):
        name = (conn.findtext("name") or "").strip()
        srv = (conn.findtext("server") or "").strip()
        user = (conn.findtext("username") or "").strip()
        if name and srv:
            gws = [g.strip() for g in re.split(r"[;,]", srv) if g.strip()]
            profiles[name] = {"gateways": gws, "user": user}
    return profiles


def merge_profiles(existing, imported):
    """Acrescenta as conexoes novas; nao altera as que ja existem."""
    new = [n for n in imported if n not in existing]
    for n in new:
        existing[n] = imported[n]
    return new


# ------------------------------------------------------------- gateways -----
def split_gw(gw):
    """'host:porta' -> (host, porta). Sem porta, usa 443."""
    gw = gw.strip()
    if ":" in gw:
        host, port = gw.rsplit(":", 1)
        return host, int(port)
    return gw, 443


def valid_gw(gw):
    try:
        host, port = split_gw(gw)
    except ValueError:
        return False
    return bool(HOST_RE.match(host)) and 0 < port < 65536


def parse_gateway_list(text):
    return [g.strip() for g in re.split(r"[\n;,]", text) if g.strip()]


def get_cert_sha256(host, port, timeout=PROBE_TIMEOUT):
    """Conecta, faz o TLS e devolve o SHA-256 do certificado (formato do openfortivpn)."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # a confianca vem do hash fixado, nao da CA
    with socket.create_connection((host, port), timeout=timeout) as sock:
        with ctx.wrap_socket(sock, server_hostname=host) as ssock:
            return hashlib.sha256(ssock.getpeercert(binary_form=True)).hexdigest()


def check_pin(certs, key, cert):
    """'new' (primeiro uso), 'ok' (igual ao fixado) ou 'changed'."""
    old = certs.get(key)
    if old is None:
        return "new"
    return "ok" if old == cert else "changed"


# --------------------------------------------------------------- prompts ----
def classify_prompt(tail):
    """Analisa o fim da saida do openfortivpn (texto apos a ultima quebra)."""
    if OTP_PROMPT.search(tail):
        return "otp"
    if PW_PROMPT.search(tail):
        return "password"
    return None


AUTH_FAIL_MARKERS = ("could not authenticate", "permission denied",
                     "not authorized", "request dismissed",
                     "a password is required", "a terminal is required")


def is_auth_failure(line):
    low = line.lower()
    return any(m in low for m in AUTH_FAIL_MARKERS)


# --------------------------------------------------- decisao de failover ----
def decide_after_exit(*, was_up, persistent, ever_connected, auth_failed,
                      otp_prompted, more_links):
    """O que fazer quando o processo da VPN termina sozinho.

    Retorna uma tupla:
      ("reconnect", segundos)  - tunel caiu, refazer failover desde o link 1
      ("next_link",)           - link falhou antes de autenticar, tentar o proximo
      ("retry", segundos)      - nenhum link funcionou, tentar de novo depois
      ("stop", motivo)         - encerrar
    """
    if was_up:
        if persistent:
            return ("reconnect", RECONNECT_DELAY)
        return ("stop", "dropped")
    if auth_failed:
        return ("stop", "auth")
    if otp_prompted:
        # o token ja foi pedido: trocar de link geraria outro token
        return ("stop", "after_otp")
    if more_links:
        return ("next_link",)
    if persistent and ever_connected:
        return ("retry", OFFLINE_RETRY)
    return ("stop", "failed")
