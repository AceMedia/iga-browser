"""Exercise the packaged application's native PTY through a loopback SSH server."""
import asyncio
import json
from pathlib import Path
from secrets import token_urlsafe
import sys
from tempfile import TemporaryDirectory

import asyncssh


class Server(asyncssh.SSHServer):
    def begin_auth(self, username):
        return True

    def public_key_auth_supported(self):
        return True

    def validate_public_key(self, username, key):
        return username == "fixture" and key == client_key.convert_to_public()

    def password_auth_supported(self):
        return sys.platform == "win32"

    def validate_password(self, username, password):
        return username == "fixture" and password == fixture_password

    def session_requested(self):
        return Session()


class Session(asyncssh.SSHServerSession):
    def connection_made(self, channel):
        self.channel = channel

    def pty_requested(self, term_type, term_size, term_modes):
        self.channel.write("FIXTURE_SSH_PTY\r\n")
        return True

    def shell_requested(self):
        return True

    def terminal_size_changed(self, width, height, pixwidth, pixheight):
        self.channel.write(f"FIXTURE_RESIZE_{width}x{height}\r\n")

    def data_received(self, data, datatype):
        if "iga-terminal-probe" in data:
            self.channel.write("FIXTURE_INPUT_OK\r\n")
            self.channel.exit(0)


async def main():
    global client_key, fixture_password
    client_key = asyncssh.generate_private_key("ssh-ed25519")
    fixture_password = token_urlsafe(24)
    host_key = asyncssh.generate_private_key("ssh-ed25519")
    with TemporaryDirectory(prefix="iga-ssh-ci-") as folder:
        folder = Path(folder)
        client = folder / "client"
        if sys.platform != "win32":
            client_key.write_private_key(client)
            client.chmod(0o600)
        async with asyncssh.create_server(Server, "127.0.0.1", 0, server_host_keys=[host_key]) as server:
            port = server.get_port()
            known_hosts = folder / "known_hosts"
            public_key = host_key.export_public_key().decode().strip()
            known_hosts.write_text(f"[127.0.0.1]:{port} {public_key}\n", encoding="ascii")
            fixture = folder / "fixture.json"
            authentication = {"password": fixture_password} if sys.platform == "win32" else {"identity": str(client)}
            fixture.write_text(json.dumps({"port": port, "known_hosts": str(known_hosts), **authentication}))
            app = await asyncio.create_subprocess_exec(*sys.argv[1:], "--ssh-smoke", str(fixture))
            try:
                code = await asyncio.wait_for(app.wait(), 30)
            except TimeoutError:
                app.kill()
                await app.wait()
                raise
            if code:
                raise SystemExit(code)


if __name__ == "__main__":
    asyncio.run(main())
