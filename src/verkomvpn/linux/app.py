"""Interface GTK4 do VerkomVPN para Linux."""
import os
import pty
import subprocess
import termios
import threading
import xml.etree.ElementTree as ET

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from .. import APP_ID, APP_NAME, __version__, updates  # noqa: E402
from ..core import (ENGINE_LABELS, ENGINES, OFFLINE_RETRY, PASSWORD_REJECTED, cert_sha256, cert_spki_pin,
                    get_server_cert, is_connected_line, USER_RE, Config, check_pin, classify_prompt,  # noqa: E402
                    decide_after_exit, is_auth_failure,
                    merge_profiles, parse_forticlient_backup,
                    split_gw, THEMES, THEME_LABELS, DEFAULT_PORT, gateway_rows,
                    parse_host_input, validate_gateway_rows)
from . import backend  # noqa: E402
from .paths import ICON_DIR, POLKIT_GROUP  # noqa: E402
from .secrets import Passwords  # noqa: E402
from .style import ThemeManager  # noqa: E402
from .tray import (MENU_CONNECT_LAST, MENU_CONNECT_SUB, MENU_DISCONNECT, MENU_UPDATE,  # noqa: E402
                   MENU_PROFILE_BASE, MENU_QUIT, MENU_SHOW, MENU_STATUS, Tray)

