"""Start the API on IPv4 and IPv6 at once: the production entry point (backend/Dockerfile).

Fly's proxy and health checks reach the app over IPv4; sandbox Machines reach the data proxy over
Fly's IPv6 private network. `uvicorn --host ::` is not both: asyncio makes an IPv6 listening socket
IPv6-only, so the proxy could no longer reach the app. Two sockets on the same port are.
"""

import logging
import os
import socket

import uvicorn

log = logging.getLogger("roarr.serve")


def listeners(port: int) -> list[socket.socket]:
    """An IPv4 socket and, where the host has IPv6, an IPv6-only one, both listening on `port`."""
    sockets = [_listen(socket.AF_INET, "0.0.0.0", port)]
    try:
        sockets.append(_listen(socket.AF_INET6, "::", port))
    except OSError as e:  # no IPv6 on this host: IPv4 still serves the proxy
        log.warning("not listening on IPv6: %s", e)
    return sockets


def _listen(family: socket.AddressFamily, host: str, port: int) -> socket.socket:
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if family == socket.AF_INET6:
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        sock.bind((host, port))
        sock.listen(2048)  # uvicorn's default backlog
    except OSError:
        sock.close()
        raise
    return sock


def main() -> None:
    port = int(os.environ.get("PORT", "8000"))
    # Behind Fly's proxy (HTTPS): trust its forwarded headers.
    config = uvicorn.Config("app.main:app", port=port, proxy_headers=True, forwarded_allow_ips="*")
    uvicorn.Server(config).run(sockets=listeners(port))


if __name__ == "__main__":
    main()
