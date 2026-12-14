"""The wall against the home network (D8): nexmark fetches a page only from a public address unless the operator
allowed addresses in the home network ("Prüfen und Aufbewahren", MARK-18, setting ``home_network``, off by default).
Every fetch of nexmark asks here first, for the first address and for every redirect (MARK-3 now, MARK-4 later).

``resolve`` turns a host into the addresses it names; the fetch then connects to exactly the address checked here, so
a name that answers differently a second later (DNS rebinding) reaches nothing new. Tests replace ``RESOLVE``.
"""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable

from sqlalchemy.orm import Session

from . import settings_service

#: Host names that mean the home network whatever they resolve to.
_LOCAL_NAMES = ("localhost",)
_LOCAL_ENDINGS = (".localhost", ".local", ".lan", ".home", ".internal", ".intranet", ".home.arpa", ".localdomain")


class Blocked(Exception):
    """The address is in the home network and those are not allowed."""


class Unreachable(Exception):
    """The host has no address."""


def _resolve(host: str, port: int) -> list[str]:
    found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(row[4][0]) for row in found))


#: host, port -> the addresses (tests replace it).
RESOLVE: list[Callable[[str, int], list[str]]] = [_resolve]


def home_allowed(db: Session) -> bool:
    return bool(settings_service.get(db, "home_network"))


def is_local_address(address: str) -> bool:
    """Loopback, private, link-local, shared (CGNAT), multicast, reserved, unspecified, unique-local IPv6; an IPv4
    address inside IPv6 counts as itself."""
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved
            or ip.is_unspecified or not ip.is_global)


def is_local_name(host: str) -> bool:
    name = host.lower().rstrip(".")
    return name in _LOCAL_NAMES or name.endswith(_LOCAL_ENDINGS) or "." not in name and ":" not in name


def check(host: str, port: int, *, allow_home: bool) -> str:
    """The one address to connect to, or ``Blocked`` / ``Unreachable``. With the home network allowed the first
    address counts; without, every address the name gives must be public."""
    name = host.strip("[]")
    try:
        ipaddress.ip_address(name.split("%", 1)[0])
        addresses = [name]
    except ValueError:
        if not allow_home and is_local_name(name):
            raise Blocked(host) from None
        try:
            addresses = RESOLVE[0](name, port)
        except OSError:
            raise Unreachable(host) from None
    if not addresses:
        raise Unreachable(host)
    if not allow_home and any(is_local_address(address) for address in addresses):
        raise Blocked(host)
    return addresses[0]
