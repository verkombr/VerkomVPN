"""Como o tunel e iniciado com privilegios de root.

Instalado pelo .deb: pkexec + verkomvpn-helper. O helper aceita so
host, porta, usuario e hash do certificado, e monta o comando do
openfortivpn sempre igual. A regra do polkit libera sem senha os membros
do grupo "verkomvpn".

Rodando do codigo-fonte (sem o helper instalado): usa sudo -n, que exige
uma regra NOPASSWD para /usr/bin/openfortivpn (modo de desenvolvimento).
"""
import fcntl
import os
import termios

from .paths import HELPER, OPENFORTIVPN


def using_helper():
    return os.path.isfile(HELPER) and os.access(HELPER, os.X_OK)


def build_command(host, port, user, cert):
    if using_helper():
        return ["pkexec", HELPER, host, str(port), user, cert]
    return ["sudo", "-n", OPENFORTIVPN, f"{host}:{port}", "-u", user,
            "--trusted-cert", cert, "--pppd-accept-remote"]


def child_setup():
    """Roda no filho antes do exec.

    Nova sessao com o pty como terminal de controle: Ctrl+C escrito no pty
    vira SIGINT para o openfortivpn, e fechar o pty gera SIGHUP. Isso funciona
    mesmo com o processo rodando como root.
    """
    os.setsid()
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)
