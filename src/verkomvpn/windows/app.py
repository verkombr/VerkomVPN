"""Interface do VerkomVPN para Windows (Qt / PySide6)."""
import getpass
import os
import sys
import threading

from PySide6.QtCore import QObject, QRect, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QAction, QActionGroup, QColor, QDesktopServices, QFont, QFontMetrics, QIcon,
                           QPainter, QPalette, QPixmap)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox,
                               QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMainWindow, QMenu,
                               QMessageBox, QPlainTextEdit, QPushButton, QSystemTrayIcon,
                               QSpinBox, QStyle, QStyledItemDelegate, QToolButton,
                               QVBoxLayout, QWidget)

from .. import APP_NAME, __version__, core, theme, updates
from ..session import Session
from . import autostart, paths
from .client import ServiceBackend
from .secrets import PasswordError, Passwords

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
class LinksEditor(QWidget):
    """Lista de links (servidor + porta), na ordem em que sao tentados."""

    MAX = 10

    def __init__(self, gateways):
        super().__init__()
        self.setObjectName("linksBox")
        self.rows = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)
        self.box = QVBoxLayout()
        self.box.setSpacing(6)
        outer.addLayout(self.box)
        self.add_btn = QPushButton("＋ Adicionar link de reserva")
        self.add_btn.setObjectName("small")
        self.add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_btn.clicked.connect(lambda: self.add_row("", core.DEFAULT_PORT, focus=True))
        outer.addWidget(self.add_btn, 0, Qt.AlignmentFlag.AlignLeft)
        for host, port in core.gateway_rows(gateways) or [("", core.DEFAULT_PORT)]:
            self.add_row(host, port)

    def add_row(self, host, port, focus=False):
        if len(self.rows) >= self.MAX:
            return
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        badge = QLabel()
        badge.setObjectName("linkBadge")
        host_e = QLineEdit(host)
        host_e.setPlaceholderText("vpn.cliente.com.br ou 203.0.113.10")
        port_s = QSpinBox()
        port_s.setRange(1, 65535)
        port_s.setValue(int(port or core.DEFAULT_PORT))
        port_s.setFixedWidth(78)
        port_s.setToolTip("Porta")
        port_s.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        up, down, rm = (QToolButton() for _ in range(3))
        for b, text, tip in ((up, "↑", "Tentar antes"), (down, "↓", "Tentar depois"),
                             (rm, "✕", "Remover este link")):
            b.setObjectName("icon")
            b.setText(text)
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        for x in (badge, host_e):
            h.addWidget(x)
        h.setStretch(1, 1)
        sep = QLabel(":")
        sep.setObjectName("muted")
        for x in (sep, port_s, up, down, rm):
            h.addWidget(x)
        row = {"w": w, "badge": badge, "host": host_e, "port": port_s}
        # colar "host:porta" ou uma URL inteira no campo do servidor separa a porta
        host_e.editingFinished.connect(lambda r=row: self._split_pasted(r))
        up.clicked.connect(lambda _=False, r=row: self._move(r, -1))
        down.clicked.connect(lambda _=False, r=row: self._move(r, +1))
        rm.clicked.connect(lambda _=False, r=row: self._remove(r))
        row.update(up=up, down=down, rm=rm)
        self.rows.append(row)
        self.box.addWidget(w)
        self._refresh()
        if focus:
            host_e.setFocus()

    def _split_pasted(self, row):
        host, port = core.parse_host_input(row["host"].text())
        if host != row["host"].text():
            row["host"].setText(host)
        if port:
            row["port"].setValue(port)

    def _move(self, row, delta):
        i = self.rows.index(row)
        j = i + delta
        if not 0 <= j < len(self.rows):
            return
        self.rows[i], self.rows[j] = self.rows[j], self.rows[i]
        self.box.removeWidget(row["w"])
        self.box.insertWidget(j, row["w"])
        self._refresh()

    def _remove(self, row):
        if len(self.rows) == 1:
            row["host"].clear()
            row["port"].setValue(core.DEFAULT_PORT)
            return
        self.rows.remove(row)
        self.box.removeWidget(row["w"])
        row["w"].deleteLater()
        self._refresh()

    def _refresh(self):
        n = len(self.rows)
        for i, r in enumerate(self.rows):
            r["badge"].setText("Principal" if i == 0 else f"Reserva {i}")
            r["up"].setEnabled(i > 0)
            r["down"].setEnabled(i < n - 1)
        self.add_btn.setEnabled(n < self.MAX)

    def values(self):
        for r in self.rows:
            self._split_pasted(r)
        return [(r["host"].text(), r["port"].value()) for r in self.rows]


