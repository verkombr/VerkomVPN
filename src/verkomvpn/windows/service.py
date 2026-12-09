"""Servico do Windows (LocalSystem) que inicia o OpenConnect.

Faz o papel do verkomvpn-helper do Linux: o app roda como usuario comum e
pede a conexao por um named pipe; o servico valida os 4 valores (host, porta,
usuario, certificado), monta sempre o mesmo comando e roda o OpenConnect num
console virtual (ConPTY), repassando a saida e a senha/token.

Linha de comando (o instalador usa):
    VerkomVPN-Service.exe --install     registra (inicio automatico) e inicia
    VerkomVPN-Service.exe --stop        para (antes de atualizar)
    VerkomVPN-Service.exe --uninstall   para e remove
    VerkomVPN-Service.exe --selftest    usado pelo CI
"""
import os
import subprocess
import sys
import threading

import pywintypes
import servicemanager
import win32event
import win32service
import win32serviceutil

from .. import core
from ..protocol import LineReader, ProtocolError, encode
from ..servicecore import ServiceCore
from . import pipe

SERVICE_NAME = "VerkomVPN"
CREATE_NO_WINDOW = 0x08000000
REG_KEY = r"SOFTWARE\VerkomVPN"          # HKLM: so administradores alteram
LOG_DIR = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "VerkomVPN")
LOG_FILE = os.path.join(LOG_DIR, "service.log")


def file_log(msg):
    """Log do servico para diagnostico. Nunca recebe senha nem token."""
    try:
        import time
        os.makedirs(LOG_DIR, exist_ok=True)
        if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > 512 * 1024:
            os.replace(LOG_FILE, LOG_FILE + ".1")
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg.rstrip() + "\n")
    except OSError:
        pass


DEFAULT_RUNNER = "pipe"   # o ConPTY via pywinpty se mostrou instavel no CI


