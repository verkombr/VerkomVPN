# Segurança

## Modelo

Criar um túnel VPN exige root (interface `ppp`, rotas, DNS). O VerkomVPN separa
a interface, que roda como usuário comum, da única parte privilegiada:

```
VerkomVPN (usuário)
   └─ pkexec /usr/lib/verkomvpn/verkomvpn-helper MOTOR HOST PORTA USUÁRIO CERT
        │  (supervisor: encerra o cliente quando o app pede)
        ├─ openconnect --protocol=fortinet HOST:PORTA --user USUÁRIO
        │        --servercert pin-sha256:… --reconnect-timeout 30
        └─ openfortivpn HOST:PORTA -c /dev/null -u USUÁRIO
                 --trusted-cert SHA256 --pppd-accept-remote
```

O cliente VPN é executado com ambiente limpo (só `PATH` e `LANG`).

Para cancelar, o app (sem privilégios) escreve Ctrl+\ no terminal do cliente;
o terminal gera SIGQUIT, que o cliente ignora e o helper usa como ordem de
parada (SIGTERM e, após 3 s, SIGKILL). Desconectar uma VPN ativa usa Ctrl+C
primeiro, para o logout limpo restaurar rotas e DNS.

- **O helper aceita apenas 5 argumentos validados** (motor, host, porta,
  usuário e certificado no formato do motor) e sempre monta o mesmo comando.
  Nenhuma opção do cliente VPN vem do usuário. Uma regra de `sudo` para o
  `openconnect` ou o `openfortivpn` aceitaria `--script`, `--pppd-plugin`,
  `-c arquivo` etc., o que equivale a liberar root.
- **Polkit**: membros do grupo `verkomvpn` na sessão local ativa usam o helper
  sem senha. Os demais precisam da senha de administrador.
- **Senha e token** passam pela entrada padrão (pty), nunca pela linha de
  comando, que qualquer processo pode ler em `ps`.
- **Senhas** ficam no chaveiro do sistema (libsecret). Se não houver chaveiro,
  nada é salvo.
- **Certificados**: o certificado de cada gateway é fixado no primeiro uso
  (SHA-256 do certificado; o `pin-sha256` do OpenConnect sai do mesmo certificado). Se
  mudar, o app avisa antes de conectar. Confira o hash do primeiro uso (aparece
  no log) com o certificado do FortiGate.
- `~/.config/verkomvpn/config.json` tem permissão `600` e contém conexões e
  certificados, mas nenhuma senha.

## Windows

A mesma separação, com um serviço do Windows no lugar do helper:

```
VerkomVPN.exe (usuário)
   └─ named pipe \\.\pipe\VerkomVPN  (só usuários logados na máquina; sem rede)
        └─ serviço VerkomVPN (LocalSystem)
             └─ openconnect.exe --protocol=fortinet HOST:PORTA --user USUÁRIO
                    --servercert pin-sha256:… --reconnect-timeout 30   (num ConPTY)
```

- O serviço aceita só `connect` (host, porta, usuário e pin validados), `input`
  (texto digitável, sem caracteres de controle), `stop` e `ping`. O comando do
  OpenConnect é fixo.
- O OpenConnect, o `vpnc-script-win.js` e o `wintun.dll` ficam em
  `Program Files\VerkomVPN\openconnect`, onde só administradores escrevem.
- Senhas ficam no Gerenciador de Credenciais do Windows, por usuário.
- Se o app fechar ou cair, o serviço derruba o túnel.
- **Limitação conhecida:** o app ainda não confere a identidade de quem atende
  o pipe. O serviço cria o pipe ao iniciar com o Windows e não deixa outro
  processo criar o mesmo nome; mas, com o serviço parado, um programa local
  poderia se passar por ele. Verificar o processo do servidor do pipe está
  nos próximos passos.

## Atualizações

O app consulta a API pública de Releases do GitHub (só leitura, sem login) e
aceita apenas arquivos publicados na Release deste repositório. Antes de
instalar, confere o SHA-256 contra o `SHA256SUMS` da mesma Release. Isso
protege contra download corrompido; a autenticidade vem do HTTPS do GitHub.
Com a assinatura de código (próximo passo), o Windows também passa a conferir
o editor do instalador.

## Reportar uma vulnerabilidade

Não abra issue pública. Use **Security → Report a vulnerability** no GitHub
(aviso privado) ou escreva para o mantenedor.
