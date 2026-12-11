# Privacidade

O VerkomVPN não coleta dados de uso e não tem telemetria.

## Com quem o programa se comunica

| Destino | Quando | O que vai |
|---|---|---|
| Servidores de VPN (FortiGate) que **você** cadastrou | Ao conectar | O usuário, a senha e o token que você informa, direto para o seu servidor |
| GitHub (`api.github.com`, `github.com`, `objects.githubusercontent.com`) | Ao abrir o programa e a cada 12 horas, se "Verificar atualizações automaticamente" estiver ligado; ou quando você pede | Só o que qualquer acesso à internet envia (endereço IP, versão do programa no cabeçalho `User-Agent`). Nenhuma conexão, usuário ou senha |
| Repositório apt `verkombr.github.io` (Linux, se configurado) | Quando o `apt update` do sistema roda | O mesmo de qualquer repositório apt |

**Como desligar a consulta ao GitHub:** menu ☰ → desmarque "Verificar
atualizações automaticamente". No Windows, o instalador também oferece essa
opção (desmarque na tela de tarefas). No Linux, para não usar o repositório apt,
apague `/etc/apt/sources.list.d/verkomvpn.sources`.

## O que fica no seu computador

- Lista de conexões: `~/.config/verkomvpn/config.json` (Linux) ou
  `%APPDATA%\VerkomVPN\config.json` (Windows).
- Senhas salvas: chaveiro do sistema (GNOME Keyring/KWallet) ou Gerenciador de
  Credenciais do Windows. Se o Windows não permitir o Gerenciador de
  Credenciais, a senha vai para `%APPDATA%\VerkomVPN\senhas.dat`, criptografada
  com a proteção de dados do Windows (DPAPI), que só o mesmo usuário abre.
  Nunca no arquivo de configuração e nunca no log.
- Log do serviço do Windows: `C:\ProgramData\VerkomVPN\service.log` (sem senhas
  nem tokens).

Os pacotes publicados não trazem nenhuma conexão, servidor ou usuário: cada
pessoa cadastra os seus ou importa o backup do FortiClient.

## Diagnóstico

O item "Copiar diagnóstico" só copia um texto para a área de transferência, para
você colar onde quiser. Antes de copiar, o programa troca endereços IP, nomes dos
servidores, usuários e nomes das conexões por marcadores. Nada é enviado
automaticamente.
