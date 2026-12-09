"""Named pipe com I/O sobreposto (overlapped), para ler e escrever ao mesmo tempo.

No Windows, I/O sincrono no mesmo handle e serializado: uma leitura bloqueada
numa thread trava a escrita em outra. Por isso tudo aqui e overlapped.
"""
import threading

import pywintypes
import win32event
import win32file
import win32pipe
import win32security
import winerror

PIPE_NAME = r"\\.\pipe\VerkomVPN"

# SYSTEM e Administradores: tudo. Usuarios interativos (logados na maquina):
# ler e escrever. Rede e outros: nada.
PIPE_DACL = "D:P(A;;GA;;;SY)(A;;GA;;;BA)(A;;GRGW;;;IU)"
# O servico cria o pipe com dono SYSTEM. O app confere o dono antes de enviar
# qualquer coisa: um programa comum nao consegue criar um pipe com dono SYSTEM,
# entao nao consegue se passar pelo servico para receber a senha.
SYSTEM_SID = "S-1-5-18"

FILE_FLAG_FIRST_PIPE_INSTANCE = 0x00080000
PIPE_REJECT_REMOTE_CLIENTS = 0x00000008
BUFSIZE = 65536

_EOF_ERRORS = {
    winerror.ERROR_BROKEN_PIPE,
    winerror.ERROR_PIPE_NOT_CONNECTED,
    winerror.ERROR_OPERATION_ABORTED,
    winerror.ERROR_INVALID_HANDLE,
    winerror.ERROR_NO_DATA,
}


class PipeClosed(Exception):
    pass


class OverlappedPipe:
    def __init__(self, handle):
        self.h = handle
        self._rev = win32event.CreateEvent(None, True, False, None)
        self._wev = win32event.CreateEvent(None, True, False, None)
        self._wlock = threading.Lock()
        self.closed = False

    def read(self, size=BUFSIZE):
        """Devolve bytes; b"" quando o outro lado fecha."""
        ov = pywintypes.OVERLAPPED()
        ov.hEvent = self._rev
        buf = win32file.AllocateReadBuffer(size)
        try:
            win32file.ReadFile(self.h, buf, ov)
            n = win32file.GetOverlappedResult(self.h, ov, True)
        except pywintypes.error as e:
            if e.winerror in _EOF_ERRORS or self.closed:
                return b""
            raise
        return bytes(buf[:n])

    def write(self, data):
        with self._wlock:
            if self.closed:
                raise PipeClosed()
            ov = pywintypes.OVERLAPPED()
            ov.hEvent = self._wev
            try:
                win32file.WriteFile(self.h, data, ov)
                win32file.GetOverlappedResult(self.h, ov, True)
            except pywintypes.error as e:
                if e.winerror in _EOF_ERRORS:
                    raise PipeClosed() from None
                raise

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            win32file.CancelIoEx(self.h, None)
        except (AttributeError, pywintypes.error):
            pass
        try:
            win32file.CloseHandle(self.h)
        except pywintypes.error:
            pass


# ------------------------------------------------------------- servidor ----
def create_server(owner_system=True):
    """Cria o pipe do servico (uma instancia; recusa clientes de rede).

    owner_system=False so no autoteste, que nao roda como SYSTEM.
    """
    sddl = ("O:SY" if owner_system else "") + PIPE_DACL
    sa = win32security.SECURITY_ATTRIBUTES()
    sa.SECURITY_DESCRIPTOR = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        sddl, win32security.SDDL_REVISION_1)
    sa.bInheritHandle = False
    return win32pipe.CreateNamedPipe(
        PIPE_NAME,
        win32pipe.PIPE_ACCESS_DUPLEX | win32file.FILE_FLAG_OVERLAPPED | FILE_FLAG_FIRST_PIPE_INSTANCE,
        win32pipe.PIPE_TYPE_BYTE | win32pipe.PIPE_READMODE_BYTE | win32pipe.PIPE_WAIT
        | PIPE_REJECT_REMOTE_CLIENTS,
        1, BUFSIZE, BUFSIZE, 0, sa)


def wait_client(handle, stop_event):
    """Espera um app conectar. False se o servico estiver parando."""
    ev = win32event.CreateEvent(None, True, False, None)
    ov = pywintypes.OVERLAPPED()
    ov.hEvent = ev
    try:
        rc = win32pipe.ConnectNamedPipe(handle, ov)
    except pywintypes.error as e:
        if e.winerror == winerror.ERROR_PIPE_CONNECTED:
            return True
        raise
    if rc == winerror.ERROR_PIPE_CONNECTED:
        return True
    if rc == winerror.ERROR_IO_PENDING:
        which = win32event.WaitForMultipleObjects([ev, stop_event], False, win32event.INFINITE)
        if which == win32event.WAIT_OBJECT_0:
            win32file.GetOverlappedResult(handle, ov, False)
            return True
        try:
            win32file.CancelIoEx(handle, ov)
        except (AttributeError, pywintypes.error):
            pass
        return False
    return True


def disconnect_client(handle):
    try:
        win32file.FlushFileBuffers(handle)
    except pywintypes.error:
        pass
    try:
        win32pipe.DisconnectNamedPipe(handle)
    except pywintypes.error:
        pass


# -------------------------------------------------------------- cliente ----
class ServiceUnavailable(OSError):
    pass


def pipe_owner_sid(handle):
    sd = win32security.GetSecurityInfo(handle, win32security.SE_KERNEL_OBJECT,
                                       win32security.OWNER_SECURITY_INFORMATION)
    return win32security.ConvertSidToStringSid(sd.GetSecurityDescriptorOwner())


def connect_client(timeout_ms=3000, attempts=5, verify_owner=True):
    """Conecta ao servico. Entre uma sessao e outra o pipe fica ocupado por um
    instante (o servico esta se preparando para o proximo app): tenta de novo.

    Com verify_owner, recusa o pipe se o dono nao for SYSTEM (outro programa
    tentando se passar pelo servico)."""
    last = None
    for _ in range(attempts):
        try:
            win32pipe.WaitNamedPipe(PIPE_NAME, timeout_ms)
            h = win32file.CreateFile(
                PIPE_NAME, win32file.GENERIC_READ | win32file.GENERIC_WRITE, 0, None,
                win32file.OPEN_EXISTING, win32file.FILE_FLAG_OVERLAPPED, None)
            if verify_owner:
                try:
                    owner = pipe_owner_sid(h)
                except pywintypes.error:
                    owner = None
                if owner != SYSTEM_SID:
                    win32file.CloseHandle(h)
                    raise ServiceUnavailable(
                        "Por segurança, a conexão foi recusada: quem respondeu não é o "
                        f"serviço do VerkomVPN (dono {owner}). Reinicie o computador; "
                        "se continuar, reinstale o VerkomVPN.")
            return OverlappedPipe(h)
        except pywintypes.error as e:
            last = e
            if e.winerror == winerror.ERROR_FILE_NOT_FOUND:
                raise ServiceUnavailable("O serviço VerkomVPN não está em execução. "
                                         "Reinstale o VerkomVPN ou inicie o serviço.") from None
            if e.winerror not in (winerror.ERROR_PIPE_BUSY, winerror.ERROR_SEM_TIMEOUT):
                break
    if last is not None and last.winerror in (winerror.ERROR_PIPE_BUSY, winerror.ERROR_SEM_TIMEOUT):
        raise ServiceUnavailable("O serviço VerkomVPN está ocupado com outro usuário ou "
                                 "outra janela do app.") from None
    raise ServiceUnavailable(f"Não foi possível falar com o serviço: {getattr(last, 'strerror', last)}")
