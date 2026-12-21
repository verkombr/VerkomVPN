<p align="center"><img src="assets/logo.png" alt="VerkomVPN" width="220"></p>

# VerkomVPN

Cliente gráfico e leve para **SSL-VPN FortiGate**, compatível com as conexões do
FortiClient VPN. Feito para quem administra vários clientes, cada um com mais de
um endereço, e precisa de **2FA (token)** funcionando sem abrir terminal.

> Por baixo usa o [OpenConnect](https://www.infradead.org/openconnect/). O
> VerkomVPN cuida da interface, do failover, das senhas e da segurança.
> A partir da 1.0.0 o app é escrito em Rust (um binário só, sem Python nem GTK
> no Linux e sem Qt no Windows).

## Recursos

- **Failover sequencial**: testa os endereços de uma conexão um por vez, na
  ordem definida, e conecta no primeiro que responder. Só um token 2FA é gerado.
- **Token 2FA em janela**, apenas quando o FortiGate pede. Conexões sem 2FA
  conectam direto.
- **Conexão persistente**: se o túnel cair, refaz o failover desde o primeiro
  endereço.
- **Conexões editáveis** (nome, usuário, senha, endereços) e **importação** das
  conexões do FortiClient: do FortiClient instalado no Windows, de um `.reg`
  exportado do registro ou do backup XML sem senha (o backup com senha é
  cifrado pela Fortinet e não dá para ler).
- **Configurações**: tema (sistema, claro, escuro), usuário/senha/porta padrão
  para conexões novas, iniciar com o sistema, esconder ao conectar,
  atualizações automáticas e logs de depuração.
- **Senhas no chaveiro do sistema** (GNOME Keyring / KWallet; Gerenciador de
  Credenciais no Windows), nunca em arquivo e nunca na linha de comando.
- **Certificado fixado por endereço**; se mudar (renovação do FortiGate), o app
  aceita e registra no log, ou pergunta antes, se você preferir.
- **Ícone na bandeja** (logo = desconectado, selo laranja = conectando,
  ✅ = conectado) e **notificações** ("VPN conectada", "VPN caiu", "insira o
  token"). Fechar a janela mantém o app na bandeja.
- **Atualização pelo próprio app**: avisa quando sai versão nova e instala com
  um clique (download conferido pelo `SHA256SUMS` da Release).
- Sem regra de `sudo`: no Linux o túnel é iniciado por um helper restrito via
  polkit; no Windows, por um serviço que só aceita o app.

## Plataformas

| Plataforma | Situação |
|---|---|
| Linux (Ubuntu/Debian, `.deb` amd64 e arm64) | ✅ suportado |
| Windows 10/11 (instalador `.exe`) | ✅ suportado |
| Linux (Fedora, Arch, Flatpak) | planejado, veja [`packaging/linux`](packaging/linux) |
| macOS | planejado, veja [`packaging/macos`](packaging/macos) |

## Instalação

<p align="center">
  <a href="https://github.com/verkombr/VerkomVPN/releases/latest/download/VerkomVPN-Setup-latest.exe"><b>⬇️ Windows (.exe)</b></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/verkombr/VerkomVPN/releases/latest/download/verkomvpn_latest_amd64.deb"><b>⬇️ Ubuntu/Debian (.deb, amd64)</b></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/verkombr/VerkomVPN/releases">Todas as versões (arm64 também)</a>
</p>

### Windows 10/11

Baixe o `VerkomVPN-Setup-latest.exe` e execute. O instalador coloca tudo o que
é preciso (app, OpenConnect, Wintun e o serviço VerkomVPN) e pede a permissão de
administrador **uma vez**; depois disso, conectar não pede mais nada.

Se o Windows mostrar *"O Windows protegeu o seu computador"*, clique em **Mais
informações → Executar assim mesmo**. Isso acontece com instaladores ainda sem
assinatura digital; a assinatura está a caminho
([política de assinatura](CODE_SIGNING_POLICY.md)).

Free code signing provided by [SignPath.io](https://about.signpath.io),
certificate by [SignPath Foundation](https://signpath.org).

Requer Windows 10 versão 1809 ou mais nova (64 bits). Instalar por cima de uma
versão anterior mantém as conexões, as senhas e os certificados.

### Ubuntu / Debian

Ubuntu 22.04 ou mais novo, ou Debian 12 ou mais novo (amd64 ou arm64).

### Opção 1: um comando (baixa, instala e configura)

```bash
curl -fsSL https://raw.githubusercontent.com/verkombr/VerkomVPN/main/scripts/install.sh | bash
```

O mesmo comando também **atualiza** para a versão mais nova.

### Opção 2: baixar o arquivo

Baixe o `.deb` da sua arquitetura pelo link acima (ou em **Releases**) e
instale pelo terminal:

```bash
sudo apt install ./verkomvpn_latest_amd64.deb   # ou _arm64.deb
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
suas ou importa as do FortiClient.

No GNOME, o ícone da bandeja usa a extensão **AppIndicator**, que já vem ativa
no Ubuntu. Em outras distribuições, instale `gnome-shell-extension-appindicator`.
KDE, XFCE e Cinnamon suportam nativamente.

## Uso

1. Clique em **+ Nova** para criar uma conexão, ou importe as do FortiClient
   pelo menu ☰.
2. Selecione a conexão e clique em **Conectar**.
3. Se o FortiGate pedir, digite o token na janela que abrir.

Em cada conexão, os endereços ficam em ordem: o principal e os de reserva,
tentados de cima para baixo.

### Como o failover decide

| Situação | O que acontece |
|---|---|
| Endereço não responde (3 s) | tenta o próximo |
| Endereço responde mas falha **antes** da autenticação | tenta o próximo |
| Senha recusada | para (estaria errada em todos os endereços) |
| Falha **depois** do pedido de token | para (trocar de endereço geraria outro token) |
| Túnel cai com "persistente" ligado | refaz o failover desde o primeiro |

## Desenvolvimento

O código fica em [`rust/`](rust) (workspace: `core`, `app` e
`service-windows`). Precisa do Rust 1.97 (`rustup`).

```bash
sudo apt install openconnect
make test     # testes Rust + testes do helper e do repositório apt
make run      # roda do código-fonte
make deb      # gera dist/verkomvpn_<versão>_<arq>.deb
make install  # gera e instala o .deb
```

Rodando do código-fonte sem o pacote instalado, o app usa `sudo -n` no
OpenConnect e precisa de uma regra NOPASSWD. Com o pacote instalado, usa o
helper.

Estrutura do repositório: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).
Modelo de segurança: [`SECURITY.md`](SECURITY.md).

### Publicar uma versão

1. Atualize `version` em `rust/Cargo.toml` (`[workspace.package]`) e o
   `CHANGELOG.md` (seção `## [X.Y.Z] - data`).
2. `git tag vX.Y.Z && git push --tags`
3. O GitHub Actions roda os testes, gera os `.deb` (amd64 e arm64) e o
   instalador do Windows, testa a atualização por cima da versão anterior e
   cria a Release com as notas do CHANGELOG. Os arquivos `*_latest_*` (nome
   fixo) servem aos links de download, ao `scripts/install.sh` e às
   atualizações pelo app; o `verkomvpn_latest_all.deb` (cópia do amd64) existe
   para quem ainda está na 0.x.

## Privacidade e assinatura

- [Privacidade](PRIVACY.md): sem telemetria; só fala com os seus servidores de
  VPN e, se você deixar, com o GitHub para procurar atualizações.
- [Política de assinatura de código](CODE_SIGNING_POLICY.md)
- [Segurança](SECURITY.md)

## Licença

[Apache-2.0](LICENSE). FortiGate e FortiClient são marcas da Fortinet, Inc.;
este projeto não tem vínculo com a Fortinet.
