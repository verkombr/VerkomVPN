# Empacotamento Linux

| Arquivo | Instalado em | Função |
|---|---|---|
| (binário Rust `rust/app`) | `/usr/bin/verkomvpn` | o app |
| `verkomvpn-helper` | `/usr/lib/verkomvpn/` | único código que roda como root (Python, autocontido) |
| `br.verkom.VerkomVPN.policy` | `/usr/share/polkit-1/actions/` | ação polkit do helper |
| `50-verkomvpn.rules` | `/usr/share/polkit-1/rules.d/` | grupo `verkomvpn` sem senha |
| `br.verkom.VerkomVPN.desktop` | `/usr/share/applications/` | menu de aplicativos |
| `verkomvpn.sources` + `verkomvpn-archive-keyring.gpg` | `/etc/apt/sources.list.d/`, `/usr/share/keyrings/` | repositório apt |
| `debian/` | — | metadados do `.deb` (`control.in`, `postinst`, `postrm`) |

O `.deb` (um por arquitetura: amd64 e arm64) é gerado por
`scripts/build-deb.sh`. O CI compila no Ubuntu 22.04: o binário só depende da
glibc 2.35 (Ubuntu 22.04+, Debian 12+). A versão 1.0.0 atualiza por cima da
0.x em Python (mesmo nome de pacote; o antigo era `Architecture: all`).

## Próximos formatos

- **RPM (Fedora/openSUSE)**: mesmos arquivos. Dependências: `openconnect`,
  `polkit`, `python3` (só o helper).
- **Arch (AUR)**: um `PKGBUILD` que reaproveita o layout do `.deb`.
- **Flatpak**: não recomendado. O túnel precisa de root fora do sandbox.
