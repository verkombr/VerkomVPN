# Política de assinatura de código

Free code signing provided by [SignPath.io](https://about.signpath.io),
certificate by [SignPath Foundation](https://signpath.org).

*(Assinatura de código gratuita fornecida pela SignPath.io, certificado da
SignPath Foundation.)*

## O que é assinado

Só os binários gerados a partir do código deste repositório, pelo GitHub Actions
(`.github/workflows/ci.yml`), em máquinas do próprio GitHub:

- `VerkomVPN.exe` (app)
- `VerkomVPN-Service.exe` (serviço)
- `VerkomVPN-Setup-<versão>.exe` (instalador)

Componentes de terceiros incluídos no instalador (OpenConnect, Wintun, Python,
Qt) vão como os projetos originais publicam e não são assinados por este
projeto.

Toda versão assinada precisa de aprovação manual de um aprovador.

## Equipe

| Papel | Quem |
|---|---|
| Autores (commits com confiança) | [@verkombr](https://github.com/verkombr) |
| Revisores (revisam contribuições externas) | [@verkombr](https://github.com/verkombr) |
| Aprovadores (aprovam cada assinatura) | [@verkombr](https://github.com/verkombr) |

Todos usam autenticação em dois fatores no GitHub e na SignPath.

## Privacidade

Veja [PRIVACY.md](PRIVACY.md). Em resumo: o programa só se comunica com os
servidores de VPN que o usuário cadastra e, se a opção estiver ligada, com o
GitHub para procurar atualizações. Essa consulta pode ser desligada no
instalador e no menu do programa.
