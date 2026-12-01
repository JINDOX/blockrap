"""A small Source-RCON client (the remote console that Minecraft Java servers speak).

Safety rules built in:
* it connects to localhost only, unless you pass allow_remote=True (RCON is NOT encrypted);
* the password is never logged and is never read from the command line;
* a command may not contain line breaks or other control characters.
"""
from __future__ import annotations

import ipaddress
import socket
import struct
import time
from typing import Callable, Dict, List, Optional, Sequence, Tuple

TYPE_RESPONSE = 0
TYPE_COMMAND = 2        # also the type of the reply to a login
TYPE_LOGIN = 3
MAX_COMMAND_BYTES = 1_446
MAX_PACKET = 4_110
MAX_SKIPPED_PACKETS = 1_000   # stop waiting if the server keeps sending unrelated packets


class RconError(Exception):
    pass


def is_loopback(host: str) -> bool:
    if host.strip().lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip()).is_loopback
    except ValueError:
        return False


def encode_packet(req_id: int, ptype: int, body: str) -> bytes:
    payload = struct.pack("<ii", req_id, ptype) + body.encode("utf-8") + b"\x00\x00"
    return struct.pack("<i", len(payload)) + payload


def _read_exact(sock: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        try:
            chunk = sock.recv(n - len(buf))
        except socket.timeout:
            raise RconError("the server did not answer in time")
        if not chunk:
            raise RconError("the server closed the connection")
        buf += chunk
    return buf


def read_packet(sock: socket.socket) -> Tuple[int, int, str]:
    (length,) = struct.unpack("<i", _read_exact(sock, 4))
    if length < 10 or length > MAX_PACKET:
        raise RconError("the server sent a packet of a strange size (%d)" % length)
    data = _read_exact(sock, length)
    req_id, ptype = struct.unpack("<ii", data[:8])
    return req_id, ptype, data[8:-2].decode("utf-8", errors="replace")


def peer_is_loopback(sock: socket.socket) -> bool:
    """True if the connected peer address is a loopback address (checked after name resolution)."""
    try:
        return is_loopback(str(sock.getpeername()[0]))
    except (OSError, IndexError, ValueError):
        return False


def check_command(text: str) -> str:
    if not text or any(ord(c) < 32 or ord(c) == 127 for c in text):
        raise RconError("a command must be one line of plain text")
    if len(text.encode("utf-8")) > MAX_COMMAND_BYTES:
        raise RconError("a command is too long for RCON (%d bytes max)" % MAX_COMMAND_BYTES)
    return text


class Rcon:
    def __init__(self, host: str = "127.0.0.1", port: int = 25575, password: str = "",
                 timeout: float = 5.0, allow_remote: bool = False) -> None:
        self.host, self.port, self.timeout = host, port, timeout
        self.allow_remote = allow_remote
        self._password = password
        self._sock: Optional[socket.socket] = None
        self._next_id = 1

    def __enter__(self) -> "Rcon":
        self.connect()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def connect(self) -> None:
        if not self.allow_remote and not is_loopback(self.host):
            raise RconError(
                "refusing to connect to %r: RCON is not encrypted, so only localhost is allowed. "
                "Use an SSH tunnel to reach a remote server (or pass --allow-remote if you accept the risk)." % self.host)
        try:
            self._sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        except OSError as exc:
            raise RconError("cannot connect to %s:%d (%s). Is the server running with enable-rcon=true?"
                            % (self.host, self.port, exc.strerror or exc))
        if not self.allow_remote and not peer_is_loopback(self._sock):
            self.close()
            raise RconError("refusing to talk to %r: it does not resolve to a local address" % self.host)
        self._send(TYPE_LOGIN, self._password)
        for _ in range(MAX_SKIPPED_PACKETS):
            req_id, ptype, _body = self._recv()
            if ptype == TYPE_COMMAND:
                if req_id == -1:
                    self.close()
                    raise RconError("login failed: wrong rcon.password")
                return
        self.close()
        raise RconError("the server never answered the login")

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            finally:
                self._sock = None

    def _send(self, ptype: int, body: str) -> int:
        if self._sock is None:
            raise RconError("not connected")
        rid = self._next_id
        self._next_id += 1
        self._sock.sendall(encode_packet(rid, ptype, body))
        return rid

    def _recv(self) -> Tuple[int, int, str]:
        if self._sock is None:
            raise RconError("not connected")
        return read_packet(self._sock)

    def command(self, text: str) -> str:
        rid = self._send(TYPE_COMMAND, check_command(text))
        for _ in range(MAX_SKIPPED_PACKETS):
            got, ptype, body = self._recv()
            if ptype == TYPE_RESPONSE and got == rid:
                return body
        raise RconError("the server never answered the command")


def classify(reply: str) -> str:
    """'ok', 'noop' (nothing changed) or 'error', from a Java server's reply text."""
    r = reply.strip().lower()
    if r.startswith("successfully filled") or r.startswith("changed the block") or r.startswith("successfully"):
        return "ok"
    if r.startswith("no blocks were") or r.startswith("could not set the block"):
        return "noop"
    return "error"


def run_commands(commands: Sequence[str], client: "Rcon", delay: float = 0.0,
                 progress: Optional[Callable[[int, int], None]] = None) -> Tuple[Dict[str, int], List[str]]:
    counts = {"ok": 0, "noop": 0, "error": 0}
    errors: List[str] = []
    for i, cmd in enumerate(commands, 1):
        reply = client.command(cmd)
        kind = classify(reply)
        counts[kind] += 1
        if kind == "error" and len(errors) < 10:
            errors.append("%s -> %s" % (cmd[:80], reply.strip()[:120] or "(empty reply)"))
        if progress is not None and (i % 100 == 0 or i == len(commands)):
            progress(i, len(commands))
        if delay:
            time.sleep(delay)
    return counts, errors
