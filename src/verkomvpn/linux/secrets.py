"""Senhas no chaveiro do sistema (GNOME Keyring / KWallet via libsecret).

Sem chaveiro disponivel, nada e salvo: a senha e pedida a cada conexao.
"""
import gi
from gi.repository import GLib

try:
    gi.require_version("Secret", "1")
    from gi.repository import Secret

    SCHEMA_PROFILE = Secret.Schema.new(
        "br.verkom.vpn.profile", Secret.SchemaFlags.NONE,
        {"profile": Secret.SchemaAttributeType.STRING})
    # esquema da primeira versao (senha por usuario), so leitura
    SCHEMA_USER = Secret.Schema.new(
        "br.verkom.vpn", Secret.SchemaFlags.NONE,
        {"user": Secret.SchemaAttributeType.STRING})
except (ValueError, ImportError):
    Secret = None


class Passwords:
    available = Secret is not None

    @staticmethod
    def _call(fn, *args):
        try:
            return fn(*args)
        except GLib.Error:
            return None

    def get(self, profile, user=None):
        if not Secret:
            return None
        pw = self._call(Secret.password_lookup_sync, SCHEMA_PROFILE,
                        {"profile": profile}, None)
        if not pw and user:
            pw = self._call(Secret.password_lookup_sync, SCHEMA_USER, {"user": user}, None)
        return pw

    def set(self, profile, pw):
        if not Secret:
            return
        if not pw:
            self.clear(profile)
            return
        self._call(Secret.password_store_sync, SCHEMA_PROFILE, {"profile": profile},
                   Secret.COLLECTION_DEFAULT, f"VerkomVPN: {profile}", pw, None)

    def clear(self, profile):
        if Secret:
            self._call(Secret.password_clear_sync, SCHEMA_PROFILE, {"profile": profile}, None)
