"""Single-instance local IPC server/client via Qt QLocalServer/QLocalSocket."""

from __future__ import annotations

import hashlib
from pathlib import Path

from PyQt5.QtCore import QObject, pyqtSignal
from PyQt5.QtNetwork import QLocalServer, QLocalSocket


def make_socket_name(data_dir: Path) -> str:
    digest = hashlib.sha256(str(data_dir.resolve()).encode("utf-8")).hexdigest()[:12]
    return f"copy_remember_{digest}"


def send_ipc_command(data_dir: Path, command: str = "show", timeout_ms: int = 400) -> bool:
    """Try to send a command to an already running instance. Returns True if delivered."""
    socket_name = make_socket_name(data_dir)
    sock = QLocalSocket()
    sock.connectToServer(socket_name)
    if not sock.waitForConnected(timeout_ms):
        return False
    sock.write(command.encode("utf-8") + b"\n")
    sock.flush()
    sock.waitForBytesWritten(timeout_ms)
    sock.disconnectFromServer()
    return True


class SingleInstanceServer(QObject):
    """Listens for commands ('show', 'toggle', 'capture') from secondary launches."""

    command_received = pyqtSignal(str)

    def __init__(self, data_dir: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.socket_name = make_socket_name(data_dir)
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._on_new_connection)

    def start(self) -> bool:
        # Clean up stale socket file on Linux after an unclean exit
        QLocalServer.removeServer(self.socket_name)
        return self._server.listen(self.socket_name)

    def close(self) -> None:
        try:
            self._server.close()
        except Exception:
            pass

    def _on_new_connection(self) -> None:
        while self._server.hasPendingConnections():
            conn = self._server.nextPendingConnection()
            if conn is None:
                continue
            conn.readyRead.connect(lambda c=conn: self._on_ready_read(c))
            conn.disconnected.connect(lambda c=conn: self._on_disconnected(c))
            if conn.bytesAvailable() > 0:
                self._on_ready_read(conn)

    def _on_ready_read(self, conn: QLocalSocket) -> None:
        raw = bytes(conn.readAll()).decode("utf-8", errors="ignore").strip()
        if raw:
            for line in raw.splitlines():
                cmd = line.strip()
                if cmd:
                    self.command_received.emit(cmd)
        if conn.state() == QLocalSocket.ConnectedState:
            conn.disconnectFromServer()

    def _on_disconnected(self, conn: QLocalSocket) -> None:
        if conn.bytesAvailable() > 0:
            self._on_ready_read(conn)
        conn.deleteLater()
