#!/usr/bin/env bash
# Gera dist/verkomvpn_<versao>_all.deb usando so dpkg-deb (sem debhelper).
#
#   scripts/build-deb.sh
#   MAINTAINER="Fulano <fulano@exemplo.com>" scripts/build-deb.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

VERSION="$(python3 -c 'import sys; sys.path.insert(0, "src"); import verkomvpn; print(verkomvpn.__version__)')"
MAINTAINER="${MAINTAINER:-verkombr <verkombr@users.noreply.github.com>}"
HOMEPAGE="${HOMEPAGE:-https://github.com/verkombr/VerkomVPN}"
PKG="verkomvpn_${VERSION}_all"
STAGE="build/deb/$PKG"
LNX="packaging/linux"

rm -rf "$STAGE"
mkdir -p "$STAGE/DEBIAN" dist

# programa
install -Dm755 "$LNX/verkomvpn"        "$STAGE/usr/bin/verkomvpn"
install -Dm755 "$LNX/verkomvpn-helper" "$STAGE/usr/lib/verkomvpn/verkomvpn-helper"
mkdir -p "$STAGE/usr/lib/verkomvpn"
(cd src && find verkomvpn -name '*.py' -not -path 'verkomvpn/windows/*' -print0 | while IFS= read -r -d '' f; do
    install -Dm644 "$f" "$ROOT/$STAGE/usr/lib/verkomvpn/$f"
done)

# integracao com o sistema
install -Dm644 "$LNX/br.verkom.VerkomVPN.desktop" "$STAGE/usr/share/applications/br.verkom.VerkomVPN.desktop"
install -Dm644 "$LNX/br.verkom.VerkomVPN.policy"  "$STAGE/usr/share/polkit-1/actions/br.verkom.VerkomVPN.policy"
install -Dm644 "$LNX/50-verkomvpn.rules"          "$STAGE/usr/share/polkit-1/rules.d/50-verkomvpn.rules"

# icones: app (hicolor) + estados da barra superior
install -Dm644 assets/icons/verkomvpn.png "$STAGE/usr/share/icons/hicolor/256x256/apps/br.verkom.VerkomVPN.png"
for f in assets/icons/*.png; do
    install -Dm644 "$f" "$STAGE/usr/share/verkomvpn/icons/$(basename "$f")"
done

# repositorio apt (so quando a chave publica ja foi publicada no projeto).
# Vai como conffile: se o usuario apagar o .sources, o dpkg nao recria; o purge remove.
KEYRING="$LNX/verkomvpn-archive-keyring.gpg"
if [ -s "$KEYRING" ]; then
    install -Dm644 "$KEYRING" "$STAGE/usr/share/keyrings/verkomvpn-archive-keyring.gpg"
    install -Dm644 "$LNX/verkomvpn.sources" "$STAGE/etc/apt/sources.list.d/verkomvpn.sources"
    echo "/etc/apt/sources.list.d/verkomvpn.sources" > "$STAGE/DEBIAN/conffiles"
    echo "Repositorio apt incluido (chave $(gpg --show-keys --with-colons "$KEYRING" 2>/dev/null | awk -F: '/^fpr/{print $10; exit}'))"
fi

# documentacao
install -Dm644 "$LNX/debian/copyright" "$STAGE/usr/share/doc/verkomvpn/copyright"
install -Dm644 README.md              "$STAGE/usr/share/doc/verkomvpn/README.md"
gzip -9n -c CHANGELOG.md > "$STAGE/usr/share/doc/verkomvpn/changelog.gz"

# metadados
SIZE="$(du -sk --exclude=DEBIAN "$STAGE" | cut -f1)"
sed -e "s|@VERSION@|$VERSION|" -e "s|@MAINTAINER@|$MAINTAINER|" \
    -e "s|@HOMEPAGE@|$HOMEPAGE|" -e "s|@SIZE@|$SIZE|" \
    "$LNX/debian/control.in" > "$STAGE/DEBIAN/control"
install -m755 "$LNX/debian/postinst" "$STAGE/DEBIAN/postinst"
install -m755 "$LNX/debian/postrm"   "$STAGE/DEBIAN/postrm"

dpkg-deb --root-owner-group -Zxz --build "$STAGE" "dist/$PKG.deb"
echo "Gerado: dist/$PKG.deb"
