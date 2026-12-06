"""Cliente mínimo de la Engine API de Qlik Sense Desktop (JSON-RPC sobre WebSocket), solo con la biblioteca estándar.

Qlik Sense Desktop expone su motor en ws://localhost:4848/app/engineData mientras la aplicación está abierta
(solo en el equipo local). No se instala nada: el protocolo WebSocket (RFC 6455) se implementa aquí en ~100 líneas.
"""
from __future__ import annotations

import base64
import json
import os
import socket
import struct


class EngineError(RuntimeError):
    """Error devuelto por el motor de Qlik (incluye el código y el mensaje del motor)."""


class QlikEngine:
    def __init__(self, host: str = "localhost", port: int = 4848, timeout: float = 600) -> None:
        try:
            self.sock = socket.create_connection((host, port), timeout=timeout)
        except OSError as e:
            raise SystemExit(f"No se pudo conectar a Qlik Sense Desktop en {host}:{port}. "
                             "¿Está abierto y con la sesión iniciada?") from e
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET /app/engineData HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
                          .encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("Qlik cerró la conexión durante el handshake")
            resp += chunk
        head, self._buf = resp.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError(f"Handshake rechazado: {head.decode(errors='replace')}")
        self._id = 0

    # --------------------------------------------------------------------------------- WebSocket (RFC 6455)
    def _recv_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("Qlik cerró la conexión")
            self._buf += chunk
        data, self._buf = self._buf[:n], self._buf[n:]
        return data

    def _send_frame(self, data: bytes, opcode: int = 1) -> None:
        mask = os.urandom(4)  # el cliente siempre enmascara (RFC 6455 §5.3)
        n = len(data)
        head = bytes([0x80 | opcode])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.sock.sendall(head + mask + masked)

    def _recv_message(self) -> str:
        mensaje = b""
        while True:
            b1, b2 = self._recv_exact(2)
            fin, opcode, n = b1 & 0x80, b1 & 0x0F, b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._recv_exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._recv_exact(8))[0]
            payload = self._recv_exact(n)
            if opcode == 8:
                raise ConnectionError(f"Qlik cerró la conexión: {payload[2:].decode(errors='replace')}")
            if opcode == 9:  # ping -> pong
                self._send_frame(payload, opcode=10)
                continue
            mensaje += payload
            if fin:
                return mensaje.decode("utf-8")

    # --------------------------------------------------------------------------------- JSON-RPC
    def call(self, method: str, handle: int = -1, params: dict | list | None = None) -> dict:
        self._id += 1
        mid = self._id
        self._send_frame(json.dumps({"jsonrpc": "2.0", "id": mid, "method": method, "handle": handle,
                                     "params": params if params is not None else {}}).encode("utf-8"))
        while True:
            msg = json.loads(self._recv_message())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise EngineError(f"{method}: {msg['error']}")
                return msg["result"]
            # Las notificaciones del motor (OnConnected, cambios de estado) no llevan id: se ignoran.

    def close(self) -> None:
        try:
            self._send_frame(b"\x03\xe8", opcode=8)
        except OSError:
            pass
        finally:
            self.sock.close()

    def __enter__(self) -> "QlikEngine":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
