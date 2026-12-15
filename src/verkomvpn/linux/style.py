"""Visual do VerkomVPN no GTK4: o mesmo do Windows, com as cores de ..theme."""
from gi.repository import Gdk, Gio, Gtk

from .. import theme

CSS = """
window.verkom, window.verkom .root { background-color: %(bg)s; color: %(text)s; }
window.verkom headerbar { background: %(bg)s; box-shadow: none; border-bottom: none; color: %(text)s; }
window.verkom .app-title { font-size: 15pt; font-weight: 600; }
window.verkom .section { font-size: 11pt; font-weight: 600; }
window.verkom .muted, window.verkom .status { color: %(muted)s; }
window.verkom .hint { color: %(muted)s; padding: 24px; }
window.verkom .error { color: %(error)s; }
window.verkom .card { background: %(card)s; border: 1px solid %(border)s; border-radius: 12px;
                      box-shadow: none; color: %(text)s; }
window.verkom .pill { border-radius: 11px; padding: 3px 10px; font-weight: 600; font-size: 9pt; }
window.verkom .pill.off  { background: %(pill_off_bg)s;  color: %(pill_off_fg)s; }
window.verkom .pill.busy { background: %(pill_busy_bg)s; color: %(pill_busy_fg)s; }
window.verkom .pill.on   { background: %(pill_on_bg)s;   color: %(pill_on_fg)s; }

window.verkom entry, window.verkom spinbutton, window.verkom passwordentry {
    background: %(input_bg)s; border: 1px solid %(input_border)s; border-radius: 8px;
    min-height: 32px; box-shadow: none; outline: none; color: %(text)s; }
window.verkom entry:focus-within, window.verkom spinbutton:focus-within,
window.verkom passwordentry:focus-within { border-color: %(brand)s; }
window.verkom entry:disabled, window.verkom passwordentry:disabled { background: %(input_disabled)s; color: %(faint)s; }
window.verkom entry selection, window.verkom text selection { background: %(selection_text_bg)s; color: %(text)s; }

window.verkom button.small { padding: 2px 10px; font-size: 9pt; min-height: 26px; border-radius: 8px;
    border: 1px solid %(input_border)s; background: %(card)s; color: %(text)s; box-shadow: none; }
window.verkom button.small:hover { background: %(hover)s; }
window.verkom button.small:disabled { color: %(faint)s; background: %(input_disabled)s; border-color: %(border)s; }
window.verkom button.small-danger:hover { color: %(danger_fg)s; background: %(danger_bg)s; border-color: %(danger_border)s; }
window.verkom button.primary { background: %(brand)s; color: white; font-weight: 600; font-size: 11pt;
    min-height: 42px; border-radius: 8px; border: none; box-shadow: none; }
window.verkom button.primary:hover { background: %(brand_hover)s; }
window.verkom button.primary.stop { background: %(stop_bg)s; }
window.verkom button.primary.stop:hover { background: %(stop_hover)s; }
window.verkom button.secondary { border-radius: 8px; border: 1px solid %(input_border)s; background: %(card)s;
    color: %(text)s; box-shadow: none; min-height: 32px; padding: 0 14px; }
window.verkom button.secondary:hover { background: %(hover)s; }
window.verkom button.icon-btn { min-width: 28px; min-height: 28px; padding: 2px; border-radius: 6px;
    background: transparent; border: none; box-shadow: none; color: %(muted)s; }
window.verkom button.icon-btn:hover { background: %(hover)s; color: %(text)s; }
window.verkom button.icon-btn:disabled { color: %(border)s; }
window.verkom checkbutton { color: %(text)s; }

window.verkom list.profiles { background: transparent; }
window.verkom list.profiles > row { border-radius: 8px; padding: 8px 12px 8px 16px; margin: 2px 0;
    border: 1px solid transparent; background: transparent; outline: none; }
window.verkom list.profiles > row:hover { background: %(hover)s; }
window.verkom list.profiles > row:selected { background: %(selected_bg)s; border-color: %(selected_border)s;
    box-shadow: inset 4px 0 0 0 %(brand)s; }
window.verkom list.profiles > row .row-title { font-weight: 600; font-size: 10.5pt; color: %(text)s; }
window.verkom list.profiles > row .row-sub { font-size: 9pt; color: %(muted)s; }
window.verkom list.profiles > row:disabled .row-title { color: %(faint)s; }
window.verkom list.profiles > row:disabled .row-sub { color: %(faint)s; }
window.verkom list.profiles > row.active:disabled .row-title { color: %(text)s; }
window.verkom list.profiles > row.active:disabled .row-sub { color: %(muted)s; }
window.verkom .dot-on { color: %(dot_on)s; }
window.verkom .dot-busy { color: %(dot_busy)s; }
window.verkom .link-badge { color: %(muted)s; font-size: 9pt; min-width: 64px; }

window.verkom textview.log, window.verkom textview.log text { background: %(log_bg)s; color: %(text)s;
    font-family: monospace; font-size: 9pt; }
window.verkom .log-frame { border: 1px solid %(input_border)s; border-radius: 8px; }
window.verkom expander title { color: %(muted)s; }
window.verkom .update-bar { background: %(info_bg)s; border: 1px solid %(info_border)s; border-radius: 10px; }
window.verkom scrolledwindow, window.verkom viewport { background: transparent; }
"""


class ThemeManager:
    """Aplica claro/escuro/automatico e acompanha o sistema no modo automatico."""

    def __init__(self, on_change=None):
        self.mode = "system"
        self.dark = False
        self.on_change = on_change
        self.provider = Gtk.CssProvider()
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display, self.provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        self.gsettings = None
        try:
            src = Gio.SettingsSchemaSource.get_default()
            schema = src.lookup("org.gnome.desktop.interface", True) if src else None
            if schema is not None and schema.has_key("color-scheme"):
                self.gsettings = Gio.Settings.new("org.gnome.desktop.interface")
                self.gsettings.connect("changed::color-scheme", self._system_changed)
        except Exception:      # noqa: BLE001 - sem GNOME: segue so com a escolha manual
            self.gsettings = None

    def system_dark(self):
        if self.gsettings is not None:
            try:
                return self.gsettings.get_string("color-scheme") == "prefer-dark"
            except Exception:  # noqa: BLE001
                pass
        settings = Gtk.Settings.get_default()
        name = (settings.get_property("gtk-theme-name") or "") if settings else ""
        return name.lower().endswith("-dark")

    def _system_changed(self, *_):
        if self.mode == "system":
            self.apply(self.mode)

    def apply(self, mode):
        self.mode = mode if mode in ("system", "light", "dark") else "system"
        self.dark = self.system_dark() if self.mode == "system" else self.mode == "dark"
        settings = Gtk.Settings.get_default()
        if settings is not None:   # menus, popovers e dialogos do GTK no mesmo tema
            try:
                settings.set_property("gtk-application-prefer-dark-theme", self.dark)
            except TypeError:
                pass
        css = CSS % theme.palette(self.dark)
        if hasattr(self.provider, "load_from_string"):
            self.provider.load_from_string(css)
        else:
            self.provider.load_from_data(css, -1)
        if self.on_change:
            self.on_change(self.dark)
        return self.dark
