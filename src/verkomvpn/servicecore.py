"""Nucleo do servico privilegiado, independente de plataforma.

O servico do Windows (windows/service.py) liga isto a um named pipe e a um
console virtual (ConPTY). Aqui fica so a logica, testavel em qualquer sistema:
validar pedidos, iniciar um unico tunel, repassar entrada/saida e encerrar.

runner_factory(argv, on_output, on_exit) deve devolver um objeto com:
    write(text)   - escreve no console do cliente VPN
    interrupt()   - Ctrl+C (logout limpo)
    kill()        - encerra o processo e os filhos
"""
import threading

from . import __version__
from .protocol import ProtocolError, openconnect_argv, validate_connect, validate_input

LOGOUT_TIMEOUT = 6.0   # s entre Ctrl+C e encerramento forcado


class ServiceCore:
    def __init__(self, runner_factory, send, openconnect_exe, timer_factory=threading.Timer,
                 log=lambda msg: None):
        self.runner_factory = runner_factory
        self.send = send
        self.openconnect_exe = openconnect_exe
        self.timer_factory = timer_factory
        self.log = log
        self.runner = None
        self.lock = threading.RLock()
        self._kill_timer = None

    # ---------------------------------------------------------- pedidos --
    def handle(self, msg):
        op = msg.get("op")
        try:
            if op == "connect":
                self._connect(msg)
            elif op == "input":
                text = validate_input(msg)
                with self.lock:
                    if self.runner is None:
                        raise ProtocolError("nenhuma conexão em andamento")
                    self.runner.write(text)
            elif op == "stop":
                self.stop(force=bool(msg.get("force")))
            elif op == "ping":
                with self.lock:
                    running = self.runner is not None
                self.send({"ev": "pong", "version": __version__, "running": running})
            else:
                raise ProtocolError("operação desconhecida")
        except ProtocolError as e:
            self.send({"ev": "error", "msg": str(e)})

    def _connect(self, msg):
        host, port, user, cert = validate_connect(msg)
        with self.lock:
            if self.runner is not None:
                raise ProtocolError("já existe uma conexão em andamento")
            argv = openconnect_argv(self.openconnect_exe, host, port, user, cert)
            self.log(f"conectando a {host}:{port} como {user}")
            holder = {}

            def on_output(text):
                self.send({"ev": "output", "text": text})

            def on_exit(code):
                with self.lock:
                    if self.runner is holder.get("runner"):
                        self.runner = None
                        self._cancel_kill_timer()
                self.send({"ev": "exit", "code": code})

            try:
                runner = self.runner_factory(argv, on_output, on_exit)
            except OSError as e:
                raise ProtocolError(f"falha ao iniciar o OpenConnect: {e}") from None
            holder["runner"] = runner
            self.runner = runner

    # -------------------------------------------------------- encerrar ---
    def stop(self, force):
        with self.lock:
            runner = self.runner
            if runner is None:
                return
            if force:
                self._cancel_kill_timer()
                runner.kill()
                return
            runner.interrupt()
            if self._kill_timer is None:
                self._kill_timer = self.timer_factory(LOGOUT_TIMEOUT, self._kill_if, [runner])
                self._kill_timer.daemon = True
                self._kill_timer.start()

    def _kill_if(self, runner):
        with self.lock:
            self._kill_timer = None
            if self.runner is runner:
                runner.kill()

    def _cancel_kill_timer(self):
        if self._kill_timer is not None:
            self._kill_timer.cancel()
            self._kill_timer = None

    def client_gone(self):
        """O app fechou (ou caiu): nenhum tunel fica sem dono."""
        self.stop(force=False)
