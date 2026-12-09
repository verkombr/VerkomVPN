#!/usr/bin/env bash
# Copia o openconnect.exe do MSYS2 e todas as DLLs de que ele depende para
# uma pasta autocontida (nao precisa do MSYS2 instalado na maquina final).
#   bash -l collect-openconnect.sh "C:\caminho\de\saida"
set -euo pipefail
out="$(cygpath -u "$1")"
mkdir -p "$out"
oc=/mingw64/bin/openconnect.exe
[ -f "$oc" ] || { echo "openconnect.exe nao encontrado (pacman -S mingw-w64-x86_64-openconnect)" >&2; exit 1; }
cp "$oc" "$out/"
ldd "$oc" | awk '/\/mingw64\//{print $3}' | sort -u | while read -r dll; do
    cp "$dll" "$out/"
done
script="$(find /mingw64 -name 'vpnc-script-win.js' 2>/dev/null | head -1 || true)"
if [ -n "$script" ]; then
    cp "$script" "$out/vpnc-script-win.js"
    echo "vpnc-script-win.js copiado de $script"
fi
"$oc" --version 2>&1 | head -3
ls -la "$out"
