"""Verificacao de atualizacoes nas Releases do GitHub (repositorio publico).

Independente de plataforma: consulta a ultima Release, compara versoes,
baixa um arquivo e confere o SHA-256 contra o SHA256SUMS publicado pelo CI.
Quem instala e o app de cada sistema (windows/app.py, linux/app.py).
"""
import hashlib
import json
import os
import re
import urllib.request

from . import REPO, __version__

API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
DOWNLOAD_PREFIX = f"https://github.com/{REPO}/releases/download/"
SUMS_NAME = "SHA256SUMS"
CHECK_INTERVAL = 12 * 3600   # s entre verificacoes com o app aberto

ASSET_WINDOWS = "VerkomVPN-Setup-latest.exe"
ASSET_DEB = "verkomvpn_latest_all.deb"


class UpdateError(Exception):
    pass


def parse_version(text):
    m = re.match(r"^v?(\d+)\.(\d+)\.(\d+)", (text or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def is_newer(latest, current=__version__):
    a, b = parse_version(latest), parse_version(current)
    return bool(a and b and a > b)


class UpdateInfo:
    def __init__(self, version, page, notes, assets):
        self.version = version
        self.page = page
        self.notes = notes
        self.assets = assets      # {nome: url}

    def __repr__(self):
        return f"UpdateInfo({self.version!r}, {sorted(self.assets)})"


def _get(url, timeout, opener, accept="application/octet-stream"):
    req = urllib.request.Request(url, headers={
        "Accept": accept, "User-Agent": f"VerkomVPN/{__version__}"})
    return opener(req, timeout=timeout)


def fetch_latest(timeout=8, opener=urllib.request.urlopen):
    try:
        with _get(API_LATEST, timeout, opener, "application/vnd.github+json") as r:
            data = json.load(r)
    except (OSError, ValueError) as e:
        raise UpdateError(f"não foi possível consultar as versões: {e}") from None
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    tag = str(data.get("tag_name", ""))
    if not parse_version(tag):
        return None
    assets = {}
    for a in data.get("assets") or []:
        name, url = a.get("name"), a.get("browser_download_url")
        # so aceita arquivos da Release deste repositorio
        if isinstance(name, str) and isinstance(url, str) and url.startswith(DOWNLOAD_PREFIX):
            assets[name] = url
    return UpdateInfo(tag.lstrip("v"), data.get("html_url") or RELEASES_PAGE,
                      data.get("body") or "", assets)


def check(timeout=8, opener=urllib.request.urlopen):
    """Devolve UpdateInfo se houver versao mais nova; None se estiver em dia."""
    info = fetch_latest(timeout, opener)
    return info if info and is_newer(info.version) else None


def parse_sums(text):
    sums = {}
    for line in text.splitlines():
        parts = line.strip().split()
        if len(parts) == 2 and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            sums[parts[1].lstrip("*")] = parts[0].lower()
    return sums


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download_verified(info, asset_name, dest_dir, timeout=120,
                      opener=urllib.request.urlopen, progress=None):
    """Baixa o arquivo e confere o SHA-256. Devolve o caminho."""
    if asset_name not in info.assets:
        raise UpdateError(f"a versão {info.version} não tem o arquivo {asset_name}")
    if SUMS_NAME not in info.assets:
        raise UpdateError(f"a versão {info.version} não publicou {SUMS_NAME}")
    try:
        with _get(info.assets[SUMS_NAME], timeout, opener) as r:
            sums = parse_sums(r.read(64 * 1024).decode("utf-8", errors="replace"))
    except OSError as e:
        raise UpdateError(f"falha ao baixar {SUMS_NAME}: {e}") from None
    expected = sums.get(asset_name)
    if not expected:
        raise UpdateError(f"{asset_name} não está no {SUMS_NAME}")

    os.makedirs(dest_dir, exist_ok=True)
    path = os.path.join(dest_dir, f"{info.version}-{asset_name}")
    tmp = path + ".part"
    try:
        with _get(info.assets[asset_name], timeout, opener) as r, open(tmp, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0) if hasattr(r, "headers") else 0
            done = 0
            while True:
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    except OSError as e:
        raise UpdateError(f"falha ao baixar {asset_name}: {e}") from None
    got = sha256_file(tmp)
    if got != expected:
        os.remove(tmp)
        raise UpdateError("o arquivo baixado não confere com o SHA256SUMS (download corrompido?)")
    os.replace(tmp, path)
    return path
