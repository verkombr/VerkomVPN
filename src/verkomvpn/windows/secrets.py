"""Senhas do VerkomVPN no Windows, por usuario do Windows.

1. Gerenciador de Credenciais (CredWriteW/CredReadW chamados direto, senha em
   UTF-16). Depois de gravar, le de volta para conferir.
2. Se o Windows recusar (politica da empresa, perfil temporario...), a senha vai
   para %APPDATA%\\VerkomVPN\\senhas.dat criptografada com DPAPI (CryptProtectData):
   so o mesmo usuario do Windows, nesta maquina, consegue abrir.

Nenhuma das duas formas grava a senha em texto puro, e erros nunca levam a senha.
"""
import base64
import ctypes
import json
import os
from ctypes import wintypes

TARGET = "VerkomVPN:{}"
ERROR_NOT_FOUND = 1168
CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
CRYPTPROTECT_UI_FORBIDDEN = 0x1
ENTROPY = b"VerkomVPN senha v1"


class PasswordError(Exception):
    pass


# ---------------------------------------------------------- Credenciais ----
class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]


class _CREDENTIALW(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", _FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]


def _winerror(what):
    code = ctypes.get_last_error()
    return PasswordError(f"{what}: erro {code} ({ctypes.FormatError(code).strip()})")


class CredentialStore:
    name = "Gerenciador de Credenciais"

    def __init__(self):
        adv = ctypes.WinDLL("advapi32", use_last_error=True)
        self._write = adv.CredWriteW
        self._write.argtypes = [ctypes.POINTER(_CREDENTIALW), wintypes.DWORD]
        self._write.restype = wintypes.BOOL
        self._read = adv.CredReadW
        self._read.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                               ctypes.POINTER(ctypes.POINTER(_CREDENTIALW))]
        self._read.restype = wintypes.BOOL
        self._delete = adv.CredDeleteW
        self._delete.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        self._delete.restype = wintypes.BOOL
        self._free = adv.CredFree
        self._free.argtypes = [ctypes.c_void_p]
        self._free.restype = None

    def get(self, key):
        p = ctypes.POINTER(_CREDENTIALW)()
        if not self._read(TARGET.format(key), CRED_TYPE_GENERIC, 0, ctypes.byref(p)):
            if ctypes.get_last_error() == ERROR_NOT_FOUND:
                return None
            raise _winerror("ler a senha salva")
        try:
            c = p.contents
            raw = ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize)
        finally:
            self._free(p)
        return decode_blob(raw)

    def set(self, key, pw):
        data = pw.encode("utf-16-le")
        buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
        cred = _CREDENTIALW()
        cred.Type = CRED_TYPE_GENERIC
        cred.TargetName = TARGET.format(key)
        cred.Comment = "VerkomVPN"
        cred.CredentialBlobSize = len(data)
        cred.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte))
        cred.Persist = CRED_PERSIST_LOCAL_MACHINE
        cred.UserName = key
        if not self._write(ctypes.byref(cred), 0):
            raise _winerror("salvar a senha")

    def clear(self, key):
        if not self._delete(TARGET.format(key), CRED_TYPE_GENERIC, 0):
            if ctypes.get_last_error() != ERROR_NOT_FOUND:
                raise _winerror("apagar a senha salva")


def decode_blob(raw):
    """Senhas gravadas por versoes antigas (pywin32) tambem sao UTF-16."""
    if not raw:
        return ""
    if len(raw) % 2 == 0:
        try:
            return raw.decode("utf-16-le")
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", errors="replace")


# ---------------------------------------------------------------- DPAPI ----
class _BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data):
    buf = ctypes.create_string_buffer(data, len(data))
    return _BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


class DpapiStore:
    name = "arquivo protegido (DPAPI)"

    def __init__(self, path=None):
        self.path = path or os.path.join(
            os.environ.get("APPDATA") or os.path.expanduser("~"), "VerkomVPN", "senhas.dat")
        c32 = ctypes.WinDLL("crypt32", use_last_error=True)
        self._protect = c32.CryptProtectData
        self._unprotect = c32.CryptUnprotectData
        for f in (self._protect, self._unprotect):
            f.restype = wintypes.BOOL
        self._local_free = ctypes.WinDLL("kernel32", use_last_error=True).LocalFree
        self._local_free.argtypes = [ctypes.c_void_p]

    def _crypt(self, fn, data, what):
        inp, _keep1 = _blob(data)
        ent, _keep2 = _blob(ENTROPY)
        out = _BLOB()
        if not fn(ctypes.byref(inp), None, ctypes.byref(ent), None, None,
                  CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out)):
            raise _winerror(what)
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            self._local_free(out.pbData)

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _save(self, data):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, self.path)

    def get(self, key):
        enc = self._load().get(key)
        if not enc:
            return None
        raw = self._crypt(self._unprotect, base64.b64decode(enc), "abrir a senha protegida")
        return raw.decode("utf-8")

    def set(self, key, pw):
        data = self._load()
        enc = self._crypt(self._protect, pw.encode("utf-8"), "proteger a senha")
        data[key] = base64.b64encode(enc).decode("ascii")
        self._save(data)

    def clear(self, key):
        data = self._load()
        if data.pop(key, None) is not None:
            self._save(data)


# ------------------------------------------------------------ fachada ------
class Passwords:
    """get/set/clear por nome da conexao. set devolve onde guardou."""

    available = True

    def __init__(self, stores=None, log=None):
        self.stores = stores if stores is not None else self._default_stores()
        self.log = log or (lambda _msg: None)
        self.last_error = None

    @staticmethod
    def _default_stores():
        stores = []
        for cls in (CredentialStore, DpapiStore):
            try:
                stores.append(cls())
            except (OSError, AttributeError):
                pass
        return stores

    def get(self, profile, user=None):
        for s in self.stores:
            try:
                pw = s.get(profile)
            except (PasswordError, OSError, ValueError) as e:
                self.log(f"Senha salva: {e}")
                continue
            if pw:
                return pw
        return None

    def set(self, profile, pw):
        """Salva e confere. Levanta PasswordError se nenhum lugar aceitar."""
        if not pw:
            self.clear(profile)
            return None
        errors = []
        for i, s in enumerate(self.stores):
            try:
                s.set(profile, pw)
                if s.get(profile) != pw:
                    raise PasswordError("a senha gravada não confere ao ler de volta")
            except (PasswordError, OSError, ValueError) as e:
                errors.append(f"{s.name}: {e}")
                continue
            for other in self.stores[i + 1:]:   # nao deixar copia antiga em outro lugar
                try:
                    other.clear(profile)
                except (PasswordError, OSError, ValueError):
                    pass
            if errors:
                self.log("Senha salva em " + s.name + " (" + "; ".join(errors) + ")")
            self.last_error = None
            return s.name
        self.last_error = "; ".join(errors) or "nenhum armazenamento disponível"
        raise PasswordError(self.last_error)

    def clear(self, profile):
        for s in self.stores:
            try:
                s.clear(profile)
            except (PasswordError, OSError, ValueError) as e:
                self.log(f"Senha salva: {e}")


def selftest():
    """Grava, le e apaga uma senha de teste em cada armazenamento."""
    key = "__autoteste__"
    pw = "Sénha 123!@# ção"
    results = {}
    for s in Passwords._default_stores():
        try:
            s.set(key, pw)
            ok = s.get(key) == pw
            s.clear(key)
            ok = ok and s.get(key) is None
            results[s.name] = "ok" if ok else "NÃO confere"
        except (PasswordError, OSError) as e:
            results[s.name] = f"erro: {e}"
    return results