class ProfileDialog(QDialog):
    def __init__(self, parent, name, profile, password, existing):
        super().__init__(parent)
        self.setWindowTitle("Editar conexão" if name else "Nova conexão")
        self.setMinimumWidth(520)
        self.original = name
        self.existing = existing
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 14)
        lay.setSpacing(12)

        card1 = QFrame()
        card1.setObjectName("card")
        f = QFormLayout(card1)
        f.setContentsMargins(14, 14, 14, 14)
        f.setHorizontalSpacing(12)
        f.setVerticalSpacing(8)
        f.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.name_e = QLineEdit(name or "")
        self.name_e.setPlaceholderText("ex.: Prefeitura de Exemplo")
        self.user_e = QLineEdit(profile.get("user", ""))
        self.user_e.setPlaceholderText("usuário da VPN")
        self.pw_e = QLineEdit(password or "")
        self.pw_e.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw_e.setPlaceholderText("em branco: perguntar ao conectar")
        show = QAction(eye_icon(), "Mostrar senha", self.pw_e)
        show.setCheckable(True)
        show.toggled.connect(lambda on: self.pw_e.setEchoMode(
            QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password))
        self.pw_e.addAction(show, QLineEdit.ActionPosition.TrailingPosition)
        f.addRow("Nome", self.name_e)
        f.addRow("Usuário", self.user_e)
        f.addRow("Senha", self.pw_e)
        lay.addWidget(card1)

        card2 = QFrame()
        card2.setObjectName("card")
        v = QVBoxLayout(card2)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(8)
        t = QLabel("Links (servidores)")
        t.setObjectName("section")
        v.addWidget(t)
        hint = QLabel("O app tenta um link por vez, de cima para baixo, e usa o primeiro "
                      "que responder. A senha só é enviada ao link que respondeu.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        v.addWidget(hint)
        self.links = LinksEditor(profile.get("gateways", []))
        v.addWidget(self.links)
        self.persist = QCheckBox("Reconectar se a conexão cair (persistente)")
        self.persist.setChecked(bool(profile.get("persistent")))
        v.addWidget(self.persist)
        lay.addWidget(card2)

        self.err = QLabel()
        self.err.setObjectName("error")
        self.err.setWordWrap(True)
        lay.addWidget(self.err)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Salvar")
        buttons.button(QDialogButtonBox.StandardButton.Save).setObjectName("primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _validate(self):
        name = self.name_e.text().strip()
        user = self.user_e.text().strip()
        if not name:
            return self.err.setText("Informe o nome.")
        if name != self.original and name in self.existing:
            return self.err.setText("Já existe uma conexão com esse nome.")
        gws, error = core.validate_gateway_rows(self.links.values())
        if error:
            return self.err.setText(error)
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


# ------------------------------------------------------------- visual ------
SUBTITLE_ROLE = Qt.ItemDataRole.UserRole + 1
C = dict(theme.LIGHT)          # cores do tema em uso (o delegate e o icone leem daqui)

STYLE = """
QWidget { font-family: "Segoe UI"; font-size: 10pt; color: %(text)s; }
#root, QDialog { background: %(bg)s; }
#title { font-size: 15pt; font-weight: 600; }
#section { font-size: 11pt; font-weight: 600; }
#hint { color: %(muted)s; padding: 24px; }
#status, #muted { color: %(muted)s; }
#error { color: %(error)s; }
#card { background: %(card)s; border: 1px solid %(border)s; border-radius: 12px; }
#pill { border-radius: 11px; padding: 3px 10px; font-weight: 600; font-size: 9pt; }
#pill[state="off"]  { background: %(pill_off_bg)s; color: %(pill_off_fg)s; }
#pill[state="busy"] { background: %(pill_busy_bg)s; color: %(pill_busy_fg)s; }
#pill[state="on"]   { background: %(pill_on_bg)s; color: %(pill_on_fg)s; }
QLineEdit, QPlainTextEdit, QSpinBox { background: %(input_bg)s; border: 1px solid %(input_border)s;
        border-radius: 8px; padding: 6px 8px; selection-background-color: %(selection_text_bg)s;
        selection-color: %(text)s; }
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus { border: 1px solid %(brand)s; }
QLineEdit:disabled, QSpinBox:disabled { background: %(input_disabled)s; color: %(faint)s; }
QSpinBox::up-button, QSpinBox::down-button { width: 0; border: none; }
#log { font-family: Consolas, "Cascadia Mono", monospace; font-size: 9pt; background: %(log_bg)s; }
#profiles, QScrollArea, #linksBox { background: transparent; border: none; outline: none; }
QPushButton { border-radius: 8px; padding: 6px 14px; border: 1px solid %(input_border)s;
              background: %(card)s; }
QPushButton:hover { background: %(hover)s; }
QPushButton:disabled { color: %(faint)s; background: %(input_disabled)s; border-color: %(border)s; }
#primary { background: %(brand)s; color: white; border: none; font-weight: 600; font-size: 11pt; }
#primary:hover { background: %(brand_hover)s; }
#primary[danger="true"] { background: %(stop_bg)s; }
#primary[danger="true"]:hover { background: %(stop_hover)s; }
#small, #smallDanger { padding: 3px 10px; font-size: 9pt; }
#smallDanger:hover { color: %(danger_fg)s; border-color: %(danger_border)s; background: %(danger_bg)s; }
#icon { padding: 4px 8px; min-width: 14px; border-radius: 6px; border: 1px solid transparent;
        background: transparent; color: %(muted)s; }
#icon:hover { background: %(hover)s; border-color: %(border)s; color: %(text)s; }
#icon:disabled { color: %(border)s; background: transparent; border-color: transparent; }
#linkBadge { color: %(muted)s; font-size: 9pt; min-width: 54px; }
#flat { border: none; background: transparent; }
#menuBtn { border: none; font-size: 14pt; padding: 2px 8px; border-radius: 8px; background: transparent; }
#menuBtn:hover { background: %(hover)s; }
#menuBtn::menu-indicator { image: none; width: 0; }
#logBtn { border: none; color: %(muted)s; padding: 2px 0; background: transparent; }
#logBtn:hover { color: %(text)s; }
#updateBar { background: %(info_bg)s; border: 1px solid %(info_border)s; border-radius: 10px; }
QCheckBox { spacing: 6px; }
QCheckBox::indicator { width: 16px; height: 16px; }
QMenu { background: %(card)s; border: 1px solid %(border)s; padding: 4px; }
QMenu::item { padding: 6px 22px 6px 22px; border-radius: 6px; }
QMenu::item:selected { background: %(selected_bg)s; color: %(text)s; }
QMenu::item:disabled { color: %(faint)s; }
QMenu::separator { height: 1px; background: %(border)s; margin: 4px 8px; }
QToolTip { background: %(tooltip_bg)s; color: %(tooltip_fg)s; border: none; padding: 4px 8px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: %(input_border)s; border-radius: 4px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
"""


def system_is_dark(app):
    try:
        return app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:          # Qt < 6.5
        return False


def apply_theme(app, mode="system"):
    """mode: system, light ou dark. Devolve True se ficou escuro."""
    dark = system_is_dark(app) if mode == "system" else mode == "dark"
    C.clear()
    C.update(theme.palette(dark))
    app.setStyle("Fusion")
    pal = QPalette()
    for role, key in ((QPalette.ColorRole.Window, "bg"),
                      (QPalette.ColorRole.Base, "input_bg"),
                      (QPalette.ColorRole.AlternateBase, "hover"),
                      (QPalette.ColorRole.Text, "text"),
                      (QPalette.ColorRole.WindowText, "text"),
                      (QPalette.ColorRole.ButtonText, "text"),
                      (QPalette.ColorRole.Button, "card"),
                      (QPalette.ColorRole.Highlight, "brand"),
                      (QPalette.ColorRole.ToolTipBase, "tooltip_bg"),
                      (QPalette.ColorRole.ToolTipText, "tooltip_fg"),
                      (QPalette.ColorRole.PlaceholderText, "faint")):
        pal.setColor(role, QColor(C[key]))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    app.setPalette(pal)
    app.setStyleSheet(STYLE % C)
    return dark


def eye_icon():
    """Olho desenhado (sem depender de fonte de emoji)."""
    pm = QPixmap(32, 32)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = p.pen()
    pen.setColor(QColor(C["muted"]))
    pen.setWidthF(2.4)
    p.setPen(pen)
    p.drawEllipse(4, 9, 24, 14)
    p.setBrush(QColor(C["muted"]))
    p.drawEllipse(12, 12, 8, 8)
    p.end()
    return QIcon(pm)


class ProfileDelegate(QStyledItemDelegate):
    """Item da lista em duas linhas: nome e detalhes (links, persistente, estado)."""

    def __init__(self, parent, state_for):
        super().__init__(parent)
        self.state_for = state_for

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), 54)

    def paint(self, p, option, index):
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = option.rect.adjusted(2, 2, -2, -2)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        enabled = bool(option.state & QStyle.StateFlag.State_Enabled)
        if selected:
            p.setPen(QColor(C["selected_border"]))
            p.setBrush(QColor(C["selected_bg"]))
            p.drawRoundedRect(r, 8, 8)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(C["brand"]))
            p.drawRoundedRect(QRect(r.left(), r.top() + 10, 4, r.height() - 20), 2, 2)
        elif hover and enabled:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(C["hover"]))
            p.drawRoundedRect(r, 8, 8)

        name = index.data(Qt.ItemDataRole.UserRole) or ""
        sub = index.data(SUBTITLE_ROLE) or ""
        state = self.state_for(name)
        enabled = enabled or bool(state)   # a conexao ativa nao fica apagada
        right = 14
        if state:
            dot = QColor(C["dot_on"] if state == "on" else C["dot_busy"])
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(dot)
            p.drawEllipse(r.right() - 22, r.center().y() - 5, 10, 10)
            right = 34
            sub = ("conectado" if state == "on" else "conectando…") + (f" · {sub}" if sub else "")

        text_r = r.adjusted(16, 7, -right, -7)
        f1 = QFont(option.font)
        f1.setPointSizeF(option.font.pointSizeF() + 0.5)
        f1.setWeight(QFont.Weight.DemiBold)
        fm1 = QFontMetrics(f1)
        p.setFont(f1)
        p.setPen(QColor(C["text"] if enabled else C["faint"]))
        p.drawText(QRect(text_r.left(), text_r.top(), text_r.width(), fm1.height()),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   fm1.elidedText(name, Qt.TextElideMode.ElideRight, text_r.width()))
        f2 = QFont(option.font)
        f2.setPointSizeF(max(7.5, option.font.pointSizeF() - 1))
        fm2 = QFontMetrics(f2)
        p.setFont(f2)
        p.setPen(QColor(C["muted"] if enabled else C["faint"]))
        p.drawText(QRect(text_r.left(), text_r.bottom() - fm2.height(), text_r.width(), fm2.height()),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   fm2.elidedText(sub, Qt.TextElideMode.ElideRight, text_r.width()))
        p.restore()


