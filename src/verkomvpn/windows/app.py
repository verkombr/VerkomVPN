"""Interface do VerkomVPN para Windows (Qt / PySide6)."""
import getpass
import os
import sys
import threading

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox,
                               QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMainWindow, QMenu,
                               QMessageBox, QPlainTextEdit, QPushButton, QSystemTrayIcon,
                               QToolButton, QVBoxLayout, QWidget)

from .. import APP_NAME, __version__, core, updates
from ..session import Session
from . import autostart, paths
from .client import ServiceBackend
from .secrets import Passwords

ENGINE = core.ENGINE_OPENCONNECT   # no Windows so existe o OpenConnect


class QtLoop(QObject):
    """post/call_later/cancel para a Session, sempre na thread da interface."""

    _posted = Signal(object, object)

    def __init__(self):
        super().__init__()
        self._posted.connect(self._run)

    def _run(self, fn, args):
        fn(*args)

    def post(self, fn, *args):
        self._posted.emit(fn, args)

    def call_later(self, seconds, fn, *args):
        t = QTimer(self)
        t.setSingleShot(True)
        t.timeout.connect(lambda: (t.deleteLater(), fn(*args)))
        t.start(int(seconds * 1000))
        return t

    def cancel(self, timer):
        timer.stop()
        timer.deleteLater()


# ----------------------------------------------------------- dialogos ------
class ProfileDialog(QDialog):
    def __init__(self, parent, name, profile, password, existing):
        super().__init__(parent)
        self.setWindowTitle("Editar conexão" if name else "Nova conexão")
        self.setMinimumWidth(440)
        self.original = name
        self.existing = existing
        form = QFormLayout()
        self.name_e = QLineEdit(name or "")
        self.user_e = QLineEdit(profile.get("user", ""))
        self.pw_e = QLineEdit(password or "")
        self.pw_e.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw_e.setPlaceholderText("em branco: perguntar ao conectar")
        self.gw_e = QPlainTextEdit("\n".join(profile.get("gateways", [])))
        self.gw_e.setPlaceholderText("vpn1.cliente.com.br:4443\nvpn2.cliente.com.br:4443")
        self.persist = QCheckBox("Conexão persistente (reconectar se cair)")
        self.persist.setChecked(bool(profile.get("persistent")))
        form.addRow("Nome do cliente", self.name_e)
        form.addRow("Usuário", self.user_e)
        form.addRow("Senha", self.pw_e)
        form.addRow(QLabel("Gateways — um por linha (host:porta), na ordem em que "
                           "devem ser tentados"))
        form.addRow(self.gw_e)
        form.addRow(self.persist)
        self.err = QLabel()
        self.err.setStyleSheet("color: #c01c28")
        self.err.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.err)
        lay.addWidget(buttons)

    def _validate(self):
        name = self.name_e.text().strip()
        user = self.user_e.text().strip()
        gws = core.parse_gateway_list(self.gw_e.toPlainText())
        bad = [g for g in gws if not core.valid_gw(g)]
        if not name:
            return self.err.setText("Informe o nome.")
        if name != self.original and name in self.existing:
            return self.err.setText("Já existe uma conexão com esse nome.")
        if not gws:
            return self.err.setText("Informe pelo menos um gateway.")
        if bad:
            return self.err.setText("Gateway inválido: " + ", ".join(bad))
        if user and not core.USER_RE.match(user):
            return self.err.setText("Usuário inválido.")
        self.result_name = name
        self.result_profile = {"gateways": gws, "user": user,
                               "persistent": self.persist.isChecked()}
        self.result_password = self.pw_e.text()
        self.accept()


class TokenDialog(QDialog):
    def __init__(self, parent, session):
        super().__init__(parent)
        self.session = session
        self.sent = False
        self.setWindowTitle("Token")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.code = QLineEdit()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Enviar")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self._send)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"{session.name}\nInsira o token:"))
        lay.addWidget(self.code)
        lay.addWidget(buttons)
        self.finished.connect(self._closed)

    def _send(self):
        code = self.code.text().strip()
        if code:
            self.sent = True
            self.session.send_token(code)
            self.accept()

    def _closed(self, _result):
        if not self.sent and not self.session.done and not self.session.connected:
            self.session.stop("Cancelado.")


