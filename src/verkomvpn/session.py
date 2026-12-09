"""Sessao de conexao, independente de interface e de plataforma.

Faz o mesmo que o app do Linux: testa os links em ordem (failover), confere o
certificado fixado, responde a senha, pede o token a interface, detecta a
conexao, reconecta no modo persistente e encerra sem travar.

Quem usa fornece tres objetos:

ui       - log(text), status(text), ask_token(session), close_token(),
           confirm_cert(key, old, new, on_answer(bool)), notify(title, body),
           changed(session), finished(session, msg)
backend  - start(events, engine, host, port, user, cert_sha256, cert_pin)
           devolve um handle com write(text) e stop(force). O backend chama
           events.on_output(text) e events.on_exit(code), de qualquer thread.
loop     - post(fn, *args): executa fn na thread principal (thread-safe)
           call_later(seconds, fn, *args) -> handle; cancel(handle)
"""
import threading

from . import core

LOGOUT_TIMEOUT = 6     # s para o logout limpo antes de forcar
STOP_WATCHDOG = 15     # s ate liberar a interface mesmo sem confirmacao


class Session:
    def __init__(self, *, name, gateways, user, password, engine, persistent,
                 config, ui, backend, loop, probe=core.get_server_cert):
        self.name = name
        self.gws = list(gateways)
        self.user = user
        self.pw = password
        self.engine = engine
        self.persistent = persistent
        self.config = config
        self.ui = ui
        self.backend = backend
        self.loop = loop
        self.probe = probe

        self.idx = -1
        self.connected = False
        self.ever_connected = False
        self.otp_prompted = False
        self.auth_failed = False
        self.fail_msg = None
        self.stopping = False
        self.stop_msg = None
        self.done = False
        self.handle = None
        self.timer = None
        self._buf = ""

    # ------------------------------------------------------------ inicio --
    def start(self):
        self._probe(0)

    def _probe(self, start):
        self.timer = None
        if self.stopping:
            return
        self.ui.status("Procurando link online…")
        threading.Thread(target=self._probe_thread, args=(start,), daemon=True).start()

    def _probe_thread(self, start):
        for i in range(start, len(self.gws)):
            if self.stopping:
                return
            host, port = core.split_gw(self.gws[i])
            self.loop.post(self.ui.log, f"Link {i + 1}: testando {host}:{port}…")
            try:
                der = self.probe(host, port)
            except Exception as e:  # noqa: BLE001
                self.loop.post(self.ui.log, f"  offline ({e.__class__.__name__})")
                continue
            sha = core.cert_sha256(der)
            try:
                pin = core.cert_spki_pin(der)
            except (ValueError, IndexError):
                pin = None
            if self.engine == core.ENGINE_OPENCONNECT and pin is None:
                self.loop.post(self.ui.log, "  certificado ilegível para o OpenConnect")
                continue
            self.loop.post(self.ui.log, "  online")
            self.loop.post(self._gateway_found, i, host, port, sha, pin)
            return
        self.loop.post(self._no_gateway)

    def _no_gateway(self):
        if self.stopping:
            return
        if self.persistent and self.ever_connected:
            self.ui.status(f"Nenhum link online. Tentando de novo em {core.OFFLINE_RETRY}s…")
            self.timer = self.loop.call_later(core.OFFLINE_RETRY, self._probe, 0)
        else:
            self.stop(f"Nenhum link online para {self.name}.")

    def _gateway_found(self, idx, host, port, sha, pin):
        if self.stopping:
            return
        key = f"{host}:{port}"
        certs = self.config.certs
        state = core.check_pin(certs, key, sha)
        if state in ("new", "ok"):
            if state == "new":
                certs[key] = sha
                self.config.save()
                self.ui.log(f"Certificado de {key} registrado: {sha}")
            self._start_tunnel(idx, host, port, sha, pin)
            return

        def on_answer(trust):
            if self.stopping:
                return
            if trust:
                certs[key] = sha
                self.config.save()
                self._start_tunnel(idx, host, port, sha, pin)
            else:
                self.stop("Conexão cancelada (certificado alterado).")

        self.ui.confirm_cert(key, certs[key], sha, on_answer)

    def _start_tunnel(self, idx, host, port, sha, pin):
        self.idx = idx
        self.connected = self.otp_prompted = self.auth_failed = False
        self.pw_sent = False
        self.fail_msg = None
        self._buf = ""
        self.ui.log(f"Motor: {core.ENGINE_LABELS[self.engine]}")
        try:
            self.handle = self.backend.start(self, self.engine, host, port, self.user, sha, pin)
        except OSError as e:
            self.stop(f"Falha ao iniciar {core.ENGINE_LABELS[self.engine]}: {e}")
            return
        self.ui.status(f"Autenticando — {self.name} (link {idx + 1})…")
        self.ui.changed(self)

    # ------------------------------------------------ eventos do backend --
    def on_output(self, text):
        self.loop.post(self._output, text)

    def on_exit(self, code):
        self.loop.post(self._exit, code)

    def _output(self, text):
        self._buf += core.strip_ansi(text).replace("\r", "")
        *lines, self._buf = self._buf.split("\n")
        for line in lines:
            if line.strip():
                self._line(line)
        kind = core.classify_prompt(self._buf)
        if kind == "otp":
            self.otp_prompted = True
            self.ui.log(self._buf)
            self._buf = ""
            if not self.stopping:
                self.ui.ask_token(self)
        elif kind == "password":
            self._buf = ""
            if self.pw_sent:
                # o servidor pediu a senha de novo: ela foi recusada. Nunca
                # reenviar em loop (o FortiGate pode bloquear o usuario).
                self.ui.log("Password: (pedida de novo — senha recusada)")
                self.auth_failed = True
                self.fail_msg = core.PASSWORD_REJECTED
                self.stop(core.PASSWORD_REJECTED)
                return
            self.pw_sent = True
            self.ui.log("Password: ********")
            self._write(self.pw + "\n")
        elif kind == "cert":
            self.ui.log(self._buf + " no")
            self._buf = ""
            self.auth_failed = True
            self.fail_msg = "O certificado do gateway mudou durante a conexão. Tente de novo."
            self._write("no\n")

    def _line(self, line):
        self.ui.log(line)
        low = line.lower()
        if core.is_connected_line(line) and not self.connected:
            self.connected = self.ever_connected = True
            self.ui.close_token()
            extra = " · persistente" if self.persistent else ""
            self.ui.status(f"✅ Conectado — {self.name} (link {self.idx + 1}){extra}")
            self.ui.notify("VPN conectada", f"{self.name} pelo link {self.idx + 1}")
            self.ui.changed(self)
        elif core.is_auth_failure(line):
            self.auth_failed = True
        elif "error" in low and not self.connected and not self.stopping:
            self.ui.status(line.strip())

    def _write(self, text):
        if self.handle is not None:
            try:
                self.handle.write(text)
            except OSError as e:
                self.ui.log(f"Falha ao enviar ao cliente VPN: {e}")

    def send_token(self, code):
        if code and not self.stopping:
            self._write(code + "\n")
            self.ui.status("Token enviado, aguardando túnel…")

    def _exit(self, code):
        self.handle = None
        self.ui.close_token()
        if self.done:
            return
        if self.stopping:
            self._finish(self.stop_msg or "Desconectado")
            return
        was_up = self.connected
        self.connected = False
        self.ui.changed(self)
        action = core.decide_after_exit(
            was_up=was_up, persistent=self.persistent, ever_connected=self.ever_connected,
            auth_failed=self.auth_failed, otp_prompted=self.otp_prompted,
            more_links=self.idx + 1 < len(self.gws))
        if action[0] == "reconnect":
            self.ui.log("Túnel caiu. Reconectando…")
            self.ui.notify("VPN caiu", f"{self.name}: reconectando…")
            self.ui.status(f"Túnel caiu. Reconectando em {action[1]}s…")
            self.timer = self.loop.call_later(action[1], self._probe, 0)
        elif action[0] == "next_link":
            self.ui.log(f"Link {self.idx + 1} falhou antes da autenticação; tentando o próximo.")
            self._probe(self.idx + 1)
        elif action[0] == "retry":
            self.ui.status(f"Nenhum link funcionou. Tentando de novo em {action[1]}s…")
            self.timer = self.loop.call_later(action[1], self._probe, 0)
        else:
            reason = action[1]
            if reason == "dropped":
                self.ui.notify("VPN caiu", self.name)
            msg = {
                "dropped": "Conexão caiu.",
                "auth": self.fail_msg
                or "Autenticação recusada: confira usuário, senha ou token.",
                "after_otp": f"Conexão falhou após o token (código {code}). Veja o log.",
            }.get(reason, f"Conexão encerrada (código {code}). Veja o log.")
            self.stop(msg)

    # --------------------------------------------------------- encerrar --
    def stop(self, msg):
        """Conectado: logout limpo e, se demorar, encerra. Senao: encerra ja."""
        if self.done:
            return
        if self.stopping:
            self.stop_msg = self.stop_msg or msg
            return
        self.stopping = True
        self.stop_msg = msg
        if self.timer is not None:
            self.loop.cancel(self.timer)
            self.timer = None
        self.ui.close_token()
        if self.handle is None:
            self._finish(msg)
            return
        if self.connected:
            self.ui.status("Desconectando…")
            self.handle.stop(force=False)
            self.loop.call_later(LOGOUT_TIMEOUT, self._force_stop)
        else:
            self.ui.status("Cancelando…")
            self.handle.stop(force=True)
        self.loop.call_later(STOP_WATCHDOG, self._watchdog)
        self.ui.changed(self)

    def _force_stop(self):
        if not self.done and self.handle is not None:
            self.handle.stop(force=True)

    def _watchdog(self):
        if not self.done:
            self.ui.log("O cliente VPN não confirmou o encerramento a tempo.")
            self._finish("Encerramento não confirmado. Se a rede estiver estranha, "
                         "desconecte e reconecte o Wi-Fi/cabo.")

    def _finish(self, msg):
        if self.done:
            return
        self.done = True
        self.connected = False
        self.ui.finished(self, msg)
