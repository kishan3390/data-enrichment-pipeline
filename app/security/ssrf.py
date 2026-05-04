"""SSRF (Server-Side Request Forgery) protection.

The scrape step fetches arbitrary URLs supplied by callers. Without
this guard, a caller could trick the server into hitting:

  * cloud metadata endpoints (e.g. 169.254.169.254 on AWS/GCP),
  * internal services on private RFC1918 ranges,
  * loopback (127.0.0.0/8 — anything bound to localhost),
  * link-local / multicast / reserved ranges.

We validate at two checkpoints:

  1. On submission (`POST /enrich`) — fast-fail before queuing.
  2. Before each redirect hop inside the scrape step — defends against
     a benign-looking host that 302s into a private address.

To make redirect-time defence effective, the scrape step manually
follows redirects (httpx's built-in `follow_redirects=True` would
connect *before* we get a chance to inspect the next hop).
"""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urlparse

from ..config import get_settings
from ..errors import InvalidURLError, SSRFBlockedError

_ALLOWED_SCHEMES = frozenset({"http", "https"})


async def assert_url_is_safe(url: str) -> None:
    """Raise if `url` is malformed or resolves to a disallowed address."""
    parsed = urlparse(url)

    if parsed.scheme not in _ALLOWED_SCHEMES:
        raise InvalidURLError(
            f"Scheme '{parsed.scheme}' is not allowed.",
            details={"allowed_schemes": sorted(_ALLOWED_SCHEMES)},
        )
    if parsed.username or parsed.password:
        raise InvalidURLError("URL must not contain credentials.")
    if not parsed.hostname:
        raise InvalidURLError("URL must include a hostname.")

    if get_settings().allow_private_addresses:
        return

    host = parsed.hostname

    # If the host is already a literal IP, validate directly without DNS.
    try:
        _check_address(ipaddress.ip_address(host))
        return
    except ValueError:
        pass  # not a literal IP — resolve it

    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, None)
    except socket.gaierror as e:
        raise InvalidURLError(
            "Hostname could not be resolved.",
            details={"host": host, "reason": str(e)},
        ) from e

    seen: set[str] = set()
    for info in infos:
        addr = info[4][0]
        # Strip IPv6 zone identifiers like '%eth0' before parsing.
        addr_clean = addr.split("%", 1)[0]
        if addr_clean in seen:
            continue
        seen.add(addr_clean)
        try:
            ip = ipaddress.ip_address(addr_clean)
        except ValueError:
            continue
        _check_address(ip)


def _check_address(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> None:
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        raise SSRFBlockedError(
            f"URL resolves to a disallowed address ({ip}).",
            details={"address": str(ip)},
        )
