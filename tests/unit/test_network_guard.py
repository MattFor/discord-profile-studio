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


def test_connect_ex_to_a_real_address_fails():
    with pytest.raises(AssertionError, match=r"93\.184\.216\.34"), socket.socket() as sock:
        sock.connect_ex(("93.184.216.34", 80))


def test_a_udp_datagram_to_a_real_address_fails():
    with (
        pytest.raises(AssertionError, match=r"93\.184\.216\.34"),
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock,
    ):
        sock.sendto(b"x", ("93.184.216.34", 53))


@pytest.mark.parametrize("lookup", ["gethostbyname", "gethostbyname_ex", "gethostbyaddr"])
def test_a_name_lookup_of_a_real_host_fails(lookup: str):
    with pytest.raises(AssertionError, match=r"discord\.com"):
        getattr(socket, lookup)("discord.com")


def test_a_passive_bind_lookup_is_local():
    assert socket.getaddrinfo(None, 0, flags=socket.AI_PASSIVE)


@pytest.mark.parametrize("host", ["127.0.0.1", "127.1.2.3", "0.0.0.0", "localhost"])  # noqa: S104
def test_local_addresses_resolve(host: str):
    assert socket.gethostbyname(host)


def test_a_datagram_to_loopback_works():
    with (
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as server,
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client,
    ):
        server.bind(("127.0.0.1", 0))
        client.sendto(b"x", server.getsockname())
        server.settimeout(2)
        assert server.recv(1) == b"x"