# ---------------------------------------------------------------- window ----
class VpnWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title=APP_NAME,
                         default_width=480, default_height=740)
        self.app = app
        self.config = Config().load()
        self.cfg = self.config.data
        self.pwds = Passwords()
        self.profiles = {}
        self.sess = None       # sessao de conexao atual (dict) ou None
        self.proc = None
        self.master = None
        self.quit_after = False
        self.otp_win = None
        self.timer = 0
        self.tray = app.tray
        self.theme = ThemeManager()
        self.theme.apply(self.cfg.get("theme", "system"))

        self._build_ui()
        self.connect("close-request", self._on_close_request)
        self.tray.on_activate = self._toggle_visible
        self.tray.on_menu = self._on_tray_menu
        self._reload_list(self.cfg.get("last"))

    # ---------------------------------------------------------------- UI --
    def _build_ui(self):
        self.add_css_class("verkom")
        header = Gtk.HeaderBar()
        title = Gtk.Box(spacing=10)
        logo_path = os.path.join(ICON_DIR, "verkomvpn.png")
        if os.path.isfile(logo_path):
            logo = Gtk.Image.new_from_file(logo_path)
            logo.set_pixel_size(30)
            title.append(logo)
        title_lbl = Gtk.Label(label=APP_NAME)
        title_lbl.add_css_class("app-title")
        title.append(title_lbl)
        header.pack_start(title)
        header.set_title_widget(Gtk.Box())   # titulo a esquerda, como no Windows

        menu = Gio.Menu()
        prefs = Gio.Menu()
        engines_menu = Gio.Menu()
        for e in ENGINES:
            engines_menu.append(ENGINE_LABELS[e], f"win.default-engine::{e}")
        theme_menu = Gio.Menu()
        for key in THEMES:
            theme_menu.append(THEME_LABELS[key], f"win.theme::{key}")
        prefs.append_submenu("Tema", theme_menu)
        prefs.append_submenu("Motor padrão", engines_menu)
        prefs.append("Iniciar com o sistema", "win.autostart")
        prefs.append("Esconder a janela ao conectar", "win.hide-on-connect")
        prefs.append("Verificar atualizações automaticamente", "win.auto-update")
        menu.append_section(None, prefs)
        tools = Gio.Menu()
        tools.append("Importar backup do FortiClient…", "win.import")
        tools.append("Verificar atualizações agora", "win.check-update")
        tools.append("Copiar diagnóstico", "win.diagnostics")
        menu.append_section(None, tools)
        about_sec = Gio.Menu()
        about_sec.append(f"Sobre o {APP_NAME}", "win.about")
        menu.append_section(None, about_sec)
        menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu,
                                  tooltip_text="Menu")
        header.pack_end(menu_btn)
        self.pill = Gtk.Label(valign=Gtk.Align.CENTER)
        self.pill.add_css_class("pill")
        header.pack_end(self.pill)
        self.set_titlebar(header)

        act = Gio.SimpleAction.new_stateful("autostart", None,
                                            GLib.Variant("b", autostart_enabled()))
        act.connect("change-state", self._on_autostart)
        self.add_action(act)
        eng = Gio.SimpleAction.new_stateful("default-engine", GLib.VariantType.new("s"),
                                            GLib.Variant("s", self.config.default_engine()))
        eng.connect("change-state", self._on_default_engine)
        self.add_action(eng)
        th = Gio.SimpleAction.new_stateful("theme", GLib.VariantType.new("s"),
                                           GLib.Variant("s", self.cfg.get("theme", "system")))
        th.connect("change-state", self._on_theme)
        self.add_action(th)
        for name, cb in (("about", self._on_about),
                         ("import", self._on_open_backup),
                         ("diagnostics", lambda *_: self._copy_diagnostics()),
                         ("check-update", lambda *_: self._check_updates(manual=True))):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", cb)
            self.add_action(a)
        for name, key in (("hide-on-connect", "hide_on_connect"), ("auto-update", "check_updates")):
            a = Gio.SimpleAction.new_stateful(name, None,
                                              GLib.Variant("b", self.cfg.get(key, True)))
            a.connect("change-state", self._on_bool_pref, key)
            self.add_action(a)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                       margin_top=4, margin_bottom=12, margin_start=16, margin_end=16)
        root.add_css_class("root")
        self.set_child(root)

        # aviso de atualizacao
        self.update_info = None
        self.update_bar = Gtk.Box(spacing=8, visible=False)
        self.update_bar.add_css_class("update-bar")
        self.update_label = Gtk.Label(xalign=0, hexpand=True, wrap=True, margin_start=10,
                                      margin_top=6, margin_bottom=6)
        self.update_btn = Gtk.Button(label="Atualizar", valign=Gtk.Align.CENTER)
        self.update_btn.add_css_class("small")
        self.update_btn.connect("clicked", lambda *_: self._start_update())
        later = Gtk.Button(label="Depois", margin_end=6, valign=Gtk.Align.CENTER)
        later.add_css_class("flat")
        later.connect("clicked", lambda *_: self.update_bar.set_visible(False))
        for w in (self.update_label, self.update_btn, later):
            self.update_bar.append(w)
        root.append(self.update_bar)

        # cartao: conexoes
        conns = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, vexpand=True)
        conns.add_css_class("card")
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=12,
                        margin_bottom=10, margin_start=12, margin_end=12, vexpand=True)
        conns.append(inner)
        head = Gtk.Box(spacing=6)
        sec = Gtk.Label(label="Conexões", xalign=0, hexpand=True)
        sec.add_css_class("section")
        head.append(sec)
        self.edit_buttons = []
        for text, tip, cb, cls in (
            ("＋ Nova", "Nova conexão", lambda *_: self._edit_profile(None), "small"),
            ("Editar", "Editar a conexão selecionada", lambda *_: self._edit_selected(), "small"),
            ("Excluir", "Excluir a conexão selecionada", lambda *_: self._delete_selected(), "small-danger"),
        ):
            b = Gtk.Button(label=text, tooltip_text=tip, valign=Gtk.Align.CENTER)
            b.add_css_class("small")
            b.add_css_class(cls)
            b.connect("clicked", cb)
            head.append(b)
            self.edit_buttons.append(b)
        inner.append(head)
        self.search = Gtk.SearchEntry(placeholder_text="Buscar cliente…")
        self.search.connect("search-changed", lambda *_: self.listbox.invalidate_filter())
        inner.append(self.search)
        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.listbox.add_css_class("profiles")
        self.listbox.set_filter_func(self._filter_row)
        self.listbox.connect("row-selected", self._on_row_selected)
        self.listbox.set_activate_on_single_click(False)  # conecta so com clique duplo
        self.listbox.connect("row-activated", lambda *_: self._on_connect_clicked())
        self.list_scroll = Gtk.ScrolledWindow(vexpand=True, min_content_height=200,
                                              hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.list_scroll.set_child(self.listbox)
        inner.append(self.list_scroll)
        self.empty_l = Gtk.Label(label="Nenhuma conexão ainda.\nClique em ＋ Nova ou importe o "
                                       "backup do FortiClient (menu ☰).",
                                 justify=Gtk.Justification.CENTER, wrap=True, vexpand=True,
                                 visible=False)
        self.empty_l.add_css_class("hint")
        inner.append(self.empty_l)
        root.append(conns)

        # cartao: acesso
        acc = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        acc.add_css_class("card")
        ai = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=12,
                     margin_bottom=12, margin_start=12, margin_end=12)
        acc.append(ai)
        grid = Gtk.Grid(column_spacing=12, row_spacing=8)
        grid.attach(Gtk.Label(label="Usuário", xalign=1), 0, 0, 1, 1)
        self.user_entry = Gtk.Entry(hexpand=True, placeholder_text="usuário da VPN")
        grid.attach(self.user_entry, 1, 0, 1, 1)
        grid.attach(Gtk.Label(label="Senha", xalign=1), 0, 1, 1, 1)
        self.pw_entry = Gtk.PasswordEntry(show_peek_icon=True, hexpand=True,
                                          placeholder_text="senha")
        self.pw_entry.connect("activate", lambda *_: self._on_connect_clicked())
        grid.attach(self.pw_entry, 1, 1, 1, 1)
        ai.append(grid)
        opts = Gtk.Box(spacing=12)
        self.remember = Gtk.CheckButton(label="Salvar senha", active=Passwords.available,
                                        sensitive=Passwords.available)
        self.remember.set_tooltip_text("Guarda a senha no chaveiro do sistema"
                                       if Passwords.available else
                                       "Chaveiro do sistema indisponível: a senha será pedida "
                                       "a cada conexão.")
        self.persist_check = Gtk.CheckButton(label="Reconectar se cair",
                                             tooltip_text="Conexão persistente")
        opts.append(self.remember)
        opts.append(self.persist_check)
        ai.append(opts)
        self.btn = Gtk.Button(label="Conectar")
        self.btn.add_css_class("primary")
        self.btn.connect("clicked", lambda *_: self._on_connect_clicked())
        ai.append(self.btn)
        self.status = Gtk.Label(label="Desconectado", xalign=0, wrap=True)
        self.status.add_css_class("status")
        ai.append(self.status)
        root.append(acc)

        # log recolhido
        self.log_buf = Gtk.TextBuffer()
        self.log_view = Gtk.TextView(buffer=self.log_buf, editable=False,
                                     cursor_visible=False, monospace=True,
                                     wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=6,
                                     bottom_margin=6, left_margin=8, right_margin=8)
        self.log_view.add_css_class("log")
        log_scroll = Gtk.ScrolledWindow(min_content_height=150, margin_top=6)
        log_scroll.add_css_class("log-frame")
        log_scroll.set_child(self.log_view)
        expander = Gtk.Expander(label="Detalhes da conexão (log)")
        expander.set_child(log_scroll)
        root.append(expander)
        self._paint_state()

    def _paint_state(self):
        """Selo do cabecalho, botao principal e bolinha da conexao ativa."""
        s = self.sess
        if s is None:
            state, text = "off", "Desconectado"
        elif s["connected"]:
            state, text = "on", "Conectado"
        else:
            state, text = "busy", "Conectando…"
        self.pill.set_label(f"●  {text}")
        for c in ("off", "busy", "on"):
            self.pill.remove_css_class(c)
        self.pill.add_css_class(state)
        i = 0
        while (row := self.listbox.get_row_at_index(i)) is not None:
            i += 1
            live = s is not None and s["name"] == row.vpn_name
            row_state = ("on" if s["connected"] else "busy") if live else ""
            sub = row.base_sub
            if row_state:
                sub = ("conectado" if row_state == "on" else "conectando…") + (f" · {sub}" if sub else "")
            row.sub_label.set_label(sub)
            row.dot.set_visible(bool(row_state))
            for c in ("dot-on", "dot-busy"):
                row.dot.remove_css_class(c)
            if row_state:
                row.dot.add_css_class("dot-" + row_state)
                row.add_css_class("active")
            else:
                row.remove_css_class("active")

    def _filter_row(self, row):
        q = self.search.get_text().strip().lower()
        return not q or q in row.vpn_name.lower()

    def _set_status(self, text):
        self.status.set_text(text)
        self._update_tray()
        return False

    def _update_tray(self):
        if hasattr(self, "pill"):
            self._paint_state()
        s = self.sess
        if s and s["connected"]:
            icon = "verkomvpn-on"
        elif s:
            icon = "verkomvpn-busy"
        else:
            icon = "verkomvpn-off"
        text = self.status.get_text()
        items = [
            {"id": MENU_SHOW, "label": f"Abrir {APP_NAME}"},
            {"id": MENU_STATUS, "label": text[:70], "enabled": False},
            {"id": 3, "separator": True},
        ]
        if s is not None:
            items.append({"id": MENU_DISCONNECT, "label": "Desconectar"})
        else:
            names = sorted(self._profiles(), key=str.lower)
            self.tray_profiles = {MENU_PROFILE_BASE + i: n for i, n in enumerate(names)}
            last = self.cfg.get("last")
            if last in self._profiles():
                items.append({"id": MENU_CONNECT_LAST, "label": f"Conectar: {last[:50]}"})
            if names:
                items.append({"id": MENU_CONNECT_SUB, "label": "Conectar a…",
                              "children": [{"id": i, "label": n[:60]}
                                           for i, n in self.tray_profiles.items()]})
        info = getattr(self, "update_info", None)
        if info is not None:
            items.append({"id": MENU_UPDATE, "label": f"Atualizar para a versão {info.version}"})
        items += [{"id": 6, "separator": True}, {"id": MENU_QUIT, "label": "Sair"}]
        self.tray.update(icon, APP_NAME, text, items)

    def _toggle_visible(self):
        if self.get_visible() and self.is_active():
            self.set_visible(False)
        else:
            self.present()
        return False

    def _connect_profile(self, name):
        """Conecta a partir do menu da barra, sem precisar abrir a janela."""
        if self.sess is not None or name not in self._profiles():
            return
        self.search.set_text("")
        self.listbox.invalidate_filter()
        i = 0
        while (row := self.listbox.get_row_at_index(i)) is not None:
            if row.vpn_name == name:
                self.listbox.select_row(row)  # preenche usuario e senha salvos
                break
            i += 1
        if not self.pw_entry.get_text():
            self.present()
            self._set_status(f"{name}: informe a senha e clique em Conectar.")
            self.pw_entry.grab_focus()
            return
        self._on_connect_clicked()

    def _on_tray_menu(self, item_id):
        if item_id == MENU_SHOW:
            self.present()
        elif item_id == MENU_DISCONNECT and self.sess is not None:
            self._stop_session("Desconectado")
        elif item_id == MENU_CONNECT_LAST:
            self._connect_profile(self.cfg.get("last"))
        elif item_id in getattr(self, "tray_profiles", {}):
            self._connect_profile(self.tray_profiles[item_id])
        elif item_id == MENU_UPDATE:
            self.present()
            self._start_update()
        elif item_id == MENU_QUIT:
            self._confirm_quit()
        return False

    # ------------------------------------------------------ preferencias --
    def _on_theme(self, action, value):
        action.set_state(value)
        self.cfg["theme"] = value.get_string()
        self.config.save()
        self.theme.apply(self.cfg["theme"])

    def _on_bool_pref(self, action, value, key):
        action.set_state(value)
        self.cfg[key] = value.get_boolean()
        self.config.save()

    # ------------------------------------------------------- atualizacao --
    def _check_updates(self, manual=False):
        if not manual and not self.cfg.get("check_updates", True):
            return True
        if manual:
            self._set_status("Verificando atualizações…")

        def work():
            try:
                info = updates.check()
                GLib.idle_add(self._update_checked, info, None, manual)
            except updates.UpdateError as e:
                GLib.idle_add(self._update_checked, None, str(e), manual)

        threading.Thread(target=work, daemon=True).start()
        return True   # mantem o timer periodico

    def _update_checked(self, info, error, manual):
        if error:
            if manual:
                self._set_status(f"Não foi possível verificar: {error}")
            return False
        if info is None:
            if manual:
                self._set_status(f"Você já está na versão mais recente ({__version__}).")
            return False
        first = self.update_info is None
        self.update_info = info
        self.update_label.set_text(f"Nova versão {info.version} disponível "
                                   f"(você tem a {__version__}).")
        self.update_bar.set_visible(True)
        self._update_tray()
        if first or manual:
            self._notify(APP_NAME, f"Nova versão {info.version} disponível.")
        return False

    def _start_update(self):
        info = self.update_info
        if info is None:
            return
        if self.sess is not None:
            self._set_status("Desconecte a VPN antes de atualizar.")
            return
        if not backend.using_helper():
            # rodando do codigo-fonte: so mostra onde baixar
            Gtk.UriLauncher.new(info.page).launch(self, None, None)
            return
        self.update_btn.set_sensitive(False)
        self._set_status(f"Baixando a versão {info.version}…")
        cache = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"),
                             "verkomvpn")

        def work():
            try:
                path = updates.download_verified(info, updates.ASSET_DEB, cache)
            except updates.UpdateError as e:
                GLib.idle_add(self._update_failed, str(e))
                return
            os.chmod(path, 0o644)
            GLib.idle_add(self._set_status, "Instalando (o sistema vai pedir a sua senha)…")
            r = subprocess.run(["pkexec", "apt-get", "install", "-y", path],
                               capture_output=True, text=True)
            if r.returncode != 0:
                tail = (r.stderr or r.stdout).strip().splitlines()[-1:] or ["cancelado"]
                GLib.idle_add(self._update_failed, tail[0])
                return
            GLib.idle_add(self._update_installed, info)

        threading.Thread(target=work, daemon=True).start()

    def _update_failed(self, msg):
        self.update_btn.set_sensitive(True)
        self._set_status(f"Atualização não concluída: {msg}")
        return False

    def _update_installed(self, info):
        self.update_bar.set_visible(False)
        self.update_info = None
        self._update_tray()
        dialog = Gtk.AlertDialog(message=f"{APP_NAME} atualizado para a versão {info.version}",
                                 detail="Reinicie o app para usar a versão nova.",
                                 buttons=["Depois", "Reiniciar agora"],
                                 cancel_button=0, default_button=1)

        def on_choice(d, res):
            try:
                if d.choose_finish(res) == 1 and self.sess is None:
                    os.execv("/usr/bin/verkomvpn", ["/usr/bin/verkomvpn"])
            except GLib.Error:
                pass

        dialog.choose(self, None, on_choice)
        return False

    def _on_autostart(self, action, value):
        try:
            set_autostart(value.get_boolean())
            action.set_state(value)
        except OSError as e:
            self._set_status(f"Não foi possível alterar o início automático: {e}")

    def _on_default_engine(self, action, value):
        engine = value.get_string()
        if engine not in ENGINES:
            return
        action.set_state(value)
        self.cfg["default_engine"] = engine
        self.config.save()
        row = self.listbox.get_selected_row()
        self._reload_list(row.vpn_name if row else None)
        self._set_status(f"Motor padrão: {ENGINE_LABELS[engine]}. "
                         "Conexões com motor próprio não mudam.")

    def _copy_diagnostics(self):
        from .. import diagnostics
        start, end = self.log_buf.get_bounds()
        text = diagnostics.build(
            self.log_buf.get_text(start, end, False), self._profiles(),
            settings={"Motor padrão": ENGINE_LABELS.get(self.config.default_engine(), "?"),
                      "Bandeja disponível": bool(getattr(self, "tray", None)
                                                 and self.tray.available)},
            system=_os_name())
        self.get_display().get_clipboard().set(text)
        self._set_status("Diagnóstico copiado (sem endereços, usuários ou senhas). "
                         "Cole no chamado ou na issue do GitHub.")

    def _on_about(self, *_):
        dlg = Gtk.AboutDialog(transient_for=self, modal=True, program_name=APP_NAME,
                              version=__version__, license_type=Gtk.License.APACHE_2_0,
                              comments="Cliente SSL-VPN FortiGate com failover e 2FA.",
                              logo_icon_name=self.app.icon_name)
        dlg.present()

    def _log(self, text):
        self.log_buf.insert(self.log_buf.get_end_iter(), text.rstrip("\n") + "\n")
        mark = self.log_buf.create_mark(None, self.log_buf.get_end_iter(), False)
        self.log_view.scroll_mark_onscreen(mark)
        return False

    def _notify(self, title, body):
        n = Gio.Notification.new(title)
        n.set_body(body)
        self.app.send_notification("vpn", n)

    def _set_busy(self, busy):
        """busy=True: sessao ativa (botao vira Desconectar)."""
        for w in (self.listbox, self.search, self.user_entry, self.pw_entry,
                  self.remember, self.persist_check, *self.edit_buttons):
            w.set_sensitive(not busy)
        self.btn.set_sensitive(True)
        if busy:
            self.btn.set_label("Desconectar")
            self.btn.add_css_class("stop")
        else:
            self.btn.set_label("Conectar")
            self.btn.remove_css_class("stop")
        self._paint_state()

    # ------------------------------------------------------------ conexoes --
    def _profiles(self):
        return self.cfg.setdefault("profiles", {})

    def _on_open_backup(self, *_):
        dialog = Gtk.FileDialog(title="Importar backup do FortiClient (.conf)")
        dialog.open(self, None, self._on_backup_chosen)

    def _on_backup_chosen(self, dialog, result):
        try:
            path = dialog.open_finish(result).get_path()
            imported = parse_forticlient_backup(path)
        except GLib.Error:
            return
        except (OSError, ET.ParseError) as e:
            self._set_status(f"Erro lendo o backup: {e}")
            return
        new = merge_profiles(self._profiles(), imported)
        self.config.save()
        self._reload_list(self.cfg.get("last"))
        self._set_status(f"{len(new)} conexões novas importadas "
                         f"({len(imported) - len(new)} já existiam e não foram alteradas).")

    def _reload_list(self, select=None):
        while (row := self.listbox.get_row_at_index(0)) is not None:
            self.listbox.remove(row)
        self.profiles = self._profiles()
        for name in sorted(self.profiles, key=str.lower):
            p = self.profiles[name]
            row = Gtk.ListBoxRow()
            row.vpn_name = name
            n = len(p["gateways"])
            tags = [f"{n} link{'s' if n != 1 else ''}"]
            if p.get("persistent"):
                tags.append("persistente")
            if p.get("engine") in ENGINES and p["engine"] != self.config.default_engine():
                tags.append(ENGINE_LABELS[p["engine"]])
            if name == self.cfg.get("last"):
                tags.append("última usada")
            row.base_sub = " · ".join(tags)
            box = Gtk.Box(spacing=8)
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
            t = Gtk.Label(label=name, xalign=0, ellipsize=Pango.EllipsizeMode.END)
            t.add_css_class("row-title")
            row.sub_label = Gtk.Label(label=row.base_sub, xalign=0, ellipsize=Pango.EllipsizeMode.END)
            row.sub_label.add_css_class("row-sub")
            texts.append(t)
            texts.append(row.sub_label)
            box.append(texts)
            row.dot = Gtk.Label(label="●", visible=False, valign=Gtk.Align.CENTER)
            box.append(row.dot)
            row.set_tooltip_text(name)
            row.set_child(box)
            self.listbox.append(row)
            if name == select:
                self.listbox.select_row(row)
        empty = not self.profiles
        self.empty_l.set_visible(empty)
        self.list_scroll.set_visible(not empty)
        self.search.set_visible(not empty)
        self._update_tray()
        if empty:
            self._set_status("Desconectado")
        elif select not in self.profiles:
            self._set_status(f"{len(self.profiles)} conexões.")

    def _on_row_selected(self, _lb, row):
        if row is None:
            return
        name = row.vpn_name
        p = self.profiles[name]
        user = p.get("user") or ""
        self.user_entry.set_text(user)
        self.pw_entry.set_text(self.pwds.get(name, user) or "")
        self.persist_check.set_active(bool(p.get("persistent")))
        n = len(p["gateways"])
        self._set_status(f"{name}: {n} link{'s' if n > 1 else ''}")

    def _edit_selected(self):
        row = self.listbox.get_selected_row()
        if row is None:
            self._set_status("Selecione a conexão que quer editar.")
            return
        self._edit_profile(row.vpn_name)

    def _delete_selected(self):
        row = self.listbox.get_selected_row()
        if row is None:
            self._set_status("Selecione a conexão que quer excluir.")
            return
        name = row.vpn_name
        dialog = Gtk.AlertDialog(message=f"Excluir a conexão “{name}”?",
                                 buttons=["Cancelar", "Excluir"],
                                 cancel_button=0, default_button=0)

        def on_choice(d, res):
            try:
                idx = d.choose_finish(res)
            except GLib.Error:
                return
            if idx == 1:
                self.pwds.clear(name)
                self._profiles().pop(name, None)
                if self.cfg.get("last") == name:
                    self.cfg.pop("last")
                self.config.save()
                self._reload_list()

        dialog.choose(self, None, on_choice)

    def _edit_profile(self, name):
        """name=None cria uma conexao nova."""
        p = self._profiles().get(name, {"gateways": [], "user": ""})
        win = Gtk.Window(transient_for=self, modal=True, default_width=540,
                         title="Editar conexão" if name else "Nova conexão")
        win.add_css_class("verkom")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=14,
                      margin_bottom=14, margin_start=16, margin_end=16)
        box.add_css_class("root")
        win.set_child(box)

        def card():
            c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            c.add_css_class("card")
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=12,
                            margin_bottom=12, margin_start=14, margin_end=14)
            c.append(inner)
            box.append(c)
            return inner

        c1 = card()
        grid = Gtk.Grid(column_spacing=12, row_spacing=8)
        name_e = Gtk.Entry(text=name or "", hexpand=True, placeholder_text="ex.: Prefeitura de Exemplo")
        user_e = Gtk.Entry(text=p.get("user") or "", placeholder_text="usuário da VPN")
        pw_e = Gtk.PasswordEntry(show_peek_icon=True, placeholder_text="em branco: perguntar ao conectar")
        if name:
            pw_e.set_text(self.pwds.get(name, p.get("user")) or "")
        engine_values = [None, *ENGINES]
        engine_dd = Gtk.DropDown.new_from_strings(
            [f"Padrão ({ENGINE_LABELS[self.config.default_engine()]})"]
            + [ENGINE_LABELS[e] for e in ENGINES])
        engine_dd.set_selected(engine_values.index(p.get("engine"))
                               if p.get("engine") in ENGINES else 0)
        for i, (label, w) in enumerate((("Nome", name_e), ("Usuário", user_e), ("Senha", pw_e),
                                        ("Motor", engine_dd))):
            grid.attach(Gtk.Label(label=label, xalign=1), 0, i, 1, 1)
            grid.attach(w, 1, i, 1, 1)
        c1.append(grid)

        c2 = card()
        t = Gtk.Label(label="Links (servidores)", xalign=0)
        t.add_css_class("section")
        c2.append(t)
        hint = Gtk.Label(label="O app tenta um link por vez, de cima para baixo, e usa o primeiro "
                               "que responder. A senha só é enviada ao link que respondeu.",
                         xalign=0, wrap=True, max_width_chars=60)
        hint.add_css_class("muted")
        c2.append(hint)
        links_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        c2.append(links_box)
        rows = []
        add_btn = Gtk.Button(label="＋ Adicionar link de reserva", halign=Gtk.Align.START)
        add_btn.add_css_class("small")
        c2.append(add_btn)
        persist = Gtk.CheckButton(label="Reconectar se a conexão cair (persistente)",
                                  active=bool(p.get("persistent")))
        c2.append(persist)

        def split_pasted(r):
            host, port = parse_host_input(r["host"].get_text())
            if host != r["host"].get_text():
                r["host"].set_text(host)
            if port:
                r["port"].set_value(port)

        def refresh():
            n = len(rows)
            for i, r in enumerate(rows):
                r["badge"].set_label("Principal" if i == 0 else f"Reserva {i}")
                r["up"].set_sensitive(i > 0)
                r["down"].set_sensitive(i < n - 1)
            add_btn.set_sensitive(n < 10)

        def move(r, delta):
            i = rows.index(r)
            j = i + delta
            if not 0 <= j < len(rows):
                return
            rows[i], rows[j] = rows[j], rows[i]
            links_box.reorder_child_after(r["w"], rows[j - 1]["w"] if j > 0 else None)
            refresh()

        def remove(r):
            if len(rows) == 1:
                r["host"].set_text("")
                r["port"].set_value(DEFAULT_PORT)
                return
            rows.remove(r)
            links_box.remove(r["w"])
            refresh()

        def add_row(host, port, focus=False):
            if len(rows) >= 10:
                return
            w = Gtk.Box(spacing=6)
            badge = Gtk.Label(xalign=0)
            badge.add_css_class("link-badge")
            host_e = Gtk.Entry(text=host, hexpand=True,
                               placeholder_text="vpn.cliente.com.br ou 203.0.113.10")
            sep = Gtk.Label(label=":")
            sep.add_css_class("muted")
            port_s = Gtk.SpinButton.new_with_range(1, 65535, 1)
            port_s.set_value(int(port or DEFAULT_PORT))
            port_s.set_digits(0)
            port_s.set_width_chars(5)
            port_s.set_tooltip_text("Porta")
            r = {"w": w, "badge": badge, "host": host_e, "port": port_s}
            buttons = []
            for icon, tip, cb in (("go-up-symbolic", "Tentar antes", lambda *_: move(r, -1)),
                                  ("go-down-symbolic", "Tentar depois", lambda *_: move(r, +1)),
                                  ("window-close-symbolic", "Remover este link", lambda *_: remove(r))):
                b = Gtk.Button(icon_name=icon, tooltip_text=tip, valign=Gtk.Align.CENTER)
                b.add_css_class("icon-btn")
                b.connect("clicked", cb)
                buttons.append(b)
            r["up"], r["down"], _ = buttons
            focus_ctl = Gtk.EventControllerFocus()
            focus_ctl.connect("leave", lambda *_: split_pasted(r))
            host_e.add_controller(focus_ctl)
            host_e.connect("activate", lambda *_: split_pasted(r))
            for x in (badge, host_e, sep, port_s, *buttons):
                w.append(x)
            rows.append(r)
            links_box.append(w)
            refresh()
            if focus:
                host_e.grab_focus()

        for host, port in gateway_rows(p["gateways"]) or [("", DEFAULT_PORT)]:
            add_row(host, port)
        add_btn.connect("clicked", lambda *_: add_row("", DEFAULT_PORT, focus=True))

        err = Gtk.Label(xalign=0, wrap=True)
        err.add_css_class("error")
        box.append(err)

        btns = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        cancel = Gtk.Button(label="Cancelar")
        cancel.add_css_class("secondary")
        save = Gtk.Button(label="Salvar")
        save.add_css_class("primary")
        save.set_size_request(120, -1)
        btns.append(cancel)
        btns.append(save)
        box.append(btns)

        def on_save(*_):
            new_name = name_e.get_text().strip()
            user = user_e.get_text().strip()
            profiles = self._profiles()
            if not new_name:
                err.set_text("Informe o nome.")
                return
            if new_name != name and new_name in profiles:
                err.set_text("Já existe uma conexão com esse nome.")
                return
            for r in rows:
                split_pasted(r)
            gws, error = validate_gateway_rows(
                [(r["host"].get_text(), r["port"].get_value_as_int()) for r in rows])
            if error:
                err.set_text(error)
                return
            if user and not USER_RE.match(user):
                err.set_text("Usuário inválido.")
                return
            if name and name != new_name:
                self.pwds.clear(name)
                profiles.pop(name, None)
                if self.cfg.get("last") == name:
                    self.cfg["last"] = new_name
            profiles[new_name] = {"gateways": gws, "user": user or "",
                                  "persistent": persist.get_active()}
            engine = engine_values[engine_dd.get_selected()]
            if engine:
                profiles[new_name]["engine"] = engine
            self.config.save()
            self.pwds.set(new_name, pw_e.get_text())
            win.destroy()
            self._reload_list(new_name)

        save.connect("clicked", on_save)
        cancel.connect("clicked", lambda *_: win.destroy())
        win.rows = rows   # para o autoteste
        win.present()
        return win

    # ------------------------------------------------------------- sessao --
    def _on_connect_clicked(self):
        if self.sess is not None:
            self._stop_session("Desconectado")
            return
        row = self.listbox.get_selected_row()
        if row is None:
            self._set_status("Selecione um cliente.")
            return
        name = row.vpn_name
        user = self.user_entry.get_text().strip()
        pw = self.pw_entry.get_text()
        if not user or not pw:
            self._set_status("Informe usuário e senha.")
            return
        if not USER_RE.match(user):
            self._set_status("Usuário inválido.")
            return

        p = self.profiles[name]
        p["user"] = user
        p["persistent"] = self.persist_check.get_active()
        self.cfg["last"] = name
        if self.remember.get_active():
            self.pwds.set(name, pw)
        self.config.save()

        self.sess = {
            "name": name, "gws": list(p["gateways"]), "user": user, "pw": pw,
            "persistent": p["persistent"], "idx": -1, "connected": False,
            "ever_connected": False, "otp_prompted": False, "auth_failed": False,
            "stopping": False, "engine": self.config.engine_for(p),
        }
        self._set_busy(True)
        self.log_buf.set_text("")
        self._probe(0)

    def _alive(self, s):
        return s is self.sess and not s["stopping"]

    def _probe(self, start):
        """Testa os links a partir de `start`, um por vez, e usa o primeiro online."""
        s = self.sess
        self.timer = 0
        self._set_status("Procurando link online…")
        threading.Thread(target=self._probe_thread, args=(s, start), daemon=True).start()
        return False

    def _probe_thread(self, s, start):
        for i in range(start, len(s["gws"])):
            if not self._alive(s):
                return
            host, port = split_gw(s["gws"][i])
            GLib.idle_add(self._log, f"Link {i + 1}: testando {host}:{port}…")
            try:
                der = get_server_cert(host, port)
            except Exception as e:  # noqa: BLE001
                GLib.idle_add(self._log, f"  offline ({e.__class__.__name__})")
                continue
            sha = cert_sha256(der)
            try:
                pin = cert_spki_pin(der)
            except (ValueError, IndexError):
                pin = None
            if s["engine"] == "openconnect" and pin is None:
                GLib.idle_add(self._log, "  certificado ilegível para o OpenConnect")
                continue
            GLib.idle_add(self._log, "  online")
            GLib.idle_add(self._gateway_found, s, i, host, port, sha, pin)
            return
        GLib.idle_add(self._no_gateway, s)

    def _no_gateway(self, s):
        if not self._alive(s):
            return False
        if s["persistent"] and s["ever_connected"]:
            self._set_status(f"Nenhum link online. Tentando de novo em {OFFLINE_RETRY}s…")
            self.timer = GLib.timeout_add_seconds(OFFLINE_RETRY, self._probe, 0)
        else:
            self._stop_session(f"Nenhum link online para {s['name']}.")
        return False

    def _gateway_found(self, s, idx, host, port, cert, pin):
        if not self._alive(s):
            return False
        key = f"{host}:{port}"
        certs = self.config.certs
        old = certs.get(key)
        pin_state = check_pin(certs, key, cert)
        if pin_state in ("new", "ok"):
            if pin_state == "new":
                certs[key] = cert
                self.config.save()
                self._log(f"Certificado de {key} registrado: {cert}")
            self._start_vpn(s, idx, host, port, cert, pin)
            return False

        dialog = Gtk.AlertDialog(
            message=f"O certificado de {key} mudou",
            detail=("Isso acontece quando o certificado do FortiGate é renovado, "
                    "mas também pode indicar interceptação.\n\n"
                    f"Anterior: {old}\nAtual:     {cert}"),
            buttons=["Cancelar", "Confiar e conectar"],
            cancel_button=0, default_button=0)

        def on_choice(d, res):
            try:
                choice = d.choose_finish(res)
            except GLib.Error:
                choice = 0
            if not self._alive(s):
                return
            if choice == 1:
                certs[key] = cert
                self.config.save()
                self._start_vpn(s, idx, host, port, cert, pin)
            else:
                self._stop_session("Conexão cancelada (certificado alterado).")

        self._notify(APP_NAME, f"Certificado de {key} mudou — confirme na janela.")
        dialog.choose(self, None, on_choice)
        return False

    def _start_vpn(self, s, idx, host, port, cert, pin):
        s.update(idx=idx, connected=False, otp_prompted=False, auth_failed=False, pw_sent=False)
        if not backend.engine_installed(s["engine"]):
            pkg = s["engine"]
            self._stop_session(f"{ENGINE_LABELS[pkg]} não está instalado: sudo apt install {pkg}")
            return
        master, slave = pty.openpty()
        attrs = termios.tcgetattr(slave)
        attrs[3] &= ~termios.ECHO
        termios.tcsetattr(slave, termios.TCSANOW, attrs)
        cmd = backend.build_command(s["engine"], host, port, s["user"], cert, pin)
        try:
            self.proc = subprocess.Popen(cmd, stdin=slave, stdout=slave, stderr=slave,
                                         preexec_fn=backend.child_setup, close_fds=True)
        except OSError as e:
            os.close(master)
            os.close(slave)
            self._stop_session(f"Falha ao iniciar {ENGINE_LABELS[s['engine']]}: {e}")
            return
        os.close(slave)
        self.master = master
        self._log(f"Motor: {ENGINE_LABELS[s['engine']]}")
        self._set_status(f"Autenticando — {s['name']} (link {idx + 1})…")
        threading.Thread(target=self._reader, args=(s, master, self.proc),
                         daemon=True).start()

    def _write(self, text):
        if self.master is not None:
            try:
                os.write(self.master, text.encode())
            except OSError:
                pass

    def _reader(self, s, fd, proc):
        buf = ""
        while True:
            try:
                data = os.read(fd, 4096)
            except OSError:  # EIO quando o processo fecha o pty
                break
            if not data:
                break
            buf += data.decode(errors="replace").replace("\r", "")
            *lines, buf = buf.split("\n")
            for line in lines:
                if line.strip():
                    GLib.idle_add(self._on_line, s, line)
            kind = classify_prompt(buf)
            if kind == "otp":
                s["otp_prompted"] = True
                GLib.idle_add(self._log, buf)
                GLib.idle_add(self._ask_otp, s)
                buf = ""
            elif kind == "password":
                buf = ""
                if s.get("pw_sent"):
                    # pedida de novo = recusada; nunca reenviar em loop
                    # (o FortiGate pode bloquear o usuario)
                    s["auth_failed"] = True
                    s["fail_msg"] = PASSWORD_REJECTED
                    GLib.idle_add(self._log, "Password: (pedida de novo — senha recusada)")
                    GLib.idle_add(self._stop_session, PASSWORD_REJECTED)
                    continue
                s["pw_sent"] = True
                GLib.idle_add(self._log, "Password: ********")
                self._write(s["pw"] + "\n")
            elif kind == "cert":
                # certificado diferente do fixado: nunca aceitar por aqui
                GLib.idle_add(self._log, buf + " no")
                s["auth_failed"] = True
                s["fail_msg"] = "O certificado do gateway mudou durante a conexão. Tente de novo."
                self._write("no\n")
                buf = ""
        code = proc.wait()
        GLib.idle_add(self._on_exit, s, fd, code)

    def _on_line(self, s, line):
        self._log(line)
        low = line.lower()
        if is_connected_line(line) and not s["connected"]:
            s["connected"] = s["ever_connected"] = True
            if self.otp_win:
                self.otp_win.destroy()
            extra = " · persistente" if s["persistent"] else ""
            self._set_status(f"✅ Conectado — {s['name']} (link {s['idx'] + 1}){extra}")
            tray = getattr(self, "tray", None)
            if tray is not None and tray.available and self.cfg.get("hide_on_connect", True):
                self.set_visible(False)
            self._notify("VPN conectada", f"{s['name']} pelo link {s['idx'] + 1}")
        elif is_auth_failure(line):
            s["auth_failed"] = True
            if "not authorized" in low or "dismissed" in low:
                s["fail_msg"] = (f"Sem permissão para iniciar a VPN. Adicione seu usuário ao "
                                 f"grupo {POLKIT_GROUP}: sudo usermod -aG {POLKIT_GROUP} "
                                 f"$USER")
            elif "password is required" in low or "terminal is required" in low:
                s["fail_msg"] = ("O sudo pediu senha. Instale o pacote .deb ou crie a regra "
                                 "NOPASSWD para /usr/bin/openfortivpn (modo desenvolvimento).")
        elif "error" in low and not s["connected"]:
            self._set_status(line.strip())
        return False

    def _on_exit(self, s, fd, code):
        # o terminal e fechado so aqui, pela sessao dona dele
        try:
            os.close(fd)
        except OSError:
            pass
        if s is not self.sess:
            return False  # sessao antiga, ja liberada pelo watchdog
        self.master = None
        self.proc = None
        if self.otp_win:
            self.otp_win.destroy()
        if s["stopping"]:
            self._finish_session(s.get("stop_msg", "Desconectado"))
            return False

        was_up = s["connected"]
        s["connected"] = False
        action = decide_after_exit(
            was_up=was_up, persistent=s["persistent"], ever_connected=s["ever_connected"],
            auth_failed=s["auth_failed"], otp_prompted=s["otp_prompted"],
            more_links=s["idx"] + 1 < len(s["gws"]))

        if action[0] == "reconnect":
            self._log("Túnel caiu. Reconectando…")
            self._notify("VPN caiu", f"{s['name']}: reconectando…")
            self._set_status(f"Túnel caiu. Reconectando em {action[1]}s…")
            self.timer = GLib.timeout_add_seconds(action[1], self._probe, 0)
        elif action[0] == "next_link":
            self._log(f"Link {s['idx'] + 1} falhou antes da autenticação; tentando o próximo.")
            self._probe(s["idx"] + 1)
        elif action[0] == "retry":
            self._set_status(f"Nenhum link funcionou. Tentando de novo em {action[1]}s…")
            self.timer = GLib.timeout_add_seconds(action[1], self._probe, 0)
        else:
            reason = action[1]
            if reason == "dropped":
                self._notify("VPN caiu", s["name"])
            msg = {
                "dropped": "Conexão caiu.",
                "auth": s.get("fail_msg")
                or "Autenticação recusada: confira usuário, senha ou token.",
                "after_otp": f"Conexão falhou após o token (código {code}). Veja o log.",
            }.get(reason, f"Conexão encerrada (código {code}). Veja o log.")
            self._stop_session(msg)
        return False

    def _stop_session(self, msg):
        """Encerra a sessao: derruba o tunel (se houver) e cancela reconexoes.

        Conectado: Ctrl+C para o cliente fazer logout e restaurar rotas/DNS;
        se nao sair em LOGOUT_TIMEOUT s, fecha o terminal.
        Ainda autenticando (ex.: pedido de token): fecha o terminal na hora.
        Fechar o terminal faz o helper encerrar o cliente (SIGTERM e, se
        preciso, SIGKILL), mesmo ele rodando como root.
        """
        s = self.sess
        if s is None or s.get("stopping"):
            return
        s["stopping"] = True
        s["stop_msg"] = msg
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.proc is None:
            self._finish_session(msg)
            return
        proc = self.proc
        self.btn.set_sensitive(False)
        if s["connected"]:
            self._set_status("Desconectando…")
            self._write("\x03")  # Ctrl+C: logout limpo
            GLib.timeout_add_seconds(LOGOUT_TIMEOUT, self._hangup, proc)
        else:
            self._set_status("Cancelando…")
            self._hangup(proc)
        GLib.timeout_add_seconds(STOP_WATCHDOG, self._stop_watchdog, s)

    def _hangup(self, proc):
        """Pede ao helper que encerre o cliente VPN, mesmo rodando como root.

        Escreve Ctrl+\\ no terminal: o proprio terminal entrega SIGQUIT ao
        grupo em primeiro plano, sem checagem de permissao. O cliente VPN
        ignora esse sinal e o helper o encerra (SIGTERM e, se preciso, SIGKILL).
        """
        if proc is self.proc and proc.poll() is None:
            self._write("\x1c")
        return False

    def _stop_watchdog(self, s):
        """Garantia final: a tela nunca fica presa em "Desconectando…"."""
        if s is self.sess and s["stopping"]:
            self._log("O cliente VPN não confirmou o encerramento a tempo.")
            if self.proc is not None:
                self._hangup(self.proc)
            self.proc = None
            self.master = None   # o fd e fechado pela thread de leitura ao terminar
            self._finish_session("Encerramento não confirmado. Se a rede estiver estranha, "
                                 "desconecte e reconecte o Wi-Fi/cabo.")
        return False

    def _finish_session(self, msg):
        self.sess = None
        self._set_busy(False)
        self._set_status(msg)
        if self.quit_after:
            self.app.quit()

    # --------------------------------------------------------------- OTP --
    def _ask_otp(self, s):
        if not self._alive(s):
            return False
        if self.otp_win:
            self.otp_win.destroy()
        win = Gtk.Window(transient_for=self, modal=True, title="Token",
                         resizable=False, default_width=340)
        self.otp_win = win
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10,
                      margin_top=16, margin_bottom=16, margin_start=16, margin_end=16)
        box.append(Gtk.Label(label=f"{s['name']}\nInsira o token:",
                             xalign=0))
        entry = Gtk.Entry(activates_default=True)
        box.append(entry)
        btns = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        cancel = Gtk.Button(label="Cancelar")
        ok = Gtk.Button(label="Enviar")
        ok.add_css_class("suggested-action")
        btns.append(cancel)
        btns.append(ok)
        box.append(btns)
        win.set_child(box)
        win.set_default_widget(ok)

        sent = {"v": False}

        def send(*_):
            code = entry.get_text().strip()
            if code:
                sent["v"] = True
                self._write(code + "\n")
                self._set_status("Token enviado, aguardando túnel…")
                win.destroy()

        def on_destroy(*_):
            if self.otp_win is win:
                self.otp_win = None
            if not sent["v"] and self._alive(s) and not s["connected"] and self.proc:
                self._stop_session("Cancelado.")

        ok.connect("clicked", send)
        entry.connect("activate", send)
        cancel.connect("clicked", lambda *_: win.destroy())
        win.connect("destroy", on_destroy)
        self._set_status("Aguardando token…")
        self._notify(APP_NAME, f"{s['name']}: insira o token")
        self.present()
        win.present()
        entry.grab_focus()
        return False

    # ------------------------------------------------------------- close --
    def _on_close_request(self, *_):
        if self.tray.available:
            self.set_visible(False)  # some da barra de tarefas, fica so na barra superior
            return True
        self._confirm_quit()
        return True

    def _confirm_quit(self):
        if self.sess is None:
            self.app.quit()
            return
        self.present()
        dialog = Gtk.AlertDialog(message="Fechar vai desconectar a VPN.",
                                 buttons=["Cancelar", "Desconectar e sair"],
                                 cancel_button=0, default_button=1)

        def on_choice(d, res):
            try:
                idx = d.choose_finish(res)
            except GLib.Error:
                idx = 0
            if idx == 1:
                self.quit_after = True
                self._stop_session("Desconectado")

        dialog.choose(self, None, on_choice)


