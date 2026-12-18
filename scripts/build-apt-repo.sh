#!/usr/bin/env bash
# Monta o repositorio apt (site estatico para o GitHub Pages) a partir dos .deb.
#
#   scripts/build-apt-repo.sh DIR_COM_DEBS SAIDA [ID_DA_CHAVE_GPG]
#
# Gera SAIDA/apt/{pool,dists/stable/...} e assina Release (InRelease e
# Release.gpg) com a chave indicada, que ja precisa estar no gpg.
# Sem chave, gera sem assinatura (so para teste local; o apt recusa).
set -euo pipefail

DEBS="$1"; OUT="$2"; KEY="${3:-}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APT="$OUT/apt"
DIST="$APT/dists/stable"

rm -rf "$APT"
mkdir -p "$APT/pool/main/v/verkomvpn"
# um .deb por arquitetura (amd64, arm64); as copias "latest" da Release
# (nome fixo para download direto) nao entram no repositorio
cp "$DEBS"/verkomvpn_*.deb "$APT/pool/main/v/verkomvpn/"
rm -f "$APT"/pool/main/v/verkomvpn/verkomvpn_latest_*.deb

python3 "$ROOT/scripts/apt_index.py" "$APT"

if [ -n "$KEY" ]; then
    GPG=(gpg --batch --yes --pinentry-mode loopback --local-user "$KEY")
    [ -n "${GPG_PASSPHRASE:-}" ] && GPG+=(--passphrase-fd 3)
    "${GPG[@]}" --clearsign -o "$DIST/InRelease"   "$DIST/Release" 3<<<"${GPG_PASSPHRASE:-}"
    "${GPG[@]}" -abs       -o "$DIST/Release.gpg" "$DIST/Release" 3<<<"${GPG_PASSPHRASE:-}"
    gpg --batch --export "$KEY" > "$APT/verkomvpn-archive-keyring.gpg"
    gpg --batch --armor --export "$KEY" > "$APT/verkomvpn-archive-keyring.asc"
else
    echo "AVISO: sem chave, repositorio NAO assinado (apenas teste)." >&2
fi

cp "$ROOT/packaging/linux/verkomvpn.sources" "$APT/verkomvpn.sources"
cat > "$OUT/index.html" <<'HTML'
<!doctype html><meta charset="utf-8"><title>VerkomVPN</title>
<p>Repositório apt do <a href="https://github.com/verkombr/VerkomVPN">VerkomVPN</a>.
Instruções no README.</p>
HTML
touch "$OUT/.nojekyll"
echo "Repositorio gerado em $APT"
