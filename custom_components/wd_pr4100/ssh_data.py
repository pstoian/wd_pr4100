"""SSH access to the NAS: runs the read-only collector script (no Home Assistant imports)."""

from __future__ import annotations

import asyncio
from typing import Any

from .collector import COLLECT_SCRIPT, parse_collector_output


class SshError(Exception):
    """The collector could not be run."""


class SshAuthError(SshError):
    """Login was refused (wrong user or password)."""


def _known_hosts_pattern(host: str, port: int) -> str:
    return host if port == 22 else f"[{host}]:{port}"


async def _run(
    host: str,
    port: int,
    username: str,
    password: str,
    host_key: str | None,
) -> tuple[str | None, dict[str, Any]]:
    """Connect, run collect.sh, return (server host key line, parsed data).

    With host_key set the connection is verified against it before any password is
    sent. With host_key None (first setup only) nothing is verified and the key
    the server presented is returned so it can be pinned.
    """
    import asyncssh  # noqa: PLC0415 - imported lazily; installed from manifest requirements

    known_hosts = None
    if host_key:
        known_hosts = asyncssh.import_known_hosts(f"{_known_hosts_pattern(host, port)} {host_key}\n")
    try:
        async with asyncssh.connect(
            host,
            port=port,
            username=username,
            password=password,
            known_hosts=known_hosts,
            client_keys=None,
            agent_path=None,
            connect_timeout=10,
            login_timeout=15,
        ) as conn:
            key = conn.get_server_host_key()
            presented = key.export_public_key("openssh").decode().strip() if key else None
            result = await conn.run("sh -s", input=COLLECT_SCRIPT, check=False, timeout=60)
    except asyncssh.PermissionDenied as err:
        raise SshAuthError("login refused") from err
    except (OSError, asyncssh.Error, asyncio.TimeoutError) as err:
        raise SshError(f"{type(err).__name__}: {err}") from err
    try:
        data = parse_collector_output(result.stdout or "")
    except ValueError as err:
        stderr = (result.stderr or "").strip()[:200]
        raise SshError(f"collector output not understood ({stderr or 'no error text'})") from err
    return presented, data


async def pin_host_key(host: str, port: int, username: str, password: str) -> tuple[str, dict[str, Any]]:
    """First connection: returns the host key to pin and a sample collector result."""
    presented, data = await _run(host, port, username, password, None)
    if not presented:
        raise SshError("server did not present a host key")
    return presented, data


async def run_collector(host: str, port: int, username: str, password: str, host_key: str) -> dict[str, Any]:
    """Regular poll, verified against the pinned host key."""
    _presented, data = await _run(host, port, username, password, host_key)
    return data