# ------------------------------------------------------------- janela ------
class MainWindow(QMainWindow):
    def __init__(self, app, start_hidden=False):
        super().__init__()
        self.app = app
        self.config = core.Config().load()
        self.cfg = self.config.data
        # escolha feita no instalador vale enquanto o usuario nao mudar no menu
        self.cfg.setdefault("check_updates", machine_check_updates())
        self.pwds = Passwords()
        self.loop = QtLoop()
        self.backend = ServiceBackend()
        self.sess = None
        self.token_dlg = None
        self.quit_after = False
        self.tray_hint_shown = False
        self.update_info = None
        self.hidden_for = None

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(paths.icon("verkomvpn.png")))
        self.resize(500, 680)
        self.icons = {k: QIcon(paths.icon(f"verkomvpn-{k}.png")) for k in ("off", "busy", "on")}
        self._build_ui()
        self._build_tray()
        self.reload_list(self.cfg.get("last"))
        if not start_hidden or not self.tray.isVisible():
            self.show()

    # -------------------------------------------------------------- UI --
    def _build_ui(self):
        central = QWidget()
        lay = QVBoxLayout(central)
        bar = QHBoxLayout()
        self.edit_buttons = []
        for text, tip, slot in (("＋", "Nova conexão", lambda: self.edit_profile(None)),
                                ("✎", "Editar conexão", self.edit_selected),
                                ("🗑", "Excluir conexão", self.delete_selected),
                                ("📂", "Importar backup do FortiClient", self.import_backup)):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.clicked.connect(slot)
            bar.addWidget(b)
            self.edit_buttons.append(b)
        bar.addStretch(1)
        menu_btn = QToolButton()
        menu_btn.setText("☰")
        menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(menu_btn)
        self.autostart_act = QAction("Iniciar com o Windows", menu, checkable=True)
        try:
            self.autostart_act.setChecked(autostart.enabled())
        except OSError:
            pass
        self.autostart_act.toggled.connect(self._toggle_autostart)
        menu.addAction(self.autostart_act)
        for text, key in (("Esconder a janela ao conectar", "hide_on_connect"),
                          ("Verificar atualizações automaticamente", "check_updates")):
            act = QAction(text, menu, checkable=True)
            act.setChecked(bool(self.cfg.get(key, True)))
            act.toggled.connect(lambda on, key=key: self._set_pref(key, on))
            menu.addAction(act)
        menu.addAction("Verificar atualizações agora", lambda: self.check_updates(manual=True))
        menu.addAction("Copiar diagnóstico", self.copy_diagnostics)
        menu.addSeparator()
        menu.addAction(f"Sobre o {APP_NAME}", self._about)
        menu_btn.setMenu(menu)
        bar.addWidget(menu_btn)
        lay.addLayout(bar)

        self.update_bar = QFrame()
        self.update_bar.setFrameShape(QFrame.Shape.StyledPanel)
        ub = QHBoxLayout(self.update_bar)
        self.update_label = QLabel()
        self.update_label.setWordWrap(True)
        self.update_btn = QPushButton("Atualizar")
        self.update_btn.clicked.connect(self.start_update)
        later = QPushButton("Depois")
        later.clicked.connect(lambda: self.update_bar.setVisible(False))
        ub.addWidget(self.update_label, 1)
        ub.addWidget(self.update_btn)
        ub.addWidget(later)
        self.update_bar.setVisible(False)
        lay.addWidget(self.update_bar)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar cliente…")
        self.search.textChanged.connect(self._filter)
        lay.addWidget(self.search)

        self.listw = QListWidget()
        self.listw.currentItemChanged.connect(self._on_select)
        self.listw.itemDoubleClicked.connect(lambda _i: self.on_connect_clicked())
        lay.addWidget(self.listw, 1)

        form = QFormLayout()
        self.user_e = QLineEdit()
        self.pw_e = QLineEdit()
        self.pw_e.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw_e.returnPressed.connect(self.on_connect_clicked)
        form.addRow("Usuário", self.user_e)
        form.addRow("Senha", self.pw_e)
        self.remember = QCheckBox("Salvar senha nesta conexão")
        self.remember.setChecked(True)
        self.persist = QCheckBox("Conexão persistente (reconectar se cair)")
        form.addRow(self.remember)
        form.addRow(self.persist)
        lay.addLayout(form)

        self.btn = QPushButton("Conectar")
        self.btn.clicked.connect(self.on_connect_clicked)
        lay.addWidget(self.btn)

        self.status_l = QLabel("Desconectado")
        self.status_l.setWordWrap(True)
        lay.addWidget(self.status_l)

        self.log_btn = QToolButton()
        self.log_btn.setText("Log ▸")
        self.log_btn.setCheckable(True)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(2000)
        self.log_view.setVisible(False)
        self.log_btn.toggled.connect(lambda on: (self.log_view.setVisible(on),
                                                 self.log_btn.setText("Log ▾" if on else "Log ▸")))
        lay.addWidget(self.log_btn)
        lay.addWidget(self.log_view)
        self.setCentralWidget(central)

    def _build_tray(self):
        self.tray = QSystemTrayIcon(self.icons["off"], self)
        self.tray.setToolTip(APP_NAME)
        self.tray_menu = QMenu()
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self._tray_activated)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
        self.update_tray()

    # -------------------------------------------------------- conexoes --
    def profiles(self):
        return self.config.profiles

    def reload_list(self, select=None):
        self.listw.clear()
        for name in sorted(self.profiles(), key=str.lower):
            p = self.profiles()[name]
            tags = []
            if len(p["gateways"]) > 1:
                tags.append(f"{len(p['gateways'])} links")
            if p.get("persistent"):
                tags.append("persistente")
            item = QListWidgetItem(name + (f"   ·  {' · '.join(tags)}" if tags else ""))
            item.setData(Qt.ItemDataRole.UserRole, name)
            self.listw.addItem(item)
            if name == select:
                self.listw.setCurrentItem(item)
        self._filter(self.search.text())
        if not self.profiles():
            self.set_status("Nenhuma conexão. Use ＋ para criar ou 📂 para importar o "
                            "backup do FortiClient.")
        self.update_tray()

    def _filter(self, text):
        q = text.strip().lower()
        for i in range(self.listw.count()):
            item = self.listw.item(i)
            item.setHidden(bool(q) and q not in item.data(Qt.ItemDataRole.UserRole).lower())

    def selected_name(self):
        item = self.listw.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _on_select(self, item, _prev):
        if item is None:
            return
        name = item.data(Qt.ItemDataRole.UserRole)
        p = self.profiles()[name]
        self.user_e.setText(p.get("user", ""))
        self.pw_e.setText(self.pwds.get(name) or "")
        self.persist.setChecked(bool(p.get("persistent")))
        n = len(p["gateways"])
        self.set_status(f"{name}: {n} link{'s' if n > 1 else ''}")

    def edit_selected(self):
        name = self.selected_name()
        if name is None:
            return self.set_status("Selecione a conexão que quer editar.")
        self.edit_profile(name)

    def edit_profile(self, name):
        profile = self.profiles().get(name, {"gateways": [], "user": ""})
        dlg = ProfileDialog(self, name, profile, self.pwds.get(name) if name else "",
                            self.profiles())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        new = dlg.result_name
        if name and name != new:
            self.pwds.clear(name)
            self.profiles().pop(name, None)
            if self.cfg.get("last") == name:
                self.cfg["last"] = new
        self.profiles()[new] = dlg.result_profile
        self.pwds.set(new, dlg.result_password)
        self.config.save()
        self.reload_list(new)

    def delete_selected(self):
        name = self.selected_name()
        if name is None:
            return self.set_status("Selecione a conexão que quer excluir.")
        if QMessageBox.question(self, APP_NAME, f"Excluir a conexão “{name}”?") \
                != QMessageBox.StandardButton.Yes:
            return
        self.pwds.clear(name)
        self.profiles().pop(name, None)
        if self.cfg.get("last") == name:
            self.cfg.pop("last")
        self.config.save()
        self.reload_list()

    def import_backup(self):
        path, _ = QFileDialog.getOpenFileName(self, "Importar backup do FortiClient",
                                              "", "Backup do FortiClient (*.conf *.xml);;Todos (*)")
        if not path:
            return
        try:
            imported = core.parse_forticlient_backup(path)
        except (OSError, core.ET.ParseError) as e:
            return self.set_status(f"Erro lendo o backup: {e}")
        new = core.merge_profiles(self.profiles(), imported)
        self.config.save()
        self.reload_list(self.cfg.get("last"))
        self.set_status(f"{len(new)} conexões novas importadas "
                        f"({len(imported) - len(new)} já existiam e não foram alteradas).")

    # ----------------------------------------------------------- sessao --
    def on_connect_clicked(self):
        if self.sess is not None:
            self.sess.stop("Desconectado")
            return
        name = self.selected_name()
        if name is None:
            return self.set_status("Selecione um cliente.")
        user = self.user_e.text().strip()
        pw = self.pw_e.text()
        if not user or not pw:
            return self.set_status("Informe usuário e senha.")
        if not core.USER_RE.match(user):
            return self.set_status("Usuário inválido.")
        p = self.profiles()[name]
        p["user"] = user
        p["persistent"] = self.persist.isChecked()
        self.cfg["last"] = name
        if self.remember.isChecked():
            self.pwds.set(name, pw)
        self.config.save()
        self.log_view.clear()
        self.sess = Session(name=name, gateways=p["gateways"], user=user, password=pw,
                            engine=ENGINE, persistent=p["persistent"], config=self.config,
                            ui=self, backend=self.backend, loop=self.loop)
        self.set_busy(True)
        self.sess.start()

    def connect_profile(self, name):
        if self.sess is not None or name not in self.profiles():
            return
        self.search.clear()
        for i in range(self.listw.count()):
            if self.listw.item(i).data(Qt.ItemDataRole.UserRole) == name:
                self.listw.setCurrentRow(i)
                break
        if not self.pw_e.text():
            self.show_window()
            self.set_status(f"{name}: informe a senha e clique em Conectar.")
            self.pw_e.setFocus()
            return
        self.on_connect_clicked()

    def set_busy(self, busy):
        for w in (self.listw, self.search, self.user_e, self.pw_e, self.remember,
                  self.persist, *self.edit_buttons):
            w.setEnabled(not busy)
        self.btn.setText("Desconectar" if busy else "Conectar")
        self.update_tray()

    # --- interface exigida pela Session
    def log(self, text):
        self.log_view.appendPlainText(text.rstrip("\n"))

    def status(self, text):
        self.set_status(text)

    def set_status(self, text):
        self.status_l.setText(text)
        self.update_tray()

    def ask_token(self, session):
        self.close_token()
        self.token_dlg = TokenDialog(self, session)
        self.notify(APP_NAME, f"{session.name}: insira o token")
        self.show_window()
        self.token_dlg.show()
        self.token_dlg.raise_()
        self.token_dlg.activateWindow()
        self.status("Aguardando token…")

    def close_token(self):
        dlg, self.token_dlg = self.token_dlg, None
        if dlg is not None:
            dlg.sent = True          # fechar por aqui nao e "cancelar"
            dlg.close()

    def confirm_cert(self, key, old, new, on_answer):
        self.show_window()
        box = QMessageBox(QMessageBox.Icon.Warning, APP_NAME, f"O certificado de {key} mudou",
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        box.setInformativeText("Isso acontece quando o certificado do FortiGate é renovado, "
                               "mas também pode indicar interceptação.")
        box.setDetailedText(f"Anterior: {old}\nAtual:    {new}")
        yes = box.button(QMessageBox.StandardButton.Yes)
        yes.setText("Confiar e conectar")
        box.button(QMessageBox.StandardButton.No).setText("Cancelar")
        box.setDefaultButton(QMessageBox.StandardButton.No)
        box.exec()
        on_answer(box.clickedButton() is yes)

    def notify(self, title, body):
        if self.tray.isVisible():
            self.tray.showMessage(title, body, self.icons["on"], 4000)

    def changed(self, session):
        if (session.connected and self.hidden_for is not session
                and self.cfg.get("hide_on_connect", True) and self.tray.isVisible()):
            self.hidden_for = session
            self.hide()
        self.update_tray()

    def finished(self, session, msg):
        if session is self.sess:
            self.sess = None
            self.set_busy(False)
            self.set_status(msg)
        if self.quit_after:
            self.app.quit()

    # ------------------------------------------------------------ bandeja --
    def update_tray(self):
        if not hasattr(self, "tray"):
            return
        s = self.sess
        state = "on" if s and s.connected else ("busy" if s else "off")
        self.tray.setIcon(self.icons[state])
        text = self.status_l.text()
        self.tray.setToolTip(f"{APP_NAME}\n{text}"[:120])
        m = self.tray_menu
        m.clear()
        m.addAction(f"Abrir {APP_NAME}", self.show_window)
        st = m.addAction(text[:70])
        st.setEnabled(False)
        m.addSeparator()
        if s is not None:
            m.addAction("Desconectar", lambda: self.sess and self.sess.stop("Desconectado"))
        else:
            last = self.cfg.get("last")
            if last in self.profiles():
                m.addAction(f"Conectar: {last[:50]}", lambda: self.connect_profile(last))
            names = sorted(self.profiles(), key=str.lower)
            if names:
                sub = m.addMenu("Conectar a…")
                for n in names:
                    sub.addAction(n[:60], lambda n=n: self.connect_profile(n))
        if self.update_info is not None:
            m.addAction(f"Atualizar para a versão {self.update_info.version}",
                        lambda: (self.show_window(), self.start_update()))
        m.addSeparator()
        m.addAction("Sair", self.confirm_quit)

    def _tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.isVisible() and self.isActiveWindow():
                self.hide()
            else:
                self.show_window()

    def show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event):
        if self.tray.isVisible():
            event.ignore()
            self.hide()
            if not self.tray_hint_shown:
                self.tray_hint_shown = True
                self.tray.showMessage(APP_NAME, "Continua rodando aqui na bandeja.",
                                      self.icons["off"], 3000)
            return
        event.ignore()
        self.confirm_quit()

    def confirm_quit(self):
        if self.sess is None:
            self.app.quit()
            return
        self.show_window()
        if QMessageBox.question(self, APP_NAME, "Sair vai desconectar a VPN. Continuar?") \
                == QMessageBox.StandardButton.Yes:
            self.quit_after = True
            self.sess.stop("Desconectado")

    # -------------------------------------------------------- atualizacao --
    def _set_pref(self, key, on):
        self.cfg[key] = bool(on)
        self.config.save()

    def check_updates(self, manual=False):
        if not manual and not self.cfg.get("check_updates", True):
            return
        if manual:
            self.set_status("Verificando atualizações…")

        def work():
            try:
                self.loop.post(self._update_checked, updates.check(), None, manual)
            except updates.UpdateError as e:
                self.loop.post(self._update_checked, None, str(e), manual)

        threading.Thread(target=work, daemon=True).start()

    def _update_checked(self, info, error, manual):
        if error:
            if manual:
                self.set_status(f"Não foi possível verificar: {error}")
            return
        if info is None:
            if manual:
                self.set_status(f"Você já está na versão mais recente ({__version__}).")
            return
        first = self.update_info is None
        self.update_info = info
        self.update_label.setText(f"Nova versão {info.version} disponível "
                                  f"(você tem a {__version__}).")
        self.update_bar.setVisible(True)
        self.update_tray()
        if first or manual:
            self.notify(APP_NAME, f"Nova versão {info.version} disponível.")

    def start_update(self):
        info = self.update_info
        if info is None:
            return
        if self.sess is not None:
            return self.set_status("Desconecte a VPN antes de atualizar.")
        if not getattr(sys, "frozen", False):
            QDesktopServices.openUrl(QUrl(info.page))   # rodando do codigo-fonte
            return
        self.update_btn.setEnabled(False)
        self.set_status(f"Baixando a versão {info.version}…")
        dest = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
                            "VerkomVPN", "updates")

        def work():
            try:
                path = updates.download_verified(info, updates.ASSET_WINDOWS, dest)
            except updates.UpdateError as e:
                self.loop.post(self._update_failed, str(e))
                return
            self.loop.post(self._run_installer, path)

        threading.Thread(target=work, daemon=True).start()

    def _update_failed(self, msg):
        self.update_btn.setEnabled(True)
        self.set_status(f"Atualização não concluída: {msg}")

    def _run_installer(self, path):
        self.set_status("Abrindo o instalador (o Windows vai pedir permissão)…")
        try:
            # o instalador pede elevacao, fecha o app, atualiza e reabre o app
            os.startfile(path, "open", "/SILENT /SUPPRESSMSGBOXES /NORESTART")
        except OSError as e:
            return self._update_failed(f"não foi possível abrir o instalador: {e}")
        QTimer.singleShot(1500, self.app.quit)

    # ------------------------------------------------------------- extras --
    def _toggle_autostart(self, on):
        try:
            autostart.set_enabled(on)
        except OSError as e:
            self.set_status(f"Não foi possível alterar o início automático: {e}")

    def copy_diagnostics(self):
        from .. import diagnostics
        service_log = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"),
                                   "VerkomVPN", "service.log")
        text = diagnostics.build(
            self.log_view.toPlainText(), self.profiles(),
            extra_logs=[("Serviço (service.log)", diagnostics.tail(service_log))],
            settings={"Iniciar com o Windows": autostart.enabled(),
                      "Esconder ao conectar": self.cfg.get("hide_on_connect", True)})
        QApplication.clipboard().setText(text)
        self.set_status("Diagnóstico copiado (sem endereços, usuários ou senhas). "
                        "Cole no chamado ou na issue do GitHub.")

    def _about(self):
        QMessageBox.about(self, APP_NAME, f"<b>{APP_NAME} {__version__}</b><br>"
                          "Cliente SSL-VPN FortiGate com failover e 2FA.<br>"
                          "Motor: OpenConnect. Licença Apache-2.0.")


