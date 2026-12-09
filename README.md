<p align="center"><img src="assets/logo.png" alt="VerkomVPN" width="220"></p>

# VerkomVPN

Cliente gráfico e leve para **SSL-VPN FortiGate**, compatível com as conexões do
FortiClient VPN. Feito para quem administra vários clientes, cada um com mais de
um link, e precisa de **2FA (token)** funcionando sem abrir terminal.

> Por baixo usa o [OpenConnect](https://www.infradead.org/openconnect/) (padrão)
> ou o [openfortivpn](https://github.com/adrienverge/openfortivpn), à escolha por
> conexão. O VerkomVPN cuida da interface, do failover, das senhas e da segurança.

## Recursos

- **Failover sequencial**: testa os links de uma conexão um por vez, na ordem
  definida, e conecta no primeiro que responder. Só um token 2FA é gerado.
- **Token 2FA em janela**, apenas quando o FortiGate pede. Conexões sem 2FA
  conectam direto.
- **Conexão persistente**: se o túnel cair, refaz o failover desde o link 1.
- **Conexões editáveis** (nome, usuário, senha, links) e **importação do backup**
  do FortiClient (`.conf`).
- **Senhas no chaveiro do sistema** (GNOME Keyring / KWallet), nunca em arquivo
  e nunca na linha de comando.
- **Certificado fixado por gateway**, com aviso se mudar.
- **Ícone na barra superior** (logo = desconectado, selo laranja = conectando,
  ✅ = conectado). Fechar a janela mantém o app na barra.
- **Iniciar com o sistema**, já minimizado na barra superior; ao conectar, a
  janela vai sozinha para a bandeja.
- **Atualização pelo próprio app**: avisa quando sai versão nova e instala com
  um clique (download conferido pelo `SHA256SUMS` da Release).
- **Dois motores**: OpenConnect (padrão, com túnel DTLS/UDP) ou openfortivpn,
  por conexão. O motor padrão fica no menu ☰.
- Sem regra de `sudo`: o túnel é iniciado por um helper restrito via polkit.

## Plataformas

| Plataforma | Situação |
|---|---|
| Linux (Ubuntu/Debian, `.deb`) | ✅ suportado |
| Linux (Fedora, Arch, Flatpak) | planejado, veja [`packaging/linux`](packaging/linux) |
| Windows 10/11 (instalador `.exe`) | ✅ suportado (novo, em testes) |
| macOS | planejado, veja [`packaging/macos`](packaging/macos) |

## Instalação

<p align="center">
  <a href="https://github.com/verkombr/VerkomVPN/releases/latest/download/VerkomVPN-Setup-latest.exe"><b>⬇️ Windows (.exe)</b></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/verkombr/VerkomVPN/releases/latest/download/verkomvpn_latest_all.deb"><b>⬇️ Ubuntu/Debian (.deb)</b></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/verkombr/VerkomVPN/releases">Todas as versões</a>
</p>

### Windows 10/11

Baixe o `VerkomVPN-Setup-latest.exe` e execute. O instalador coloca tudo o que
é preciso (app, OpenConnect, Wintun e o serviço VerkomVPN) e pede a permissão de
administrador **uma vez**; depois disso, conectar não pede mais nada.

Se o Windows mostrar *"O Windows protegeu o seu computador"*, clique em **Mais
informações → Executar assim mesmo**. Isso acontece com instaladores ainda sem
assinatura digital; a assinatura está a caminho
([política de assinatura](CODE_SIGNING_POLICY.md)).

Requer Windows 10 versão 1809 ou mais nova (64 bits).

### Ubuntu / Debian

Ubuntu 24.04 ou mais novo, ou Debian 13 ou mais novo (precisa do GTK 4.10+).

### Opção 1: um comando (baixa, instala e configura)

```bash
curl -fsSL https://raw.githubusercontent.com/verkombr/VerkomVPN/main/scripts/install.sh | bash
```

O mesmo comando também **atualiza** para a versão mais nova.

### Opção 2: baixar o arquivo

Baixe o `.deb` pelo link acima (ou em **Releases**) e instale pelo terminal:

```bash
sudo apt install ./verkomvpn_latest_all.deb
```

Instalando pelo terminal, o instalador cria o grupo `verkomvpn` e coloca seu
usuário nele, o que permite conectar sem digitar a senha de administrador. Se
instalar com dois cliques (loja de aplicativos), rode uma vez:

```bash
sudo usermod -aG verkomvpn $USER
```

### Opção 3: repositório apt (atualiza junto com o sistema)

```bash
sudo curl -fsSLo /usr/share/keyrings/verkomvpn-archive-keyring.gpg \
  https://verkombr.github.io/VerkomVPN/apt/verkomvpn-archive-keyring.gpg
sudo curl -fsSLo /etc/apt/sources.list.d/verkomvpn.sources \
  https://verkombr.github.io/VerkomVPN/apt/verkomvpn.sources
sudo apt update && sudo apt install verkomvpn
```

Instalando pelas opções 1 ou 2, o pacote já cadastra esse repositório, então as
próximas versões chegam pelo `sudo apt upgrade` e pela Central de Atualizações.
Para não usar o repositório, apague `/etc/apt/sources.list.d/verkomvpn.sources`
(as atualizações seguintes respeitam a remoção).

Os pacotes não trazem nenhuma conexão nem configuração: cada usuário cadastra as
suas ou importa o backup do FortiClient.

No GNOME, o ícone da barra superior usa a extensão **AppIndicator**, que já vem
ativa no Ubuntu. Em outras distribuições, instale
`gnome-shell-extension-appindicator`. KDE, XFCE e Cinnamon suportam nativamente.

## Uso

1. Clique em **+** para criar uma conexão, ou no ícone de pasta para importar o
   backup do FortiClient.
2. Selecione a conexão e clique em **Conectar** (ou dê clique duplo).
3. Se o FortiGate pedir, digite o token na janela que abrir.

Em cada conexão, os links ficam um por linha (`host:porta`), na ordem em que
devem ser tentados.

### Como o failover decide

| Situação | O que acontece |
|---|---|
| Link não responde (3 s) | tenta o próximo |
| Link responde mas falha **antes** da autenticação | tenta o próximo |
| Senha recusada | para (estaria errada em todos os links) |
| Falha **depois** do pedido de token | para (trocar de link geraria outro token) |
| Túnel cai com "persistente" ligado | refaz o failover desde o link 1 |

## Desenvolvimento

```bash
sudo apt install openconnect openfortivpn python3-gi gir1.2-gtk-4.0 gir1.2-secret-1 gir1.2-gdkpixbuf-2.0
make test     # testes (só biblioteca padrão)
make run      # roda do código-fonte
make deb      # gera dist/verkomvpn_<versão>_all.deb
make install  # gera e instala o .deb
```

Rodando do código-fonte sem o pacote instalado, o app usa `sudo -n` no binário
do motor e precisa de uma regra NOPASSWD. Com o pacote instalado, usa o helper.

Estrutura do repositório: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).
Modelo de segurança: [`SECURITY.md`](SECURITY.md).

### Publicar uma versão

1. Atualize `__version__` em `src/verkomvpn/__init__.py` e o `CHANGELOG.md`
   (seção `## [X.Y.Z] - data`).
2. `git tag vX.Y.Z && git push --tags`
3. O GitHub Actions roda os testes, gera o `.deb` e cria a Release com as notas
   do CHANGELOG, o `verkomvpn_X.Y.Z_all.deb` e o `verkomvpn_latest_all.deb`
   (usado pelo link de download e pelo `scripts/install.sh`).

## Privacidade e assinatura

- [Privacidade](PRIVACY.md): sem telemetria; só fala com os seus servidores de
  VPN e, se você deixar, com o GitHub para procurar atualizações.
- [Política de assinatura de código](CODE_SIGNING_POLICY.md)
- [Segurança](SECURITY.md)

## Licença

[Apache-2.0](LICENSE). FortiGate e FortiClient são marcas da Fortinet, Inc.;
este projeto não tem vínculo com a Fortinet.
