"""Icone na barra superior via StatusNotifierItem + dbusmenu (D-Bus).

No GNOME aparece pela extensao AppIndicator (ativa por padrao no Ubuntu);
KDE, XFCE, Cinnamon etc. suportam nativamente. Nao depende de GTK3.
"""
import os

import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

from .paths import ICON_DIR

SNI_XML = """<node><interface name="org.kde.StatusNotifierItem">
 <property name="Category" type="s" access="read"/>
 <property name="Id" type="s" access="read"/>
 <property name="Title" type="s" access="read"/>
 <property name="Status" type="s" access="read"/>
 <property name="IconName" type="s" access="read"/>
 <property name="IconThemePath" type="s" access="read"/>
 <property name="IconPixmap" type="a(iiay)" access="read"/>
 <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
 <property name="ItemIsMenu" type="b" access="read"/>
 <property name="Menu" type="o" access="read"/>
 <method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
 <method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
 <method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
 <method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
 <signal name="NewIcon"/><signal name="NewToolTip"/><signal name="NewTitle"/>
 <signal name="NewStatus"><arg type="s"/></signal>
</interface></node>"""

MENU_XML = """<node><interface name="com.canonical.dbusmenu">
 <property name="Version" type="u" access="read"/>
 <property name="TextDirection" type="s" access="read"/>
 <property name="Status" type="s" access="read"/>
 <property name="IconThemePath" type="as" access="read"/>
 <method name="GetLayout"><arg type="i" direction="in"/><arg type="i" direction="in"/>
  <arg type="as" direction="in"/><arg type="u" direction="out"/>
  <arg type="(ia{sv}av)" direction="out"/></method>
 <method name="GetGroupProperties"><arg type="ai" direction="in"/><arg type="as" direction="in"/>
  <arg type="a(ia{sv})" direction="out"/></method>
 <method name="GetProperty"><arg type="i" direction="in"/><arg type="s" direction="in"/>
  <arg type="v" direction="out"/></method>
 <method name="Event"><arg type="i" direction="in"/><arg type="s" direction="in"/>
  <arg type="v" direction="in"/><arg type="u" direction="in"/></method>
 <method name="EventGroup"><arg type="a(isvu)" direction="in"/><arg type="ai" direction="out"/></method>
 <method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
 <method name="AboutToShowGroup"><arg type="ai" direction="in"/><arg type="ai" direction="out"/>
  <arg type="ai" direction="out"/></method>
 <signal name="ItemsPropertiesUpdated"><arg type="a(ia{sv})"/><arg type="a(ias)"/></signal>
 <signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>
 <signal name="ItemActivationRequested"><arg type="i"/><arg type="u"/></signal>
</interface></node>"""

WATCHER = "org.kde.StatusNotifierWatcher"


def _load_pixmaps(path):
    """PNG -> lista (w, h, ARGB big-endian) para IconPixmap."""
    try:
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf
    except (ValueError, ImportError):
        return []
    out = []
    for size in (22, 32, 48):
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file_at_size(path, size, size)
        except GLib.Error:
            return []
        if not pb.get_has_alpha():
            pb = pb.add_alpha(False, 0, 0, 0)
        w, h, rs = pb.get_width(), pb.get_height(), pb.get_rowstride()
        px = pb.get_pixels()
        argb = bytearray()
        for y in range(h):
            row = px[y * rs: y * rs + w * 4]
            for x in range(0, w * 4, 4):
                r, g, b, a = row[x:x + 4]
                argb += bytes((a, r, g, b))
        out.append((w, h, bytes(argb)))
    return out


