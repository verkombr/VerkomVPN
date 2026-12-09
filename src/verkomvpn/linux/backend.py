"""Como o tunel e iniciado com privilegios de root.

Instalado pelo .deb: pkexec + verkomvpn-helper. O helper aceita so
motor, host, porta, usuario e certificado, e monta o comando do
OpenConnect (ou do openfortivpn) sempre igual. A regra do polkit libera sem senha os membros
do grupo "verkomvpn".

Rodando do codigo-fonte (sem o helper instalado): usa sudo -n, que exige
uma regra NOPASSWD para o binario do motor (modo de desenvolvimento).
"""
import fcntl
import os
import termios

from .paths import HELPER, OPENFORTIVPN

OPENCONNECT_CANDIDATES = ("/usr/sbin/openconnect", "/usr/bin/openconnect")


def using_helper():
    return os.path.isfile(HELPER) and os.access(HELPER, os.X_OK)


def engine_installed(engine):
    if engine == "openconnect":
        return any(os.path.isfile(p) for p in OPENCONNECT_CANDIDATES)
    return os.path.isfile(OPENFORTIVPN)


def build_command(engine, host, port, user, cert_sha256, cert_pin):
    """Comando que inicia o tunel. O certificado vai no formato de cada motor."""
    cert = cert_pin if engine == "openconnect" else cert_sha256
    if using_helper():
        return ["pkexec", HELPER, engine, host, str(port), user, cert]
    # modo desenvolvimento: exige regra sudo NOPASSWD para o binario
    gw = f"{host}:{port}"
    if engine == "openconnect":
        exe = next((p for p in OPENCONNECT_CANDIDATES if os.path.isfile(p)),
                   OPENCONNECT_CANDIDATES[0])
        return ["sudo", "-n", exe, "--protocol=fortinet", gw, "--user", user,
                "--servercert", cert, "--reconnect-timeout", "30"]
    return ["sudo", "-n", OPENFORTIVPN, gw, "-u", user,
            "--trusted-cert", cert, "--pppd-accept-remote"]


def child_setup():
    """Roda no filho antes do exec.

    Nova sessao com o pty como terminal de controle: Ctrl+C escrito no pty
    vira SIGINT para o openfortivpn, e fechar o pty gera SIGHUP. Isso funciona
    mesmo com o processo rodando como root.
    """
    os.setsid()
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)
