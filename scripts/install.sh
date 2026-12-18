#!/usr/bin/env bash
# Instala (ou atualiza) o VerkomVPN com a versao mais recente publicada.
#
#   Repositorio publico:
#     curl -fsSL https://raw.githubusercontent.com/verkombr/VerkomVPN/main/scripts/install.sh | bash
#   Repositorio privado (precisa do GitHub CLI logado: gh auth login):
#     gh api repos/verkombr/VerkomVPN/contents/scripts/install.sh --jq .content | base64 -d | bash
set -euo pipefail

REPO="${VERKOMVPN_REPO:-verkombr/VerkomVPN}"

if ! command -v apt >/dev/null; then
    echo "Este instalador e para Ubuntu/Debian (apt)." >&2
    exit 1
fi

# um .deb por arquitetura (a partir da 1.0.0)
ARCH="$(dpkg --print-architecture)"
case "$ARCH" in
    amd64|arm64) ;;
    *) echo "Arquitetura $ARCH nao suportada (so amd64 e arm64)." >&2; exit 1 ;;
esac
ASSET="verkomvpn_latest_${ARCH}.deb"
URL="https://github.com/$REPO/releases/latest/download/$ASSET"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
chmod 755 "$tmp"   # o apt le o pacote com um usuario proprio (_apt)

echo "==> Baixando a versao mais recente do VerkomVPN"
if ! curl -fL --progress-bar -o "$tmp/$ASSET" "$URL" 2>/dev/null; then
    # repositorio privado: baixa com o GitHub CLI autenticado
    if command -v gh >/dev/null && gh auth status >/dev/null 2>&1; then
        gh release download --repo "$REPO" --pattern "$ASSET" --dir "$tmp" --clobber
    else
        echo "Nao foi possivel baixar $URL." >&2
        echo "Se o repositorio for privado, instale e entre no GitHub CLI:" >&2
        echo "  sudo apt install gh && gh auth login" >&2
        exit 1
    fi
fi
chmod 644 "$tmp/$ASSET"

echo "==> Instalando (pode pedir a sua senha)"
sudo apt install -y "$tmp/$ASSET"

if ! id -nG "$USER" | tr ' ' '\n' | grep -qx verkomvpn; then
    sudo usermod -aG verkomvpn "$USER"
    echo "==> Usuario '$USER' adicionado ao grupo verkomvpn (conectar sem senha)."
fi

echo
echo "Pronto. Abra o VerkomVPN pelo menu de aplicativos."
