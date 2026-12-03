"""Release gate for the packaged Tor window and native credential backend."""
import json
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory

from . import desktop, passwords


def check_vault():
    vault = passwords.vault()
    service = f"IGA release test {token_hex(6)}"
    username = "https://example.org\nfixture"
    first, second = token_hex(16), token_hex(16)
    try:
        vault.set_password(service, username, first)
        if vault.get_password(service, username) != first:
            raise RuntimeError("Native vault did not return the saved credential.")
        vault.set_password(service, username, second)
        if vault.get_password(service, username) != second:
            raise RuntimeError("Native vault did not replace the saved credential.")
    finally:
        if vault.get_password(service, username) is not None:
            vault.delete_password(service, username)
    if vault.get_password(service, username) is not None:
        raise RuntimeError("Native vault did not delete the test credential.")
    print(f"PASS {type(vault).__module__} save, read, update and delete", flush=True)


def check_tor():
    from PyQt6.QtCore import QTimer

    result = []
    endpoint = "https://check.torproject.org/api/ip"
    with TemporaryDirectory(prefix="iga-services-") as profile:
        def ready(app, window):
            def attach():
                browser = window.centralWidget()
                view = browser.agent_view()
                if view is None:
                    QTimer.singleShot(30, attach)
                    return
                if not window.tor_mode or not view.page().profile().isOffTheRecord():
                    result.append(False)
                    window.close()
                    return

                def loaded(ok):
                    if not ok or view.url().toString().rstrip("/") != endpoint:
                        return

                    def check(body):
                        try:
                            result.append(json.loads(body)["IsTor"] is True)
                        except (ValueError, TypeError, KeyError):
                            result.append(False)
                        window.close()

                    view.page().runJavaScript("document.body.innerText", check)

                view.loadFinished.connect(loaded)
                browser.agent_navigate(endpoint)

            QTimer.singleShot(30, attach)
            QTimer.singleShot(50000, window.close)

        desktop.main(["--tor"], folder=Path(profile), on_ready=ready)
    if result != [True]:
        raise RuntimeError("Tor Project did not confirm a Tor exit from IGA.")
    print("PASS Tor Project confirmed Tor routing from the isolated IGA window.", flush=True)


def run():
    check_vault()
    check_tor()
    return 0


def check_ssh(fixture):
    """Confirm OpenSSH negotiated a remote PTY, resized it and delivered input."""
    import sys
    import time
    from threading import Thread
    from . import terminal

    settings = json.loads(Path(fixture).read_text())
    password = settings.get("password")
    args = terminal.ssh_arguments("127.0.0.1", settings["port"], "fixture", settings.get("identity", ""))
    authentication = (["-o", "PreferredAuthentications=password", "-o", "NumberOfPasswordPrompts=1"]
                      if password else ["-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes"])
    args[1:1] = ["-o", "StrictHostKeyChecking=yes", "-o",
                 f'UserKnownHostsFile="{settings["known_hosts"]}"', *authentication]
    process = terminal.spawn_pty(args, 24, 80)
    chunks = []

    def read():
        try:
            while chunk := process.read(4096):
                chunks.append(chunk)
        except (OSError, EOFError):
            pass

    def wait_for(marker):
        deadline = time.monotonic() + 7
        while time.monotonic() < deadline:
            if marker in "".join(chunks):
                return
            time.sleep(0.05)
        output = "".join(chunks)
        if password:
            output = output.replace(password, "[fixture password]")
        raise RuntimeError(f"SSH fixture never returned {marker}: {output}")

    Thread(target=read, daemon=True).start()
    try:
        if password:
            wait_for("password:")
            process.write(password + chr(13))
        wait_for("FIXTURE_SSH_PTY")
        process.setwinsize(32, 96)
        wait_for("FIXTURE_RESIZE_96x32")
        process.write("iga-terminal-probe\r")
        wait_for("FIXTURE_INPUT_OK")
    finally:
        process.close(force=True)
    backend = "ConPTY" if sys.platform == "win32" else "POSIX PTY"
    method = "interactive password" if password else "user key"
    print(f"PASS OpenSSH host key and {method}, {backend}, remote resize and input.", flush=True)
    return 0