LOGOUT_TIMEOUT = 6    # s para o logout limpo antes de forcar
STOP_WATCHDOG = 15    # s ate liberar a tela mesmo sem confirmacao


# --------------------------------------------------------- autostart ----
AUTOSTART_FILE = os.path.join(os.environ.get("XDG_CONFIG_HOME") or
                              os.path.expanduser("~/.config"),
                              "autostart", f"{APP_ID}.desktop")


def autostart_enabled():
    return os.path.isfile(AUTOSTART_FILE)


def set_autostart(enabled):
    if not enabled:
        if os.path.exists(AUTOSTART_FILE):
            os.remove(AUTOSTART_FILE)
        return
    os.makedirs(os.path.dirname(AUTOSTART_FILE), exist_ok=True)
    with open(AUTOSTART_FILE, "w") as f:
        f.write(f"""[Desktop Entry]
Type=Application
Name={APP_NAME}
Exec=verkomvpn --hidden
Icon={APP_ID}
Terminal=false
X-GNOME-Autostart-enabled=true
""")


class App(Gtk.Application):
    def __init__(self, start_hidden=False):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.start_hidden = start_hidden
        self.icon_name = APP_ID

    def do_startup(self):
        Gtk.Application.do_startup(self)
        theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        theme.add_search_path(ICON_DIR)
        if not theme.has_icon(APP_ID):  # rodando do codigo-fonte
            self.icon_name = "verkomvpn"
        Gtk.Window.set_default_icon_name(self.icon_name)
        self.tray = Tray(None, None)
        if self.tray.available:
            self.hold()  # janela escondida nao encerra o app
        self.win = None

    def do_activate(self):
        first = self.win is None
        if first:
            self.win = VpnWindow(self)
            self.win._update_tray()
            GLib.timeout_add_seconds(5, lambda: self.win._check_updates() and False)
            GLib.timeout_add_seconds(updates.CHECK_INTERVAL, self.win._check_updates)
        if first and self.start_hidden and self.tray.available:
            return  # iniciado com o sistema: fica so na barra superior
        self.win.present()


