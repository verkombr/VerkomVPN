"""Diagnostico nunca pode levar enderecos, usuarios, nomes de clientes ou hashes."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from verkomvpn import diagnostics  # noqa: E402

PROFILES = {
    "Prefeitura Exemplo": {"gateways": ["vpn1.exemplo.gov.br:4443", "203.0.113.30:10443"],
                           "user": "joao.silva"},
    "EVE": {"gateways": ["eve.cliente.net"], "user": "ab"},
}

LOG = """Link 1: testando vpn1.exemplo.gov.br:4443…
Certificado de 203.0.113.30:10443 registrado: 2d00b989a21de1fa5bf8eff7a928656502f609220b10e00037888a15ba0a2bc7
conectando a vpn1.exemplo.gov.br:4443 como joao.silva
Password: ********
Got Legacy IP address 10.212.134.14
Got IPv6 route 2001:db8:85a3:0:0:8a2e:370:7334
✅ Conectado — Prefeitura Exemplo (link 1)
OpenConnect version v9.21-32 GnuTLS 3.8.11
"""


class DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.out = diagnostics.build(LOG, PROFILES, extra_logs=[("service.log", "eve.cliente.net ok")],
                                     settings={"Motor padrão": "OpenConnect"}, system="Teste 1.0")

    def test_nothing_sensitive_leaks(self):
        for secret in ("vpn1.exemplo.gov.br", "203.0.113.30", "10.212.134.14", "joao.silva",
                       "Prefeitura Exemplo", "eve.cliente.net", "2001:db8",
                       "2d00b989a21de1fa5bf8eff7a928656502f609220b10e00037888a15ba0a2bc7"):
            self.assertNotIn(secret.lower(), self.out.lower(), secret)

    def test_useful_info_kept(self):
        for keep in ("VerkomVPN", "Teste 1.0", "Conexões cadastradas: 2", "Motor padrão: OpenConnect",
                     "<gateway>", "<usuario>", "<conexao>", "x.x.x.x", "Password: ********",
                     "v9.21-32", "3.8.11", "===== service.log ====="):
            self.assertIn(keep, self.out, keep)

    def test_short_values_not_replaced_everywhere(self):
        # usuario "ab" e curto demais: substituir quebraria o texto todo
        self.assertIn("Password", self.out)

    def test_tail_missing_file(self):
        self.assertIn("não foi possível ler", diagnostics.tail("/nao/existe.log"))


if __name__ == "__main__":
    unittest.main()
