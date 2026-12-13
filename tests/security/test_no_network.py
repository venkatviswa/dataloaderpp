"""INT-001: tests cannot open a network connection (the socket guard in conftest)."""

import socket

import pytest


def test_create_connection_is_blocked() -> None:
    with pytest.raises(RuntimeError, match="network is blocked"):
        socket.create_connection(("127.0.0.1", 9), timeout=1)


def test_raw_inet_socket_connect_is_blocked() -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(RuntimeError, match="network is blocked"):
            sock.connect(("127.0.0.1", 9))
    finally:
        sock.close()


def test_inet6_connect_ex_is_blocked() -> None:
    try:
        sock = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    except OSError:
        pytest.skip("this machine cannot open IPv6 sockets")
    try:
        with pytest.raises(RuntimeError, match="network is blocked"):
            sock.connect_ex(("::1", 9))
    finally:
        sock.close()
