"""Wake an existing IGA window without transferring browsing data."""
import hashlib
import os
from pathlib import Path


def server_name(folder):
    canonical = os.path.normcase(str(Path(folder).resolve()))
    return 'iga-activate-' + hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:32]


def activate_existing(folder):
    from PyQt6.QtNetwork import QLocalSocket
    socket = QLocalSocket()
    socket.connectToServer(server_name(folder))
    connected = socket.waitForConnected(750)
    if connected:
        socket.disconnectFromServer()
    return connected


def listen(folder, parent, activate):
    from PyQt6.QtNetwork import QLocalServer
    name = server_name(folder)
    server = QLocalServer(parent)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    # The caller must hold the profile lock before removing an old endpoint.
    QLocalServer.removeServer(name)
    if not server.listen(name):
        return None

    def connected():
        while server.hasPendingConnections():
            socket = server.nextPendingConnection()
            if socket is not None:
                socket.deleteLater()
            activate()

    server.newConnection.connect(connected)
    return server