def runner_kind():
    """Como rodar o OpenConnect: "pipe" (padrao) ou "conpty" (HKLM\\SOFTWARE\\VerkomVPN\\Runner)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, REG_KEY) as k:
            value = str(winreg.QueryValueEx(k, "Runner")[0]).strip().lower()
            return value if value in ("conpty", "pipe") else DEFAULT_RUNNER
    except OSError:
        return DEFAULT_RUNNER


def install_dir():
    # {app}\service\VerkomVPN-Service.exe -> {app}
    return os.path.dirname(os.path.dirname(os.path.abspath(sys.executable)))


def openconnect_exe():
    return os.path.join(install_dir(), "openconnect", "openconnect.exe")


def kill_tree(pid):
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                   capture_output=True, creationflags=CREATE_NO_WINDOW, check=False)


class ConPtyRunner:
    """OpenConnect num console virtual (opcional; o padrao e PipeRunner)."""

    def __init__(self, argv, on_output, on_exit, log=file_log):
        from winpty import PtyProcess  # pywinpty

        self.on_output = on_output
        self.on_exit = on_exit
        self.log = log
        self.proc = PtyProcess.spawn(argv, cwd=os.path.dirname(argv[0]), dimensions=(40, 400))
        self.log(f"conpty: iniciado pid={self.proc.pid}")
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        chunks = 0
        while True:
            try:
                data = self.proc.read(4096)
            except EOFError:
                self.log("conpty: fim da saida (EOF)")
                break
            except Exception as e:  # noqa: BLE001
                self.log(f"conpty: erro lendo: {e!r}")
                break
            if data:
                chunks += 1
                if chunks <= 40:
                    self.log(f"conpty: saida {data[:300]!r}")
                self.on_output(core.strip_ansi(data))
            elif not self.proc.isalive():
                break
        code = None
        try:
            code = self.proc.wait()
        except Exception as e:  # noqa: BLE001
            self.log(f"conpty: erro no wait: {e!r}")
            code = getattr(self.proc, "exitstatus", None)
        self.log(f"conpty: terminou codigo={code!r}")
        self.on_exit(code if isinstance(code, int) else -1)

    def write(self, text):
        # no console, Enter e "\r"
        self.proc.write(text.replace("\n", "\r"))

    def interrupt(self):
        self.proc.write("\x03")

    def kill(self):
        self.log("conpty: encerrando")
        try:
            kill_tree(self.proc.pid)
        finally:
            try:
                self.proc.terminate(force=True)
            except Exception:  # noqa: BLE001
                pass


# O OpenConnect para Windows le a entrada por pipe com fgetws() em modo texto
# (a CRT converte "\r\n" em "\n") e so remove o fim de linha se ele for "\r\n".
# Enviando "\r\r\n", a CRT entrega "\r\n" e o OpenConnect remove os dois.
# O texto vai na pagina de codigo ANSI do sistema (o OpenConnect chama
# setlocale(LC_ALL, "")). O teste e2e confere isso com um FortiGate falso.
PIPE_NEWLINE = "\r\r\n"


def encode_pipe_input(text):
    data = text.replace("\n", PIPE_NEWLINE)
    try:
        return data.encode("mbcs", errors="strict")
    except (UnicodeEncodeError, LookupError):
        return data.encode("utf-8")


class PipeRunner:
    """OpenConnect com entrada/saida por pipes comuns (sem console virtual).

    O OpenConnect le a senha/token da entrada padrao quando ela nao e um
    console. Sem console nao ha Ctrl+C: "interromper" encerra o processo
    (no Windows o adaptador Wintun some junto, levando rotas e DNS).
    """

    def __init__(self, argv, on_output, on_exit, log=file_log):
        self.on_output = on_output
        self.on_exit = on_exit
        self.log = log
        self.proc = subprocess.Popen(
            argv, cwd=os.path.dirname(argv[0]), stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0,
            creationflags=CREATE_NO_WINDOW)
        self.log(f"pipe: iniciado pid={self.proc.pid}")
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        chunks = 0
        while True:
            try:
                data = self.proc.stdout.read(4096)
            except OSError as e:
                self.log(f"pipe: erro lendo: {e!r}")
                break
            if not data:
                break
            chunks += 1
            if chunks <= 40:
                self.log(f"pipe: saida {data[:300]!r}")
            self.on_output(data.decode("utf-8", errors="replace"))
        code = self.proc.wait()
        self.log(f"pipe: terminou codigo={code!r}")
        self.on_exit(code)

    def write(self, text):
        self.proc.stdin.write(encode_pipe_input(text))
        self.proc.stdin.flush()

    def interrupt(self):
        self.kill()

    def kill(self):
        self.log("pipe: encerrando")
        kill_tree(self.proc.pid)


def make_runner(argv, on_output, on_exit):
    kind = runner_kind()
    file_log(f"runner={kind} argv={argv[1:3]} ...")
    cls = ConPtyRunner if kind == "conpty" else PipeRunner
    return cls(argv, on_output, on_exit)


class Server:
    """Atende um app por vez ate o servico parar."""

    def __init__(self, log=lambda m: None):
        self.log = log
        self.stop_event = win32event.CreateEvent(None, True, False, None)
        self.handle = None
        self.svc = None

    def stop(self):
        win32event.SetEvent(self.stop_event)
        if self.handle is not None:
            try:
                import win32file
                win32file.CancelIoEx(self.handle, None)   # destrava a leitura atual
            except Exception:  # noqa: BLE001
                pass

    def stopping(self):
        return win32event.WaitForSingleObject(self.stop_event, 0) == win32event.WAIT_OBJECT_0

    def run(self):
        self.handle = pipe.create_server()
        try:
            while not self.stopping():
                if not pipe.wait_client(self.handle, self.stop_event):
                    break
                self._serve_client()
                pipe.disconnect_client(self.handle)
        finally:
            import win32file
            win32file.CloseHandle(self.handle)
            self.handle = None

    def _serve_client(self):
        conn = pipe.OverlappedPipe(self.handle)

        def send(msg):
            try:
                conn.write(encode(msg))
            except pipe.PipeClosed:
                pass

        self.svc = ServiceCore(make_runner, send, openconnect_exe(), log=file_log)
        reader = LineReader()
        try:
            while not self.stopping():
                data = conn.read()
                if not data:
                    break
                try:
                    for msg in reader.feed(data):
                        self.svc.handle(msg)
                except ProtocolError as e:
                    send({"ev": "error", "msg": str(e)})
                    break
        finally:
            # app fechou, caiu ou o servico esta parando: nenhum tunel fica sem dono
            if self.stopping():
                self.svc.stop(force=True)
            else:
                self.svc.client_gone()
            self.svc = None


class VerkomVPNService(win32serviceutil.ServiceFramework):
    _svc_name_ = SERVICE_NAME
    _svc_display_name_ = "VerkomVPN"
    _svc_description_ = ("Inicia os túneis VPN do VerkomVPN (OpenConnect) com privilégio "
                         "de sistema. Só aceita pedidos de usuários logados na máquina.")

    def __init__(self, args):
        super().__init__(args)
        self.server = Server(log=servicemanager.LogInfoMsg)

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        self.server.stop()

    def SvcDoRun(self):
        servicemanager.LogInfoMsg("VerkomVPN: serviço iniciado")
        file_log(f"servico iniciado; runner={runner_kind()}; openconnect={openconnect_exe()}")
        try:
            self.server.run()
        except Exception as e:  # noqa: BLE001
            servicemanager.LogErrorMsg(f"VerkomVPN: erro no serviço: {e!r}")
            file_log(f"erro no servico: {e!r}")
            raise


def selftest():
    """Usado pelo CI: confere dependencias, pipe e console virtual."""
    import pywintypes  # noqa: F401
    from winpty import PtyProcess

    stop = win32event.CreateEvent(None, True, False, None)
    h = pipe.create_server(owner_system=False)   # o autoteste nao roda como SYSTEM
    results = {}

    def server():
        if pipe.wait_client(h, stop):
            conn = pipe.OverlappedPipe(h)
            data = conn.read()
            results["got"] = data
            conn.write(b"pong\n")

    t = threading.Thread(target=server, daemon=True)
    t.start()
    client = pipe.connect_client(verify_owner=False)
    client.write(b"ping\n")
    results["reply"] = client.read()
    t.join(5)
    client.close()
    assert results.get("got") == b"ping\n", results
    assert results.get("reply") == b"pong\n", results
    pipe.disconnect_client(h)

    # o app precisa RECUSAR um pipe cujo dono nao seja SYSTEM
    t = threading.Thread(target=lambda: pipe.wait_client(h, stop), daemon=True)
    t.start()
    try:
        pipe.connect_client(verify_owner=True, attempts=1)
        raise AssertionError("o app aceitou um pipe que nao e do servico")
    except pipe.ServiceUnavailable as e:
        assert "segurança" in str(e), e
    t.join(5)
    pipe.disconnect_client(h)
    import win32file as _wf
    _wf.CloseHandle(h)
    print("pipe com dono errado recusado: ok")

    # runner padrao (pipes): entrada e saida com um processo de verdade
    outs, codes = [], []
    r = PipeRunner(["C:\\Windows\\System32\\cmd.exe", "/v:on", "/c", "set /p X= & echo VERKOM_!X!"],
                   outs.append, codes.append, log=lambda m: None)
    r.write("OK\n")
    import time
    end = time.monotonic() + 15
    while not codes and time.monotonic() < end:
        time.sleep(0.1)
    joined = "".join(outs)
    assert "VERKOM_OK" in joined, repr(joined)
    assert codes == [0], codes

    # ConPTY: so informativo (instavel com pywinpty)
    try:
        p = PtyProcess.spawn(["cmd.exe", "/c", "echo VERKOM_OK && ping -n 3 127.0.0.1 >nul"],
                             dimensions=(40, 400))
        out = ""
        end = time.monotonic() + 20
        while time.monotonic() < end and "VERKOM_OK" not in core.strip_ansi(out):
            try:
                out += p.read(4096)
            except EOFError:
                break
        try:
            p.terminate(force=True)
        except Exception:  # noqa: BLE001
            pass
        print("ConPTY:", "ok" if "VERKOM_OK" in core.strip_ansi(out) else f"sem saida {out!r}")
    except Exception as e:  # noqa: BLE001
        print(f"ConPTY: erro {e!r}")
    print("selftest ok: named pipe + runner por pipes")
    return 0


# ------------------------------------------------- registro do servico ----
ERROR_SERVICE_ALREADY_RUNNING = 1056
ERROR_SERVICE_DOES_NOT_EXIST = 1060
ERROR_SERVICE_NOT_ACTIVE = 1062


def _open_scm():
    return win32service.OpenSCManager(None, None, win32service.SC_MANAGER_ALL_ACCESS)


def _wait_status(h, wanted, timeout=20):
    import time
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if win32service.QueryServiceStatus(h)[1] == wanted:
            return True
        time.sleep(0.3)
    return False


def install():
    exe = f'"{os.path.abspath(sys.executable)}"'
    scm = _open_scm()
    try:
        try:
            h = win32service.OpenService(scm, SERVICE_NAME, win32service.SERVICE_ALL_ACCESS)
            win32service.ChangeServiceConfig(
                h, win32service.SERVICE_WIN32_OWN_PROCESS, win32service.SERVICE_AUTO_START,
                win32service.SERVICE_ERROR_NORMAL, exe, None, 0, None, None, None,
                VerkomVPNService._svc_display_name_)
        except pywintypes.error as e:
            if e.winerror != ERROR_SERVICE_DOES_NOT_EXIST:
                raise
            h = win32service.CreateService(
                scm, SERVICE_NAME, VerkomVPNService._svc_display_name_,
                win32service.SERVICE_ALL_ACCESS, win32service.SERVICE_WIN32_OWN_PROCESS,
                win32service.SERVICE_AUTO_START, win32service.SERVICE_ERROR_NORMAL,
                exe, None, 0, None, None, None)
        try:
            win32service.ChangeServiceConfig2(h, win32service.SERVICE_CONFIG_DESCRIPTION,
                                              VerkomVPNService._svc_description_)
            win32service.ChangeServiceConfig2(h, win32service.SERVICE_CONFIG_FAILURE_ACTIONS, {
                "ResetPeriod": 86400, "RebootMsg": None, "Command": None,
                "Actions": [(win32service.SC_ACTION_RESTART, 5000)] * 3})
        except pywintypes.error:
            pass  # descricao/reinicio automatico sao extras
        try:
            win32service.StartService(h, None)
        except pywintypes.error as e:
            if e.winerror != ERROR_SERVICE_ALREADY_RUNNING:
                raise
        _wait_status(h, win32service.SERVICE_RUNNING)
        win32service.CloseServiceHandle(h)
    finally:
        win32service.CloseServiceHandle(scm)
    print("Serviço VerkomVPN instalado e iniciado.")
    return 0


def stop(remove=False):
    scm = _open_scm()
    try:
        try:
            h = win32service.OpenService(scm, SERVICE_NAME, win32service.SERVICE_ALL_ACCESS)
        except pywintypes.error as e:
            if e.winerror == ERROR_SERVICE_DOES_NOT_EXIST:
                return 0
            raise
        try:
            win32service.ControlService(h, win32service.SERVICE_CONTROL_STOP)
        except pywintypes.error as e:
            if e.winerror != ERROR_SERVICE_NOT_ACTIVE:
                raise
        _wait_status(h, win32service.SERVICE_STOPPED)
        if remove:
            win32service.DeleteService(h)
        win32service.CloseServiceHandle(h)
    finally:
        win32service.CloseServiceHandle(scm)
    return 0


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    if "--selftest" in argv:
        return selftest()
    if "--install" in argv:
        return install()
    if "--stop" in argv:
        return stop()
    if "--uninstall" in argv:
        return stop(remove=True)
    if len(argv) == 1:
        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(VerkomVPNService)
        servicemanager.StartServiceCtrlDispatcher()
        return 0
    win32serviceutil.HandleCommandLine(VerkomVPNService, argv=argv)
    return 0
