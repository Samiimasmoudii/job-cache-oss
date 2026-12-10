"""Launcher: serves the dashboard to this computer only, unless you opt in.

By default it listens on the loopback addresses 127.0.0.1 and ::1, so
http://localhost:PORT works whichever address family the browser picks, and
nothing on your Wi-Fi can reach it. The dashboard holds your CV, preferences
and letters, so that's the only safe default.

To use it from a phone on the same network, opt in:
    macOS / Linux:    JOB_CACHE_LAN=1 ./run.sh
    PowerShell:       $env:JOB_CACHE_LAN=1; .\\run.ps1
    cmd:              set JOB_CACHE_LAN=1 && run.bat
It then listens on every interface and prints a link with an access token;
any device that isn't this computer needs that token (access.py).

Run: python backend/serve.py   (honours $PORT, default 8000)
"""
from __future__ import annotations

import os
import socket
import sys
from typing import List

import uvicorn

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import access  # noqa: E402


def _listen(family: int, addr: str, port: int, v6only: bool = True) -> socket.socket:
    sock = socket.socket(family, socket.SOCK_STREAM)
    if os.name != "nt":  # on Windows SO_REUSEADDR lets two servers share a port
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if family == socket.AF_INET6:
        try:
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1 if v6only else 0)
        except (AttributeError, OSError):
            pass
    sock.bind((addr, port))
    sock.listen(128)
    sock.set_inheritable(True)
    return sock


def make_sockets(port: int, lan: bool) -> List[socket.socket]:
    """Loopback IPv4 + IPv6 by default; every interface when `lan` is True."""
    socks: List[socket.socket] = []
    if lan:
        try:
            return [_listen(socket.AF_INET6, "::", port, v6only=False)]
        except OSError:
            return [_listen(socket.AF_INET, "0.0.0.0", port)]
    socks.append(_listen(socket.AF_INET, "127.0.0.1", port))
    if socket.has_ipv6:
        try:
            socks.append(_listen(socket.AF_INET6, "::1", port))
        except OSError:
            pass  # IPv6 disabled: IPv4 loopback alone is fine
    return socks


def _lan_addresses() -> List[str]:
    out = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 9))  # no packet is sent; just picks the outgoing interface
        out.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return out


def main() -> None:
    port = int(os.environ.get("PORT", "8000"))
    lan = access.lan_enabled()
    socks = make_sockets(port, lan)
    if lan:
        tok = access.access_token()
        print("Local-network access is ON. Other devices need this link (keep it private):")
        for ip in _lan_addresses() or ["<this-computer's-ip>"]:
            print(f"  http://{ip}:{port}/?access={tok}")
    # proxy_headers=False: no proxy sits in front, so X-Forwarded-For must never
    # change which client access.py sees.
    config = uvicorn.Config("app:app", log_level=os.environ.get("JOB_CACHE_LOG", "warning"),
                            proxy_headers=False)
    uvicorn.Server(config).run(sockets=socks)


if __name__ == "__main__":
    main()