# ------------------------------------------------------------- janela ------
class MainWindow(QMainWindow):
    def __init__(self, app, start_hidden=False):
        super().__init__()
        self.app = app
        self.config = core.Config().load()
        self.cfg = self.config.data
        # escolha feita no instalador vale enquanto o usuario nao mudar no menu
        self.cfg.setdefault("check_updates", machine_check_updates())
        self.pwds = Passwords(log=lambda m: self.log(m) if hasattr(self, "log_view") else None)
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
        self.resize(470, 720)
        self.setMinimumSize(400, 560)
        self.icons = {k: QIcon(paths.icon(f"verkomvpn-{k}.png")) for k in ("off", "busy", "on")}
        apply_theme(app, self.cfg.get("theme", "system"))
        self._build_ui()
        try:   # "Automatico": acompanha o Windows quando ele troca entre claro e escuro
            app.styleHints().colorSchemeChanged.connect(
                lambda *_: self.cfg.get("theme", "system") == "system" and self._apply_theme())
        except AttributeError:
            pass
        self._build_tray()
        self.reload_list(self.cfg.get("last"))
        if not start_hidden or not self.tray.isVisible():
            self.show()

    # -------------------------------------------------------------- UI --
    def _build_ui(self):
        central = QWidget()
        central.setObjectName("root")
        lay = QVBoxLayout(central)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.setSpacing(12)

        # cabecalho: logo, nome, estado e menu
        head = QHBoxLayout()
        head.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(QPixmap(paths.icon("verkomvpn.png")).scaled(
            34, 34, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        head.addWidget(logo)
        title = QLabel(APP_NAME)
        title.setObjectName("title")
        head.addWidget(title)
        head.addStretch(1)
        self.pill = QLabel()
        self.pill.setObjectName("pill")
        head.addWidget(self.pill)
        menu_btn = QToolButton()
        menu_btn.setObjectName("menuBtn")
        menu_btn.setText("☰")
        menu_btn.setToolTip("Menu")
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
        theme_menu = menu.addMenu("Tema")
        group = QActionGroup(theme_menu)
        group.setExclusive(True)
        current = self.cfg.get("theme", "system")
        for key in core.THEMES:
            act = QAction(core.THEME_LABELS[key], theme_menu, checkable=True)
            act.setChecked(key == current)
            act.triggered.connect(lambda _on=False, key=key: self.set_theme(key))
            group.addAction(act)
            theme_menu.addAction(act)
        menu.addSeparator()
        menu.addAction("Importar backup do FortiClient…", self.import_backup)
        menu.addAction("Verificar atualizações agora", lambda: self.check_updates(manual=True))
        menu.addAction("Copiar diagnóstico", self.copy_diagnostics)
        menu.addSeparator()
        menu.addAction(f"Sobre o {APP_NAME}", self._about)
        menu_btn.setMenu(menu)
        head.addWidget(menu_btn)
        lay.addLayout(head)

        # aviso de atualizacao
        self.update_bar = QFrame()
        self.update_bar.setObjectName("updateBar")
        ub = QHBoxLayout(self.update_bar)
        ub.setContentsMargins(12, 8, 8, 8)
        self.update_label = QLabel()
        self.update_label.setWordWrap(True)
        self.update_btn = QPushButton("Atualizar")
        self.update_btn.setObjectName("primary")
        self.update_btn.clicked.connect(self.start_update)
        later = QPushButton("Depois")
        later.setObjectName("flat")
        later.clicked.connect(lambda: self.update_bar.setVisible(False))
        ub.addWidget(self.update_label, 1)
        ub.addWidget(self.update_btn)
        ub.addWidget(later)
        self.update_bar.setVisible(False)
        lay.addWidget(self.update_bar)

        # cartao: conexoes
        conns = QFrame()
        conns.setObjectName("card")
        cl = QVBoxLayout(conns)
        cl.setContentsMargins(12, 12, 12, 10)
        cl.setSpacing(8)
        ch = QHBoxLayout()
        sec = QLabel("Conexões")
        sec.setObjectName("section")
        ch.addWidget(sec)
        ch.addStretch(1)
        self.edit_buttons = []
        for text, tip, slot, obj in (("＋ Nova", "Nova conexão", lambda: self.edit_profile(None), "small"),
                                     ("Editar", "Editar a conexão selecionada", self.edit_selected, "small"),
                                     ("Excluir", "Excluir a conexão selecionada", self.delete_selected, "smallDanger")):
            b = QPushButton(text)
            b.setObjectName(obj)
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(slot)
            ch.addWidget(b)
            self.edit_buttons.append(b)
        cl.addLayout(ch)
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍  Buscar cliente…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        cl.addWidget(self.search)
        self.listw = QListWidget()
        self.listw.setObjectName("profiles")
        self.listw.setItemDelegate(ProfileDelegate(self.listw, self._live_state))
        self.listw.setMouseTracking(True)
        self.listw.setUniformItemSizes(True)
        self.listw.currentItemChanged.connect(self._on_select)
        self.listw.itemDoubleClicked.connect(lambda _i: self.on_connect_clicked())
        cl.addWidget(self.listw, 1)
        self.empty_l = QLabel("Nenhuma conexão ainda.\nClique em ＋ Nova ou importe o backup do "
                              "FortiClient (menu ☰).")
        self.empty_l.setObjectName("hint")
        self.empty_l.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_l.setWordWrap(True)
        self.empty_l.setVisible(False)
        cl.addWidget(self.empty_l)
        lay.addWidget(conns, 1)

        # cartao: acesso
        acc = QFrame()
        acc.setObjectName("card")
        al = QVBoxLayout(acc)
        al.setContentsMargins(12, 12, 12, 12)
        al.setSpacing(8)
        form = QFormLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.user_e = QLineEdit()
        self.user_e.setPlaceholderText("usuário da VPN")
        self.pw_e = QLineEdit()
        self.pw_e.setPlaceholderText("senha")
        self.pw_e.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw_e.returnPressed.connect(self.on_connect_clicked)
        show = QAction(eye_icon(), "Mostrar senha", self.pw_e)
        show.setToolTip("Mostrar/ocultar a senha")
        show.setCheckable(True)
        show.toggled.connect(lambda on: self.pw_e.setEchoMode(
            QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password))
        self.pw_e.addAction(show, QLineEdit.ActionPosition.TrailingPosition)
        form.addRow("Usuário", self.user_e)
        form.addRow("Senha", self.pw_e)
        al.addLayout(form)
        opts = QHBoxLayout()
        self.remember = QCheckBox("Salvar senha")
        self.remember.setChecked(True)
        self.remember.setToolTip("Guarda a senha no Gerenciador de Credenciais do Windows")
        self.persist = QCheckBox("Reconectar se cair")
        self.persist.setToolTip("Conexão persistente")
        opts.addWidget(self.remember)
        opts.addWidget(self.persist)
        opts.addStretch(1)
        al.addLayout(opts)
        self.btn = QPushButton("Conectar")
        self.btn.setObjectName("primary")
        self.btn.setMinimumHeight(42)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.clicked.connect(self.on_connect_clicked)
        al.addWidget(self.btn)
        self.status_l = QLabel("Desconectado")
        self.status_l.setObjectName("status")
        self.status_l.setWordWrap(True)
        al.addWidget(self.status_l)
        lay.addWidget(acc)

        # log recolhido
        self.log_btn = QToolButton()
        self.log_btn.setObjectName("logBtn")
        self.log_btn.setText("▸  Detalhes da conexão (log)")
        self.log_btn.setCheckable(True)
        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("log")
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(2000)
        self.log_view.setMinimumHeight(140)
        self.log_view.setVisible(False)
        self.log_btn.toggled.connect(lambda on: (
            self.log_view.setVisible(on),
            self.log_btn.setText(("▾" if on else "▸") + "  Detalhes da conexão (log)")))
        lay.addWidget(self.log_btn, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(self.log_view)
        self.setCentralWidget(central)
        self._paint_state()

    def set_theme(self, mode):
        self.cfg["theme"] = mode
        self.config.save()
        self._apply_theme()

    def _apply_theme(self, *_):
        apply_theme(self.app, self.cfg.get("theme", "system"))
        self._paint_state()

    def _live_state(self, name):
        """Estado da conexao `name` para a lista: '', 'busy' ou 'on'."""
        s = self.sess
        if s is None or s.name != name:
            return ""
        return "on" if s.connected else "busy"

    def _paint_state(self):
        s = self.sess
        if s is None:
            state, text = "off", "Desconectado"
        elif s.connected:
            state, text = "on", "Conectado"
        else:
            state, text = "busy", "Conectando…"
        self.pill.setText(f"●  {text}")
        self.pill.setProperty("state", state)
        self.btn.setProperty("danger", s is not None)
        for w in (self.pill, self.btn):
            w.style().unpolish(w)
            w.style().polish(w)
        self.listw.viewport().update()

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
            if name == self.cfg.get("last"):
                tags.append("última usada")
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setData(SUBTITLE_ROLE, " · ".join(tags) or "1 link")
            item.setToolTip(name)
            self.listw.addItem(item)
            if name == select:
                self.listw.setCurrentItem(item)
        self._filter(self.search.text())
        empty = not self.profiles()
        self.empty_l.setVisible(empty)
        self.listw.setVisible(not empty)
        self.search.setVisible(not empty)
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
        self.config.save()
        self.reload_list(new)
        self.save_password(new, dlg.result_password)
        self.pw_e.setText(self.pwds.get(new) or "")

    def save_password(self, name, pw, quiet=False):
        """Salva e avisa se nao deu. Nunca impede de conectar."""
        try:
            where = self.pwds.set(name, pw)
        except PasswordError as e:
            self.log(f"Não foi possível salvar a senha de “{name}”: {e}")
            QMessageBox.warning(
                self, APP_NAME,
                f"Não foi possível salvar a senha de “{name}”.\n\n{e}\n\n"
                "A conexão funciona normalmente, mas a senha será pedida de novo. "
                "Use “Copiar diagnóstico” no menu ☰ para enviar ao suporte.")
            return False
        if pw and not quiet:
            self.set_status(f"Senha de “{name}” salva.")
        if where and where != "Gerenciador de Credenciais":
            self.log(f"Senha de “{name}” guardada em {where}.")
        return True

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
        self.config.save()
        if self.remember.isChecked():
            self.save_password(name, pw, quiet=True)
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
        self._paint_state()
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
    apply_theme(app)
    w = MainWindow(app, start_hidden=True)

    # senhas: grava, le e apaga de verdade (Gerenciador de Credenciais e DPAPI)
    from . import secrets as _secrets
    results = _secrets.selftest()
    _selftest_note("senhas: " + repr(results))
    assert any(v == "ok" for v in results.values()), results
    w.profiles()["Teste"] = {"gateways": ["vpn.exemplo.com:4443"], "user": "joao"}
    w.config.save()
    w.reload_list("Teste")
    assert w.save_password("Teste", "Sénha 123!@#")
    assert w.pwds.get("Teste") == "Sénha 123!@#"
    w._on_select(w.listw.currentItem(), None)
    assert w.pw_e.text() == "Sénha 123!@#"
    w.pwds.clear("Teste")
    assert w.pwds.get("Teste") is None
    assert w.selected_name() == "Teste"
    w.update_tray()
    assert any(a.text().startswith("Conectar") for a in w.tray_menu.actions())
    for name in ("verkomvpn.png", "verkomvpn-off.png", "verkomvpn-busy.png", "verkomvpn-on.png"):
        assert os.path.isfile(paths.icon(name)), paths.icon(name)
    w.log("conectando a vpn.exemplo.com:4443 como joao")
    w.copy_diagnostics()
    diag = QApplication.clipboard().text()
    assert "VerkomVPN" in diag and "vpn.exemplo.com" not in diag and "joao" not in diag, diag
    _screenshots(w)
    _selftest_note("selftest ok: janela, senhas, lista, bandeja e diagnóstico")
    return 0


def _selftest_note(text):
    """O app e 'windowed' (sem console): o resultado vai para um arquivo tambem."""
    out = os.environ.get("VERKOMVPN_SELFTEST_LOG")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(text + "\n")
    if sys.stdout:
        print(text)


def _screenshots(w):
    """Capturas da janela e do editor, nos dois temas (artefato do CI)."""
    # o editor de links funciona sem tela tambem: confere o basico
    ed = LinksEditor(["a.exemplo.com:4443", "b.exemplo.com"])
    ed.rows[1]["host"].setText("https://c.exemplo.com:10443/remote/login")
    assert core.validate_gateway_rows(ed.values())[0] == ["a.exemplo.com:4443", "c.exemplo.com:10443"]
    ed._move(ed.rows[1], -1)
    assert ed.values()[0] == ("c.exemplo.com", 10443)

    out = os.environ.get("VERKOMVPN_SCREENSHOTS")
    if not out:
        return
    from types import SimpleNamespace
    os.makedirs(out, exist_ok=True)
    for name, gws, persist in (("Prefeitura Exemplo", 3, True), ("Hospital Central", 1, False),
                               ("Escritório Matriz", 2, False), ("Cliente Demonstração", 1, True)):
        w.profiles()[name] = {"gateways": [f"vpn{i}.exemplo.com:{4443 + i}" for i in range(gws)],
                              "user": "usuario", "persistent": persist}
    w.cfg["last"] = "Prefeitura Exemplo"
    w.reload_list("Prefeitura Exemplo")
    w.pw_e.setText("senha-exemplo")
    w.set_status("Prefeitura Exemplo: 3 links")
    w.resize(470, 720)
    w.show()
    for mode, tag in (("light", "claro"), ("dark", "escuro")):
        w.cfg["theme"] = mode
        w._apply_theme()
        QApplication.processEvents()
        w.grab().save(os.path.join(out, f"{tag}-1-desconectado.png"))
        w.sess = SimpleNamespace(name="Prefeitura Exemplo", connected=True, stop=lambda *a: None)
        w.set_busy(True)
        w.set_status("✅ Conectado — Prefeitura Exemplo (link 1)")
        QApplication.processEvents()
        w.grab().save(os.path.join(out, f"{tag}-2-conectado.png"))
        w.sess = None
        w.set_busy(False)
        dlg = ProfileDialog(w, "Prefeitura Exemplo", w.profiles()["Prefeitura Exemplo"], "x",
                            w.profiles())
        dlg.show()
        QApplication.processEvents()
        dlg.grab().save(os.path.join(out, f"{tag}-3-editar.png"))
        dlg.reject()
    w.cfg["theme"] = "system"
    w._apply_theme()
    w.hide()


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    if "--selftest" in argv:
        try:
            return selftest()
        except BaseException:                # sem console: registrar e sair com erro
            import traceback
            _selftest_note("selftest FALHOU:\n" + traceback.format_exc())
            return 1
    if "--version" in argv:
        print(f"{APP_NAME} {__version__}")
        return 0
    hidden = "--hidden" in argv
    app = QApplication([a for a in argv if a != "--hidden"])
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    apply_theme(app)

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