def _snap(widget, path):
    """Salva o que o widget mostra num PNG (capturas do CI)."""
    gi.require_version("Graphene", "1.0")
    from gi.repository import Graphene
    w, h = widget.get_width(), widget.get_height()
    paintable = Gtk.WidgetPaintable.new(widget)
    snap = Gtk.Snapshot.new()
    paintable.snapshot(snap, w, h)
    node = snap.to_node()
    if node is None:
        raise RuntimeError(f"nada desenhado em {path}")
    texture = widget.get_native().get_renderer().render_texture(
        node, Graphene.Rect().init(0, 0, w, h))
    texture.save_to_png(path)


def screenshots(out):
    """Abre a janela com conexoes de exemplo e salva capturas nos dois temas.

    Roda no CI (xvfb). Nao usa a bandeja nem o chaveiro e nao conecta em nada.
    """
    os.makedirs(out, exist_ok=True)

    class NoTray:
        available = False
        on_activate = on_menu = None

        def update(self, *a, **k):
            pass

    app = Gtk.Application(application_id=APP_ID + ".Capturas",
                          flags=Gio.ApplicationFlags.NON_UNIQUE)
    result = {"rc": 1}

    def activate(a):
        Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).add_search_path(ICON_DIR)
        a.tray = NoTray()
        w = VpnWindow(a)
        for name, n, persist in (("Prefeitura Exemplo", 3, True), ("Hospital Central", 1, False),
                                 ("Escritório Matriz", 2, False), ("Cliente Demonstração", 1, True)):
            w._profiles()[name] = {"gateways": [f"vpn{i}.exemplo.com:{4443 + i}" for i in range(n)],
                                   "user": "usuario", "persistent": persist}
        w.cfg["last"] = "Prefeitura Exemplo"
        w._reload_list("Prefeitura Exemplo")
        w.pw_entry.set_text("senha-exemplo")
        w.present()
        steps = []
        for mode, tag in (("light", "claro"), ("dark", "escuro")):
            steps += [
                lambda mode=mode: w.theme.apply(mode),
                lambda tag=tag: _snap(w, os.path.join(out, f"{tag}-1-desconectado.png")),
                lambda: (setattr(w, "sess", {"name": "Prefeitura Exemplo", "connected": True}),
                         w._set_busy(True),
                         w._set_status("✅ Conectado — Prefeitura Exemplo (link 1)")),
                lambda tag=tag: _snap(w, os.path.join(out, f"{tag}-2-conectado.png")),
                lambda: (setattr(w, "sess", None), w._set_busy(False),
                         setattr(w, "editor", w._edit_profile("Prefeitura Exemplo"))),
                lambda tag=tag: _snap(w.editor, os.path.join(out, f"{tag}-3-editar.png")),
                lambda: w.editor.destroy(),
            ]

        def run_next():
            try:
                steps.pop(0)()
            except Exception:      # noqa: BLE001 - registra e encerra com erro
                import traceback
                traceback.print_exc()
                a.quit()
                return False
            if steps:
                return True
            result["rc"] = 0
            print("capturas salvas em", out)
            a.quit()
            return False

        GLib.timeout_add(700, run_next)

    app.connect("activate", activate)
    app.run([])
    return result["rc"]


def main(argv=None):
    import sys
    argv = list(sys.argv if argv is None else argv)
    if "--screenshots" in argv:
        return screenshots(argv[argv.index("--screenshots") + 1])
    hidden = "--hidden" in argv
    argv = [a for a in argv if a != "--hidden"]
    if "--version" in argv:
        print(f"{APP_NAME} {__version__}")
        return 0
    return App(start_hidden=hidden).run(argv)


if __name__ == "__main__":
    raise SystemExit(main())


def _os_name():
    try:
        with open("/etc/os-release") as f:
            info = dict(line.rstrip().split("=", 1) for line in f if "=" in line)
        return info.get("PRETTY_NAME", "Linux").strip('"') + f" ({os.uname().release})"
    except OSError:
        return None