def machine_check_updates():
    """Valor marcado no instalador (HKLM\\SOFTWARE\\VerkomVPN\\CheckUpdates)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\VerkomVPN") as k:
            return bool(winreg.QueryValueEx(k, "CheckUpdates")[0])
    except (ImportError, OSError):
        return True


# --------------------------------------------------------------- main ------
def _single_instance_name():
    return f"VerkomVPN-{getpass.getuser()}"


def selftest():
    """Usado pelo CI: monta a janela sem tela e confere os pedacos principais."""
    import tempfile
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["APPDATA"] = tempfile.mkdtemp()
    app = QApplication([sys.argv[0]])
    w = MainWindow(app, start_hidden=True)
    w.profiles()["Teste"] = {"gateways": ["vpn.exemplo.com:4443"], "user": "joao"}
    w.reload_list("Teste")
    assert w.selected_name() == "Teste"
    w.update_tray()
    assert any(a.text().startswith("Conectar") for a in w.tray_menu.actions())
    for name in ("verkomvpn.png", "verkomvpn-off.png", "verkomvpn-busy.png", "verkomvpn-on.png"):
        assert os.path.isfile(paths.icon(name)), paths.icon(name)
    w.log("conectando a vpn.exemplo.com:4443 como joao")
    w.copy_diagnostics()
    diag = QApplication.clipboard().text()
    assert "VerkomVPN" in diag and "vpn.exemplo.com" not in diag and "joao" not in diag, diag
    print("selftest ok: janela, lista, bandeja e diagnóstico")
    return 0


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    if "--selftest" in argv:
        return selftest()
    if "--version" in argv:
        print(f"{APP_NAME} {__version__}")
        return 0
    hidden = "--hidden" in argv
    app = QApplication([a for a in argv if a != "--hidden"])
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    # uma instancia por usuario: a segunda so mostra a janela da primeira
    sock = QLocalSocket()
    sock.connectToServer(_single_instance_name())
    if sock.waitForConnected(300):
        sock.write(b"show")
        sock.waitForBytesWritten(300)
        return 0
    QLocalServer.removeServer(_single_instance_name())
    server = QLocalServer()
    server.listen(_single_instance_name())

    win = MainWindow(app, start_hidden=hidden)
    server.newConnection.connect(lambda: (server.nextPendingConnection(), win.show_window()))
    QTimer.singleShot(5000, win.check_updates)
    periodic = QTimer(win)
    periodic.timeout.connect(win.check_updates)
    periodic.start(updates.CHECK_INTERVAL * 1000)
    return app.exec()
