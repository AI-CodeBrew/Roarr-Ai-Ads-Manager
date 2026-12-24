"""The production entry point answers on IPv4 (Fly's proxy, health checks) and IPv6 (sandbox Machines)."""

import socket
from pathlib import Path

from app import serve


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _answers(family: socket.AddressFamily, host: str, port: int) -> bool:
    with socket.socket(family, socket.SOCK_STREAM) as client:
        client.settimeout(3)
        try:
            client.connect((host, port))
        except OSError:
            return False
        return True


def test_listens_on_ipv4_and_ipv6_on_one_port():
    port = _free_port()
    sockets = serve.listeners(port)
    try:
        by_family = {s.family: s for s in sockets}
        assert socket.AF_INET in by_family
        assert _answers(socket.AF_INET, "127.0.0.1", port)  # what Fly's proxy uses
        if socket.AF_INET6 in by_family:  # hosts without IPv6 serve IPv4 only
            v6 = by_family[socket.AF_INET6]
            assert v6.getsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY) == 1
            assert _answers(socket.AF_INET6, "::1", port)
    finally:
        for s in sockets:
            s.close()


def test_image_starts_the_dual_stack_server():
    dockerfile = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text()
    cmd = next(line for line in dockerfile.splitlines() if line.startswith("CMD"))
    assert "python -m app.serve" in cmd
    assert "--host" not in cmd  # `--host ::` is IPv6 only: the proxy couldn't reach the app
