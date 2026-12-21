# Segurança

## Modelo

Criar um túnel VPN exige root (interface `ppp`, rotas, DNS). O VerkomVPN separa
a interface, que roda como usuário comum, da única parte privilegiada:

```
VerkomVPN (usuário)
   └─ pkexec /usr/lib/verkomvpn/verkomvpn-helper openconnect HOST PORTA USUÁRIO PIN
        │  (supervisor: encerra o cliente quando o app pede)
        └─ openconnect --protocol=fortinet HOST:PORTA --user USUÁRIO
                 --servercert pin-sha256:… --reconnect-timeout 30
```

O cliente VPN é executado com ambiente limpo (só `PATH` e `LANG`).

Para cancelar, o app (sem privilégios) escreve Ctrl+\ no terminal do cliente;
o terminal gera SIGQUIT, que o cliente ignora e o helper usa como ordem de
parada (SIGTERM e, após 3 s, SIGKILL). Desconectar uma VPN ativa usa Ctrl+C
primeiro, para o logout limpo restaurar rotas e DNS.

- **O helper aceita apenas 5 argumentos validados** (o motor, que só pode ser
  `openconnect`, host, porta, usuário e o `pin-sha256` do certificado) e sempre
  monta o mesmo comando. Nenhuma opção do cliente VPN vem do usuário. Uma regra
  de `sudo` para o `openconnect` aceitaria `--script`, `-c arquivo` etc., o que
  equivale a liberar root. Desde a 1.0.0 o helper recusa o `openfortivpn`.
- **Polkit**: membros do grupo `verkomvpn` na sessão local ativa usam o helper
  sem senha. Os demais precisam da senha de administrador.
- **Senha e token** passam pela entrada padrão (pty), nunca pela linha de
  comando, que qualquer processo pode ler em `ps`.
- **Senhas** ficam no chaveiro do sistema (libsecret). Se não houver chaveiro,
  nada é salvo.
- **Certificados**: o certificado de cada endereço é fixado no primeiro uso
  (SHA-256 do certificado; o `pin-sha256` do OpenConnect sai do mesmo
  certificado). Se mudar, o padrão é aceitar o novo e registrar no log (o
  FortiGate renova o certificado periodicamente); em **Configurações →
  Certificados** dá para exigir confirmação antes de conectar, o que também
  protege contra interceptação. Confira o hash do primeiro uso (aparece no log)
  com o certificado do FortiGate.
- `~/.config/verkomvpn/config.json` tem permissão `600` e contém conexões e
  certificados, mas nenhuma senha.

## Windows

A mesma separação, com um serviço do Windows no lugar do helper:

```
VerkomVPN.exe (usuário)
   └─ named pipe \\.\pipe\VerkomVPN  (só usuários logados na máquina; sem rede)
        └─ serviço VerkomVPN (LocalSystem)
             └─ openconnect.exe --protocol=fortinet HOST:PORTA --user USUÁRIO
                    --servercert pin-sha256:… --reconnect-timeout 30   (stdin/stdout por pipes)
```

- O serviço aceita só `connect` (host, porta, usuário e pin validados), `input`
  (texto digitável, sem caracteres de controle), `stop` e `ping`. O comando do
  OpenConnect é fixo.
- O OpenConnect, o `vpnc-script-win.js` e o `wintun.dll` ficam em
  `Program Files\VerkomVPN\openconnect`, onde só administradores escrevem.
- Senhas ficam no Gerenciador de Credenciais do Windows, por usuário. Se ele
  recusar (política da empresa, perfil temporário), vão para
  `%APPDATA%\VerkomVPN\senhas.dat` criptografadas com DPAPI (escopo do usuário).
  Toda gravação é lida de volta para conferir; falhas aparecem na tela e no log,
  sem a senha.
- Se o app fechar ou cair, o serviço derruba o túnel.
- O app confere quem atende o pipe antes de enviar qualquer coisa: o pipe precisa
  ter como dono a conta SYSTEM (`S-1-5-18`), o que um programa de usuário comum não consegue criar (só
  processos do sistema ou um administrador, que já controla a máquina). Mesmo
  com o serviço parado, um programa comum que crie um pipe com o mesmo nome é
  recusado, e a senha não é enviada. O CI testa esse caso (pipe de outro dono
  recusado) e confere o dono do pipe do serviço instalado.
- O "Copiar diagnóstico" troca IPs, servidores, usuários e nomes de conexão por
  marcadores antes de copiar, e não envia nada.

## Atualizações

O app consulta a API pública de Releases do GitHub (só leitura, sem login) e
aceita apenas arquivos publicados na Release deste repositório. Antes de
instalar, confere o SHA-256 contra o `SHA256SUMS` da mesma Release. Isso
protege contra download corrompido; a autenticidade vem do HTTPS do GitHub.
Os binários do Windows ainda não são assinados (veja a
[política de assinatura](CODE_SIGNING_POLICY.md)); com um certificado, o
Windows também passaria a conferir o editor do instalador.

## Reportar uma vulnerabilidade

Não abra issue pública. Use **Security → Report a vulnerability** no GitHub
(aviso privado) ou escreva para o mantenedor.
