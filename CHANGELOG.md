# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/);
versões seguem [SemVer](https://semver.org/lang/pt-BR/).

## [Não lançado]

### Corrigido
- Ubuntu: ao iniciar com o sistema, o app às vezes subia antes da barra do
  GNOME, ficava sem ícone na bandeja, abria a janela e o X fechava de vez.
  Agora ele espera a barra e o ícone aparece sozinho.

## [1.1.1] - 2026-12-21

### Adicionado
- Configurações → **Conexões → "Excluir todas…"**: apaga todas as conexões e
  as senhas delas, depois de confirmar.

### Alterado
- A estrela das favoritas agora é amarela.

## [1.1.0] - 2026-12-21

### Adicionado
- **Botão direito** numa conexão: Conectar, Editar, Favoritar, Selecionar
  várias e Excluir.
- **Favoritos**: a conexão favorita ganha uma ★ e fica no topo da lista (e do
  menu da bandeja).
- **Selecionar várias**: Ctrl+clique marca uma a uma, Shift+clique marca um
  intervalo e Ctrl+A marca todas as da lista; "Excluir" (ou a tecla Delete)
  apaga as marcadas de uma vez, com uma confirmação só. Esc limpa a seleção.

### Alterado
- Importar do FortiClient: as conexões novas já vêm com o usuário e a senha
  padrão das Configurações (o backup nunca traz credenciais).

## [1.0.0] - 2026-12-21

O VerkomVPN agora é escrito em **Rust**: um binário só, sem Python nem GTK no
Linux e sem Qt no Windows. Atualiza por cima da 0.8.0 mantendo conexões,
senhas, certificados e o "Iniciar com o sistema".

### Adicionado
- **Configurações** (menu ☰ → Configurações…): tema (com prévia), iniciar com
  o sistema, esconder ao conectar, atualizações automáticas, usuário/senha/porta
  padrão para conexões novas, certificados e logs de depuração.
- **Notificações** do sistema: "VPN conectada", "VPN caiu", "insira o token" e
  versão nova (no Windows, as notificações nativas).
- **Importar do FortiClient instalado** (Windows): lê as conexões direto do
  registro, sem backup e sem senha. Também importa o `.reg` exportado do
  registro e o backup XML em UTF-16. Usuário e senha nunca são importados
  (no FortiClient ficam cifrados).
- **Cabeçalho próprio** com cantos arredondados: logo, nome, estado da conexão,
  menu e botões da janela, igual no Linux e no Windows.
- Linux **arm64** (além de amd64).
- Animações no menu, nos diálogos e na troca de telas; botões com destaque ao
  passar o mouse.

### Alterado
- **Só OpenConnect**: o openfortivpn saiu (do app e do helper). O motor de
  conexões antigas é ignorado.
- "Links (servidores)" virou **Endereços**; cada endereço tem uma linha
  própria no editor.
- Certificado alterado: por padrão o app aceita o novo e registra no log (dá
  para exigir confirmação nas Configurações).
- Linux: Ubuntu 22.04+ e Debian 12+ (antes 24.04+ e 13+, por causa do GTK).
- O `.deb` agora é por arquitetura (`verkomvpn_X.Y.Z_amd64.deb`,
  `_arm64.deb`); o `verkomvpn_latest_all.deb` continua na Release para a 0.x
  se atualizar.

## [0.8.0] - 2026-12-15

### Adicionado
- **Editor de links**: no lugar do texto livre, cada link tem o campo do
  servidor e o da porta, com botões para mudar a ordem (Principal, Reserva 1,
  Reserva 2…) e remover. Colar `servidor:porta` ou o endereço inteiro do
  navegador (`https://vpn.cliente.com:4443/remote/login`) separa a porta
  sozinho. Links repetidos ou inválidos são apontados pelo número.
- **Tema claro, escuro ou automático** (menu ☰ → Tema), no Windows e no Linux.
  O automático acompanha o sistema, inclusive quando ele troca.

### Alterado
- **Linux com o mesmo visual do Windows**: cabeçalho com logo e estado,
  conexões em cartão com nome e detalhes em duas linhas, botões com texto,
  botão principal em destaque e log recolhido. As cores ficam num lugar só
  (`theme.py`) para as duas versões continuarem iguais.
- Linux: "Importar backup do FortiClient" foi para o menu ☰.

### CI
- Capturas da janela do Linux (artefato `screenshots-linux`) e, no Windows,
  capturas nos dois temas e do editor.

## [0.7.0] - 2026-12-11

### Corrigido
- **Windows: senha não ficava salva.** O Gerenciador de Credenciais agora é
  usado direto pela API do Windows (senha em UTF-16), e cada gravação é lida de
  volta para conferir. Se o Windows recusar (política da empresa, perfil
  temporário), a senha vai para um arquivo protegido com DPAPI, que só o mesmo
  usuário do Windows abre. Se nada der certo, o app avisa na tela em vez de
  falhar calado; antes, uma falha ao salvar a senha também perdia a edição da
  conexão.

### Alterado
- **Novo visual no Windows:** cabeçalho com logo e estado (Desconectado /
  Conectando / Conectado), conexões em cartão com nome e detalhes em duas
  linhas (links, persistente, última usada, conectada), botões com texto,
  campo de senha com botão de mostrar, botão principal em destaque e log
  recolhido. Visual claro igual em qualquer tema do Windows.
- "Importar backup do FortiClient" foi para o menu ☰.

### CI
- O autoteste do Windows grava, lê e apaga uma senha de verdade e gera capturas
  da janela (artefato `screenshots-windows`).
- A Release só publica os pacotes finais.
- Build do Windows não depende mais só do link do OpenConnect no GitLab (que
  sai do ar com frequência): se cair, reaproveita o OpenConnect do último
  instalador publicado (conferido pelo `SHA256SUMS` e instalado em silêncio
  numa pasta temporária do CI); depois tenta o MSYS2.

## [0.6.1] - 2026-12-09

### Adicionado
- O `.deb` passa a cadastrar o repositório apt (chave de assinatura publicada).
  Depois de instalar esta versão, as próximas chegam pelo `sudo apt upgrade`.

## [0.6.0] - 2026-12-09

### Adicionado
- **Copiar diagnóstico** (menu ☰): copia versões, sistema e logs para colar num
  chamado ou issue. IPs, servidores, usuários e nomes das conexões viram
  marcadores; senhas e tokens nunca aparecem. No Windows inclui o fim do log do
  serviço.
- **Repositório apt** no GitHub Pages, assinado com GPG: atualizações pelo
  `sudo apt upgrade` e pela Central de Atualizações. O `.deb` cadastra o
  repositório sozinho (com `Signed-By`, só para ele); apagar o arquivo
  `/etc/apt/sources.list.d/verkomvpn.sources` desliga e é respeitado.
- Windows: tela de **privacidade** no instalador e opção de desligar a busca de
  atualizações ali mesmo.
- `PRIVACY.md`, `CODE_SIGNING_POLICY.md`, guias `docs/APT-REPO.md`,
  `docs/SIGNPATH.md` e `docs/ROADMAP.md`.
- CI pronto para assinar o app, o serviço e o instalador pela SignPath
  (desligado até a aprovação do projeto).
- Metadados (produto e versão) nos `.exe` do Windows.

### Segurança
- Windows: o app só conversa com o serviço se o pipe tiver como dono a conta
  SYSTEM. Um programa comum que tente se passar pelo serviço (por exemplo, com
  o serviço parado) é recusado antes de qualquer senha ser enviada. Testado no CI.

## [0.5.0] - 2026-12-09

### Adicionado
- **Esconder a janela ao conectar**: quando a VPN conecta, a janela vai para a
  bandeja/barra superior (opção no menu ☰, ligada por padrão).
- **Aviso de atualização**: ao abrir (e a cada 12 h) o app consulta a última
  versão publicada; se houver uma nova, mostra um aviso com o botão
  **Atualizar** (também no menu do ícone). Opção no menu ☰ para desligar e
  "Verificar atualizações agora".
  - Windows: baixa o instalador, confere o SHA-256 e instala em modo silencioso
    (o Windows pede permissão uma vez); o app reabre sozinho.
  - Linux: baixa o `.deb`, confere o SHA-256 e instala com o `apt` (o sistema
    pede a senha); depois oferece reiniciar o app.
- Cada Release publica um `SHA256SUMS`.

## [0.4.1] - 2026-12-09

### Corrigido
- **Senha reenviada em loop** quando o servidor a recusava (Windows e Linux com
  OpenConnect), o que pode bloquear o usuário no FortiGate. Agora a senha vai uma
  única vez por tentativa; se o servidor pedir de novo, o app para com "Senha
  recusada" e não tenta os outros links.
- Windows: a senha chegava ao servidor com um fim de linha a mais (o OpenConnect
  para Windows só remove "\r\n" ao ler por pipe). O serviço agora envia no
  formato esperado e na página de código do sistema; o CI confere com um
  FortiGate falso, inclusive com acentos.

## [0.4.0] - 2026-12-09

### Adicionado
- **Versão para Windows 10/11** (`VerkomVPN-Setup-*.exe`): instalador único com
  o app, o OpenConnect, o Wintun e um serviço do Windows que inicia o túnel com
  privilégio (o usuário não precisa ser administrador para conectar).
  - Mesmas funções do Linux: lista de conexões, failover, token, conexão
    persistente, importação do backup do FortiClient, ícone na bandeja com
    "Conectar a…", iniciar com o Windows.
  - Senhas no Gerenciador de Credenciais do Windows.
  - O OpenConnect roda num console virtual (ConPTY), como num terminal.
- `session.py`, `protocol.py` e `servicecore.py`: lógica de sessão e do
  serviço independente de plataforma, com testes.
- CI gera o instalador no Windows e roda um teste de ponta a ponta do serviço
  instalado (pipe, recusa de opções maliciosas, OpenConnect como SYSTEM).

## [0.3.1] - 2026-12-09

### Corrigido
- Cancelar o token ou desconectar travava a tela em "Desconectando…": o
  OpenConnect ignorava o cancelamento durante o pedido de token e o app, sem
  privilégios, não conseguia encerrá-lo. Agora o `verkomvpn-helper`
  supervisiona o cliente e o encerra quando o app pede (Ctrl+\ no terminal);
  cancelar o token é imediato e desconectar faz logout limpo.
- Watchdog: a tela nunca fica presa mais de 15 s.
- Não envia mais um token vazio ao cancelar (gerava outra tentativa de login).

## [0.3.0] - 2026-12-09

### Adicionado
- Menu do ícone da barra superior: "Conectar: <última conexão>" e submenu
  "Conectar a…" com todas as conexões. Se a senha estiver salva, conecta
  sem abrir a janela; o token continua sendo pedido em janela.

### Alterado
- Status, dica do ícone e menu da barra não mostram mais o endereço do
  gateway, só o nome da conexão e o número do link. Os endereços continuam
  no log e no editor da conexão.

## [0.2.1] - 2026-12-09

### Corrigido
- OpenConnect não conectava: o app enviava ao helper o resultado da checagem
  do certificado ("ok"/"new") no lugar do `pin-sha256`. Novo teste cobre o
  fluxo completo nos dois motores.
- CI compatível com repositórios Git no formato SHA-256; `upload-artifact`
  atualizado para a v6 (Node.js 24).

## [0.2.0] - 2026-12-08

### Adicionado
- OpenConnect como motor padrão (túnel por DTLS/UDP quando disponível).
- Escolha de motor por conexão (OpenConnect ou openfortivpn) e motor padrão
  no menu.
- Certificado fixado também no formato `pin-sha256` do OpenConnect, calculado
  pelo app (sem perguntas no terminal).

### Alterado
- O helper root recebe o motor como primeiro argumento e valida o formato do
  certificado de cada motor; o cliente VPN roda com ambiente limpo.
- O pacote passa a depender de `openconnect`; `openfortivpn` vira recomendado.

## [0.1.0] - 2026-12-08

### Adicionado
- Interface GTK4 com lista de conexões, busca e log.
- Failover sequencial entre links, com troca automática antes da autenticação.
- Token 2FA em janela, só quando o FortiGate pede; cancelar encerra na hora.
- Conexão persistente com reconexão automática.
- Conexões editáveis e importação do backup do FortiClient.
- Senhas no chaveiro do sistema; certificados fixados por gateway.
- Ícone na barra superior com estado (desconectado, conectando, conectado).
- Iniciar com o sistema, minimizado na barra.
- Helper root restrito via polkit (grupo `verkomvpn`), no lugar de regra sudo.
- Pacote `.deb` e CI no GitHub Actions.
