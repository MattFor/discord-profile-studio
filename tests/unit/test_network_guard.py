import socket

import httpx
import pytest


def test_a_real_host_name_fails_the_test():
    with pytest.raises(AssertionError, match=r"discord\.com"):
        httpx.get("https://discord.com/api/v10/gateway")


def test_a_real_address_fails_the_test():
    with pytest.raises(AssertionError, match=r"93\.184\.216\.34"), socket.socket() as sock:
        sock.connect(("93.184.216.34", 80))


def test_loopback_still_works():
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
        client = socket.create_connection(("127.0.0.1", port), timeout=2)
        client.close()
