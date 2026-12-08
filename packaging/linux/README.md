# Empacotamento Linux

| Arquivo | Instalado em | Função |
|---|---|---|
| `verkomvpn` | `/usr/bin/verkomvpn` | lançador |
| `verkomvpn-helper` | `/usr/lib/verkomvpn/` | único código que roda como root |
| `br.verkom.VerkomVPN.policy` | `/usr/share/polkit-1/actions/` | ação polkit do helper |
| `50-verkomvpn.rules` | `/usr/share/polkit-1/rules.d/` | grupo `verkomvpn` sem senha |
| `br.verkom.VerkomVPN.desktop` | `/usr/share/applications/` | menu de aplicativos |
| `debian/` | — | metadados do `.deb` (`control.in`, `postinst`, `postrm`) |

O `.deb` é gerado por `scripts/build-deb.sh`.

## Próximos formatos

- **RPM (Fedora/openSUSE)**: mesmos arquivos. Dependências: `python3-gobject`,
  `gtk4`, `libsecret`, `openfortivpn`, `polkit`.
- **Arch (AUR)**: um `PKGBUILD` que reaproveita o layout do `.deb`.
- **Flatpak**: não recomendado. O túnel precisa de root fora do sandbox.
