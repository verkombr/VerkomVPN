"""Onde ficam os arquivos do app no Linux."""
import os

_HERE = os.path.dirname(os.path.abspath(__file__))


def _icon_dir():
    candidates = [
        os.environ.get("VERKOMVPN_ICONS"),
        "/usr/share/verkomvpn/icons",                                  # pacote .deb
        os.path.normpath(os.path.join(_HERE, "..", "..", "..", "assets", "icons")),  # repo
    ]
    for c in candidates:
        if c and os.path.isfile(os.path.join(c, "verkomvpn.png")):
            return c
    return candidates[1]


ICON_DIR = _icon_dir()
OPENFORTIVPN = "/usr/bin/openfortivpn"
HELPER = "/usr/lib/verkomvpn/verkomvpn-helper"
POLKIT_GROUP = "verkomvpn"
