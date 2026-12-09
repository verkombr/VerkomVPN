"""Senhas no Gerenciador de Credenciais do Windows (por usuario do Windows)."""
import pywintypes
import win32cred

TARGET = "VerkomVPN:{}"


class Passwords:
    available = True

    def get(self, profile, user=None):
        try:
            cred = win32cred.CredRead(TARGET.format(profile), win32cred.CRED_TYPE_GENERIC, 0)
        except pywintypes.error:
            return None
        blob = cred.get("CredentialBlob")
        if isinstance(blob, bytes):
            return blob.decode("utf-16-le", errors="replace")
        return blob

    def set(self, profile, pw):
        if not pw:
            self.clear(profile)
            return
        win32cred.CredWrite({
            "Type": win32cred.CRED_TYPE_GENERIC,
            "TargetName": TARGET.format(profile),
            "UserName": profile,
            "CredentialBlob": pw,
            "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
            "Comment": "VerkomVPN",
        }, 0)

    def clear(self, profile):
        try:
            win32cred.CredDelete(TARGET.format(profile), win32cred.CRED_TYPE_GENERIC, 0)
        except pywintypes.error:
            pass
