"""Bind-address policy for the séance server (SEA-4.2, GRD-3).

The server listens on 127.0.0.1 unless the owner names a LAN interface address. Wildcards,
multicast and globally routable (public) addresses are refused.
"""

from __future__ import annotations

import ipaddress

DEFAULT_BIND_HOST = "127.0.0.1"


def resolve_bind_host(lan_interface: str | None) -> str:
    """Return the address to bind: loopback by default, else the owner-selected LAN address."""
    name = (lan_interface or "").strip()
    if not name:
        return DEFAULT_BIND_HOST
    try:
        addr = ipaddress.ip_address(name)
    except ValueError as exc:
        raise ValueError(f"not an interface IP address: {name!r}") from exc
    effective = addr
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        effective = addr.ipv4_mapped
    if effective.is_unspecified:
        raise ValueError("name a specific LAN interface address, not a wildcard")
    if effective.is_multicast:
        raise ValueError("a multicast address is not an interface address")
    if effective.is_global:
        raise ValueError("refusing a public address: the séance server is LAN-only")
    return str(addr)
