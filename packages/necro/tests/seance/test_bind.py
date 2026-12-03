"""Tests for necro.seance.bind (SEA-4.2, GRD-3).

**Validates: Requirements SEA-4.2**
"""

from __future__ import annotations

import ipaddress

import pytest
from hypothesis import given
from hypothesis import strategies as st
from necro.seance.bind import DEFAULT_BIND_HOST, resolve_bind_host


@pytest.mark.parametrize("empty", [None, "", "   "])
def test_default_is_loopback(empty: str | None) -> None:
    assert resolve_bind_host(empty) == DEFAULT_BIND_HOST == "127.0.0.1"


@pytest.mark.parametrize("ok", ["192.168.1.20", "10.0.0.5", "172.16.3.4", "127.0.0.1", "fe80::1"])
def test_private_interface_accepted(ok: str) -> None:
    assert resolve_bind_host(ok) == ok


@pytest.mark.parametrize(
    "bad",
    [
        "0.0.0.0",  # noqa: S104
        "::",
        "8.8.8.8",
        "2001:4860:4860::8888",
        "::ffff:8.8.8.8",
        "224.0.0.1",
        "not-an-ip",
        "192.168.1.20; rm -rf /",
        "example.com",
    ],
)
def test_wildcard_public_and_garbage_refused(bad: str) -> None:
    with pytest.raises(ValueError):
        resolve_bind_host(bad)


@given(st.ip_addresses(v=4))
def test_result_is_never_public_or_wildcard(addr: ipaddress.IPv4Address) -> None:
    """For any address, the resolved bind host is never public or a wildcard (SEA-4.2)."""
    try:
        host = resolve_bind_host(str(addr))
    except ValueError:
        return
    parsed = ipaddress.ip_address(host)
    assert not parsed.is_global
    assert not parsed.is_unspecified