class Tray:
    def __init__(self, on_activate, on_menu):
        self.on_activate = on_activate
        self.on_menu = on_menu
        self.icon = "verkomvpn-off"
        self.tip = ("VerkomVPN", "Desconectado")
        self.items = []
        self.rev = 1
        self._pixcache = {}
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        try:
            self.available = self.bus.call_sync(
                "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                "NameHasOwner", GLib.Variant("(s)", (WATCHER,)), GLib.VariantType("(b)"),
                Gio.DBusCallFlags.NONE, -1, None).unpack()[0]
        except GLib.Error:
            self.available = False
        if not self.available:
            return
        sni = Gio.DBusNodeInfo.new_for_xml(SNI_XML).interfaces[0]
        menu = Gio.DBusNodeInfo.new_for_xml(MENU_XML).interfaces[0]
        self.bus.register_object("/StatusNotifierItem", sni, self._sni_call, self._sni_prop, None)
        self.bus.register_object("/MenuBar", menu, self._menu_call, self._menu_prop, None)
        Gio.bus_own_name_on_connection(self.bus, self.name, Gio.BusNameOwnerFlags.NONE,
                                       None, None)
        # registra (e re-registra se o gnome-shell reiniciar)
        Gio.bus_watch_name_on_connection(self.bus, WATCHER, Gio.BusNameWatcherFlags.NONE,
                                         lambda *_: self._register(), None)

    def _register(self):
        self.bus.call(WATCHER, "/StatusNotifierWatcher", WATCHER, "RegisterStatusNotifierItem",
                      GLib.Variant("(s)", (self.name,)), None, Gio.DBusCallFlags.NONE,
                      -1, None, None, None)

    def _emit(self, path, iface, signal_name, params=None):
        try:
            self.bus.emit_signal(None, path, iface, signal_name, params)
        except GLib.Error:
            pass

    def update(self, icon, title, text, items):
        if not self.available:
            return
        if icon != self.icon:
            self.icon = icon
            self._emit("/StatusNotifierItem", "org.kde.StatusNotifierItem", "NewIcon")
        if (title, text) != self.tip:
            self.tip = (title, text)
            self._emit("/StatusNotifierItem", "org.kde.StatusNotifierItem", "NewToolTip")
        if items != self.items:
            self.items = items
            self.rev += 1
            self._emit("/MenuBar", "com.canonical.dbusmenu", "LayoutUpdated",
                       GLib.Variant("(ui)", (self.rev, 0)))

    # --- StatusNotifierItem
    def _sni_prop(self, _c, _s, _p, _i, prop):
        if prop == "IconPixmap":
            if self.icon not in self._pixcache:
                self._pixcache[self.icon] = _load_pixmaps(
                    os.path.join(ICON_DIR, self.icon + ".png"))
            return GLib.Variant("a(iiay)", self._pixcache[self.icon])
        return {
            "Category": GLib.Variant("s", "Communications"),
            "Id": GLib.Variant("s", "verkomvpn"),
            "Title": GLib.Variant("s", "VerkomVPN"),
            "Status": GLib.Variant("s", "Active"),
            "IconName": GLib.Variant("s", self.icon),
            "IconThemePath": GLib.Variant("s", ICON_DIR),
            "ToolTip": GLib.Variant("(sa(iiay)ss)", ("", [], *self.tip)),
            "ItemIsMenu": GLib.Variant("b", False),
            "Menu": GLib.Variant("o", "/MenuBar"),
        }.get(prop)

    def _sni_call(self, _c, _s, _p, _i, method, _params, inv):
        if method in ("Activate", "SecondaryActivate"):
            GLib.idle_add(self.on_activate)
        inv.return_value(None)

    # --- dbusmenu
    # Itens: {"id", "label", "enabled", "separator", "children": [...]}.
    # O id 0 e a raiz; itens com "children" viram submenu.
    def _item_props(self, it):
        if it.get("separator"):
            return {"type": GLib.Variant("s", "separator")}
        props = {"label": GLib.Variant("s", it["label"]),
                 "enabled": GLib.Variant("b", it.get("enabled", True))}
        if it.get("children"):
            props["children-display"] = GLib.Variant("s", "submenu")
        return props

    def _node(self, it, depth):
        kids = []
        if depth != 0:
            kids = [self._node(c, depth - 1) for c in it.get("children", [])]
        return GLib.Variant("(ia{sv}av)", (it["id"], self._item_props(it), kids))

    def _root(self):
        return {"id": 0, "label": "", "children": self.items}

    def _menu_prop(self, _c, _s, _p, _i, prop):
        return {"Version": GLib.Variant("u", 3),
                "TextDirection": GLib.Variant("s", "ltr"),
                "Status": GLib.Variant("s", "normal"),
                "IconThemePath": GLib.Variant("as", [])}.get(prop)

    def _menu_call(self, _c, _s, _p, _i, method, params, inv):
        if method == "GetLayout":
            parent_id, depth, _names = params.unpack()
            node = find_item(self._root(), parent_id) or self._root()
            props = {"children-display": GLib.Variant("s", "submenu")}
            kids = [self._node(c, depth - 1 if depth > 0 else -1)
                    for c in node.get("children", [])] if depth != 0 else []
            inv.return_value(GLib.Variant("(u(ia{sv}av))",
                                          (self.rev, (node["id"], props, kids))))
        elif method == "GetGroupProperties":
            ids = params.unpack()[0]
            res = [(it["id"], self._item_props(it)) for it in flatten_items(self.items)
                   if not ids or it["id"] in ids]
            inv.return_value(GLib.Variant("(a(ia{sv}))", (res,)))
        elif method == "GetProperty":
            item_id, name = params.unpack()
            it = find_item(self._root(), item_id)
            val = self._item_props(it).get(name) if it and item_id else None
            inv.return_value(GLib.Variant("(v)", (val or GLib.Variant("s", ""),)))
        elif method == "Event":
            item_id, event = params.unpack()[:2]
            if event == "clicked":
                GLib.idle_add(self.on_menu, item_id)
            inv.return_value(None)
        elif method == "EventGroup":
            for item_id, event, _d, _t in params.unpack()[0]:
                if event == "clicked":
                    GLib.idle_add(self.on_menu, item_id)
            inv.return_value(GLib.Variant("(ai)", ([],)))
        elif method == "AboutToShow":
            inv.return_value(GLib.Variant("(b)", (False,)))
        elif method == "AboutToShowGroup":
            inv.return_value(GLib.Variant("(aiai)", ([], [])))
        else:
            inv.return_value(None)


def flatten_items(items):
    for it in items:
        yield it
        yield from flatten_items(it.get("children", []))


def find_item(root, item_id):
    if root["id"] == item_id:
        return root
    return next((it for it in flatten_items(root.get("children", []))
                 if it["id"] == item_id), None)


MENU_SHOW, MENU_STATUS, MENU_DISCONNECT, MENU_QUIT = 1, 2, 4, 5
MENU_CONNECT_LAST, MENU_CONNECT_SUB, MENU_UPDATE = 7, 8, 9
MENU_PROFILE_BASE = 1000   # 1000 + indice = conectar a essa conexao

