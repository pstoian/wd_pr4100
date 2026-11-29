"""Minimal asynchronous SNMP v2c client (GET and GETBULK) with no dependencies."""

from __future__ import annotations

import asyncio
import random
from typing import Any


class SnmpError(Exception):
    """Generic SNMP failure."""


class SnmpTimeout(SnmpError):
    """The agent did not answer in time."""


class _EndOfMib:
    """Sentinel for the endOfMibView exception value."""


END_OF_MIB = _EndOfMib()

_TAG_INT = 0x02
_TAG_OCTETS = 0x04
_TAG_NULL = 0x05
_TAG_OID = 0x06
_TAG_SEQ = 0x30
_TAG_GET = 0xA0
_TAG_RESPONSE = 0xA2
_TAG_GETBULK = 0xA5


# --------------------------------------------------------------------------- BER
def _enc_len(length: int) -> bytes:
    if length < 0x80:
        return bytes([length])
    raw = length.to_bytes((length.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(raw)]) + raw


def _tlv(tag: int, payload: bytes) -> bytes:
    return bytes([tag]) + _enc_len(len(payload)) + payload


def _enc_int(value: int) -> bytes:
    size = max(1, (value.bit_length() + 8) // 8)
    return _tlv(_TAG_INT, value.to_bytes(size, "big", signed=True))


def _enc_oid(oid: str) -> bytes:
    parts = [int(p) for p in oid.strip(".").split(".")]
    body = bytearray()
    for part in [parts[0] * 40 + parts[1], *parts[2:]]:
        chunk = [part & 0x7F]
        part >>= 7
        while part:
            chunk.append(0x80 | (part & 0x7F))
            part >>= 7
        body.extend(reversed(chunk))
    return _tlv(_TAG_OID, bytes(body))


def build_request(
    community: str,
    request_id: int,
    oids: list[str],
    *,
    bulk: bool = False,
    max_repetitions: int = 20,
) -> bytes:
    """Build an SNMP v2c GET or GETBULK request packet."""
    varbinds = b"".join(_tlv(_TAG_SEQ, _enc_oid(o) + b"\x05\x00") for o in oids)
    if bulk:
        pdu = _enc_int(request_id) + _enc_int(0) + _enc_int(max_repetitions)
        tag = _TAG_GETBULK
    else:
        pdu = _enc_int(request_id) + _enc_int(0) + _enc_int(0)
        tag = _TAG_GET
    pdu += _tlv(_TAG_SEQ, varbinds)
    message = _enc_int(1) + _tlv(_TAG_OCTETS, community.encode()) + _tlv(tag, pdu)
    return _tlv(_TAG_SEQ, message)


def _read_tlv(buf: bytes, pos: int) -> tuple[int, bytes, int]:
    try:
        tag = buf[pos]
        length = buf[pos + 1]
        pos += 2
        if length & 0x80:
            count = length & 0x7F
            length = int.from_bytes(buf[pos : pos + count], "big")
            pos += count
    except IndexError as err:
        raise SnmpError("truncated packet") from err
    end = pos + length
    if end > len(buf):
        raise SnmpError("truncated packet")
    return tag, buf[pos:end], end


def _dec_oid(data: bytes) -> str:
    if not data:
        return ""
    values: list[int] = []
    current = 0
    for byte in data:
        current = (current << 7) | (byte & 0x7F)
        if not byte & 0x80:
            values.append(current)
            current = 0
    first = values[0]
    if first < 40:
        head = [0, first]
    elif first < 80:
        head = [1, first - 40]
    else:
        head = [2, first - 80]
    return ".".join(str(v) for v in head + values[1:])


def _dec_value(tag: int, data: bytes) -> Any:
    if tag == _TAG_INT:
        return int.from_bytes(data, "big", signed=True)
    if tag in (0x41, 0x42, 0x43, 0x45):  # Counter32, Gauge32, TimeTicks, Counter64
        return int.from_bytes(data, "big")
    if tag == _TAG_OCTETS:
        return data.decode("utf-8", "replace")
    if tag == _TAG_OID:
        return _dec_oid(data)
    if tag == 0x40:  # IpAddress
        return ".".join(str(b) for b in data)
    if tag == 0x82:
        return END_OF_MIB
    return None  # NULL, noSuchObject, noSuchInstance, Opaque


def parse_response(packet: bytes) -> tuple[int, int, int, list[tuple[str, Any]]]:
    """Decode a response: (request_id, error_status, error_index, varbinds)."""
    tag, message, _ = _read_tlv(packet, 0)
    if tag != _TAG_SEQ:
        raise SnmpError("not an SNMP message")
    _, _, pos = _read_tlv(message, 0)  # version
    _, _, pos = _read_tlv(message, pos)  # community
    tag, pdu, _ = _read_tlv(message, pos)
    if tag != _TAG_RESPONSE:
        raise SnmpError(f"unexpected PDU type {tag:#x}")
    _, rid, p = _read_tlv(pdu, 0)
    _, status, p = _read_tlv(pdu, p)
    _, index, p = _read_tlv(pdu, p)
    _, varbind_list, _ = _read_tlv(pdu, p)
    varbinds: list[tuple[str, Any]] = []
    pos = 0
    while pos < len(varbind_list):
        _, varbind, pos = _read_tlv(varbind_list, pos)
        _, oid_raw, q = _read_tlv(varbind, 0)
        vtag, vraw, _ = _read_tlv(varbind, q)
        varbinds.append((_dec_oid(oid_raw), _dec_value(vtag, vraw)))
    return (
        int.from_bytes(rid, "big", signed=True),
        int.from_bytes(status, "big"),
        int.from_bytes(index, "big"),
        varbinds,
    )


# ------------------------------------------------------------------------ client
class _Protocol(asyncio.DatagramProtocol):
    def __init__(self) -> None:
        self.queue: asyncio.Queue[Any] = asyncio.Queue()

    def datagram_received(self, data: bytes, addr: Any) -> None:
        self.queue.put_nowait(data)

    def error_received(self, exc: Exception) -> None:
        self.queue.put_nowait(exc)


def _under(oid: str, base: str) -> bool:
    return oid == base or oid.startswith(base + ".")


class SnmpClient:
    """SNMP v2c client for one agent."""

    def __init__(
        self,
        host: str,
        community: str = "public",
        port: int = 161,
        timeout: float = 3.0,
        retries: int = 2,
    ) -> None:
        self.host = host
        self.community = community
        self.port = port
        self.timeout = timeout
        self.retries = retries

    async def _exchange(self, packet: bytes, request_id: int) -> list[tuple[str, Any]]:
        loop = asyncio.get_running_loop()
        for _attempt in range(self.retries + 1):
            transport, protocol = await loop.create_datagram_endpoint(
                _Protocol, remote_addr=(self.host, self.port)
            )
            try:
                transport.sendto(packet)
                deadline = loop.time() + self.timeout
                while True:
                    remaining = deadline - loop.time()
                    if remaining <= 0:
                        break
                    try:
                        data = await asyncio.wait_for(protocol.queue.get(), remaining)
                    except asyncio.TimeoutError:
                        break
                    if isinstance(data, Exception):
                        raise SnmpError(str(data))
                    try:
                        rid, status, index, varbinds = parse_response(data)
                    except SnmpError:
                        continue
                    if rid != request_id:
                        continue
                    if status != 0:
                        raise SnmpError(f"agent error status {status} at index {index}")
                    return varbinds
            finally:
                transport.close()
        raise SnmpTimeout(f"no answer from {self.host}:{self.port}")

    async def get(self, oids: list[str]) -> dict[str, Any]:
        """GET a list of OIDs. Missing objects come back as None."""
        result: dict[str, Any] = {}
        for start in range(0, len(oids), 10):
            chunk = oids[start : start + 10]
            request_id = random.randint(1, 2**31 - 1)
            packet = build_request(self.community, request_id, chunk)
            for oid, value in await self._exchange(packet, request_id):
                result[oid] = None if value is END_OF_MIB else value
        for oid in oids:
            result.setdefault(oid, None)
        return result

    async def walk(self, base: str, max_requests: int = 60) -> dict[str, Any]:
        """Walk a subtree with GETBULK."""
        found: dict[str, Any] = {}
        current = base
        for _ in range(max_requests):
            request_id = random.randint(1, 2**31 - 1)
            packet = build_request(self.community, request_id, [current], bulk=True, max_repetitions=20)
            varbinds = await self._exchange(packet, request_id)
            finished = not varbinds
            for oid, value in varbinds:
                if value is END_OF_MIB or not _under(oid, base):
                    finished = True
                    break
                found[oid] = value
                current = oid
            if finished:
                break
        return found
