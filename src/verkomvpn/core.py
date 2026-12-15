"""Logica independente de plataforma.

Tudo aqui usa so a biblioteca padrao do Python, para poder ser reaproveitado
por versoes Windows/macOS. Nada de interface grafica nem de privilegios.
"""
import base64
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

CERT_PROMPT = re.compile(r"enter 'yes' to accept", re.I)

ENGINE_OPENCONNECT = "openconnect"
ENGINE_OPENFORTIVPN = "openfortivpn"
ENGINES = (ENGINE_OPENCONNECT, ENGINE_OPENFORTIVPN)
DEFAULT_ENGINE = ENGINE_OPENCONNECT
ENGINE_LABELS = {ENGINE_OPENCONNECT: "OpenConnect", ENGINE_OPENFORTIVPN: "openfortivpn"}

HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.\-]{0,251}[A-Za-z0-9])?$")
CERT_RE = re.compile(r"^[0-9a-f]{64}$")
PIN_RE = re.compile(r"^pin-sha256:[A-Za-z0-9+/]{43}=$")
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

    def default_engine(self):
        e = self.data.get("default_engine")
        return e if e in ENGINES else DEFAULT_ENGINE

    def engine_for(self, profile):
        """Motor da conexao: o escolhido nela ou o padrao global."""
        e = profile.get("engine")
        return e if e in ENGINES else self.default_engine()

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


DEFAULT_PORT = 443


def parse_host_input(text, default_port=DEFAULT_PORT):
    """O que a pessoa digitou ou colou no campo "Servidor" -> (host, porta ou None).

    Aceita "vpn.cliente.com", "vpn.cliente.com:4443", "https://vpn.cliente.com:4443/remote/login"
    e "[2001:db8::1]:443". A porta so vem quando estava no texto.
    """
    t = text.strip()
    t = re.sub(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", "", t)   # https://
    t = t.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    if "@" in t:
        t = t.rsplit("@", 1)[1]
    m = re.fullmatch(r"\[([0-9a-fA-F:.]+)\](?::(\d{1,5}))?", t)
    if m:
        return m.group(1), int(m.group(2)) if m.group(2) else None
    if t.count(":") == 1:
        host, port = t.split(":")
        if port.isdigit():
            return host, int(port)
        return host, None
    return t, None


def join_gw(host, port):
    host = host.strip()
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


def gateway_rows(gws):
    """Lista salva -> [(host, porta)] para o editor."""
    rows = []
    for g in gws:
        host, port = parse_host_input(g)
        rows.append((host, port or DEFAULT_PORT))
    return rows


def validate_gateway_rows(rows):
    """[(host, porta)] do editor -> (lista para salvar, erro ou None)."""
    out, seen = [], set()
    for i, (host, port) in enumerate(rows, 1):
        host = (host or "").strip()
        if not host:
            continue
        gw = join_gw(host, port)
        if not valid_gw(gw):
            return None, f"Link {i}: servidor inválido ({host})."
        if gw.lower() in seen:
            return None, f"Link {i}: repetido."
        seen.add(gw.lower())
        out.append(gw)
    if not out:
        return None, "Informe pelo menos um link (servidor)."
    return out, None


THEMES = ("system", "light", "dark")
THEME_LABELS = {"system": "Automático (igual ao sistema)", "light": "Claro", "dark": "Escuro"}


def get_server_cert(host, port, timeout=PROBE_TIMEOUT):
    """Conecta, faz o TLS e devolve o certificado do gateway (DER)."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # a confianca vem do hash fixado, nao da CA
    with socket.create_connection((host, port), timeout=timeout) as sock:
        with ctx.wrap_socket(sock, server_hostname=host) as ssock:
            return ssock.getpeercert(binary_form=True)


def cert_sha256(der):
    """SHA-256 do certificado em hex (formato do openfortivpn --trusted-cert)."""
    return hashlib.sha256(der).hexdigest()


def _der_tlv(buf, pos):
    """Le um TLV DER em buf[pos]: devolve (tag, inicio_valor, fim)."""
    tag = buf[pos]
    length = buf[pos + 1]
    pos += 2
    if length & 0x80:
        n = length & 0x7F
        if not 1 <= n <= 4:
            raise ValueError("comprimento DER invalido")
        length = int.from_bytes(buf[pos:pos + n], "big")
        pos += n
    end = pos + length
    if end > len(buf):
        raise ValueError("DER truncado")
    return tag, pos, end


def cert_spki_pin(der):
    """pin-sha256 da chave publica (formato do OpenConnect --servercert)."""
    tag, pos, _ = _der_tlv(der, 0)          # Certificate
    if tag != 0x30:
        raise ValueError("certificado invalido")
    tag, pos, tbs_end = _der_tlv(der, pos)  # tbsCertificate
    if tag != 0x30:
        raise ValueError("certificado invalido")
    if der[pos] == 0xA0:                    # [0] version (opcional)
        pos = _der_tlv(der, pos)[2]
    for _ in range(5):                      # serial, assinatura, emissor, validade, sujeito
        pos = _der_tlv(der, pos)[2]
    tag, _, spki_end = _der_tlv(der, pos)   # subjectPublicKeyInfo
    if tag != 0x30 or spki_end > tbs_end:
        raise ValueError("certificado invalido")
    digest = hashlib.sha256(der[pos:spki_end]).digest()
    return "pin-sha256:" + base64.b64encode(digest).decode()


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
    if CERT_PROMPT.search(tail):
        return "cert"
    return None


AUTH_FAIL_MARKERS = (
    # openfortivpn
    "could not authenticate", "permission denied",
    # openconnect
    "login failed", "authentication failed", "failed to complete authentication",
    "failed to obtain webvpn cookie",
    # pkexec / sudo
    "not authorized", "request dismissed",
    "a password is required", "a terminal is required")

CONNECTED_MARKERS = ("tunnel is up and running",   # openfortivpn
                     "configured as ")              # openconnect


def is_auth_failure(line):
    low = line.lower()
    return any(m in low for m in AUTH_FAIL_MARKERS)


PASSWORD_REJECTED = "Senha recusada pelo servidor. Confira a senha (o app não tenta de novo para não bloquear o usuário)."


def is_connected_line(line):
    low = line.lower()
    return any(m in low for m in CONNECTED_MARKERS)


# ----------------------------------------------------------- terminal ------
_ANSI_RE = re.compile(
    r"\x1b\[[0-?]*[ -/]*[@-~]"          # CSI: cores, cursor, limpar linha
    r"|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"   # OSC: titulo da janela etc.
    r"|\x1b[@-Z\\-_]")                  # ESC de 2 bytes


def strip_ansi(text):
    """Remove sequencias de controle de terminal (o ConPTY do Windows as gera)."""
    return _ANSI_RE.sub("", text)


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
