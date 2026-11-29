"""Test the SNMP client and fetcher against a local mock agent holding the user's real values."""
import asyncio
import importlib
import sys
import types
from pathlib import Path

root = Path(__file__).parent.parent / "custom_components"
pkg = types.ModuleType("wd_pr4100")
pkg.__path__ = [str(root / "wd_pr4100")]
sys.modules["wd_pr4100"] = pkg
snmp = importlib.import_module("wd_pr4100.snmp")
snmp_data = importlib.import_module("wd_pr4100.snmp_data")
const = importlib.import_module("wd_pr4100.const")

# --- known-good BER bytes (the sysDescr OID the PowerShell test used) -----------
assert snmp._enc_oid("1.3.6.1.2.1.1.1.0") == bytes([0x06, 0x08, 0x2B, 0x06, 0x01, 0x02, 0x01, 0x01, 0x01, 0x00])
assert snmp._enc_int(128) == bytes([0x02, 0x02, 0x00, 0x80]) and snmp._enc_int(1) == bytes([0x02, 0x01, 0x01])
assert snmp._dec_oid(snmp._enc_oid("1.3.6.1.4.1.5127.1.1.1.10")[2:]) == "1.3.6.1.4.1.5127.1.1.1.10"
pkt = snmp.build_request("public", 1, ["1.3.6.1.2.1.1.1.0"])
assert pkt[0] == 0x30 and b"public" in pkt and pkt[-2:] == b"\x05\x00"

# --- mock MIB (values copied from the real walks) ---------------------------------
WD = "1.3.6.1.4.1.5127.1.1.1.10.1"
MIB = {
    "1.3.6.1.2.1.1.2.0": ("oid", "1.3.6.1.4.1.5127.1.1.1.10"),
    "1.3.6.1.2.1.1.3.0": ("ticks", 149501),
    "1.3.6.1.2.1.1.5.0": ("str", "NAS1"),
    "1.3.6.1.2.1.25.1.1.0": ("ticks", 51656800),
    f"{WD}.2.0": ("str", "5.33.103 (5.33.103.1112.2026)"),
    f"{WD}.7.0": ("str", "Centigrade:49      Fahrenheit:120"),
    f"{WD}.8.0": ("str", "fan0: running    "),
    f"{WD}.9.1.4.1": ("str", "raid5"),
    "1.3.6.1.4.1.2021.11.11.0": ("int", 92),
    "1.3.6.1.4.1.2021.10.1.5.1": ("int", 13),
    "1.3.6.1.4.1.2021.10.1.5.2": ("int", 10),
    "1.3.6.1.4.1.2021.10.1.5.3": ("int", 9),
    "1.3.6.1.4.1.2021.4.5.0": ("int", 16274884),
    "1.3.6.1.4.1.2021.4.6.0": ("int", 6685308),
    "1.3.6.1.4.1.2021.4.14.0": ("int", 4919468),
    "1.3.6.1.4.1.2021.4.15.0": ("int", 3804348),
}
for bay, (temp, ser) in enumerate([(48, "8LHXUB9R"), (49, "8LJG7HAR"), (50, "8LJG0XYN"), (49, "8LJ9YRER")], 1):
    MIB[f"{WD}.10.1.5.{bay}"] = ("str", f"Centigrade:{temp}")
    MIB[f"{WD}.10.1.4.{bay}"] = ("str", ser)
    MIB[f"{WD}.10.1.3.{bay}"] = ("str", "WDC WD201KFGX-68BKJN0")
for idx, name in {1: "Physical memory", 33: "/dev", 40: "/mnt", 44: "/mnt/HD/HD_a2", 47: "/mnt/HD_f4"}.items():
    MIB[f"1.3.6.1.2.1.25.2.3.1.3.{idx}"] = ("str", name)
MIB["1.3.6.1.2.1.25.2.3.1.4.44"] = ("int", 32768)
MIB["1.3.6.1.2.1.25.2.3.1.5.44"] = ("int", 1823416295)
MIB["1.3.6.1.2.1.25.2.3.1.6.44"] = ("int", 60850629)
MIB["1.3.6.1.2.1.25.2.3.1.4.47"] = ("int", 4096)
MIB["1.3.6.1.2.1.25.2.3.1.5.47"] = ("int", 237801)
MIB["1.3.6.1.2.1.25.2.3.1.6.47"] = ("int", 28071)


def key(oid):
    return tuple(int(p) for p in oid.split("."))


def enc_val(kind, val):
    if kind == "int":
        return snmp._enc_int(val)
    if kind == "str":
        return snmp._tlv(0x04, val.encode())
    if kind == "oid":
        return snmp._enc_oid(val)
    if kind == "ticks":
        return snmp._tlv(0x43, val.to_bytes(max(1, (val.bit_length() + 7) // 8), "big"))
    raise ValueError(kind)


def varbind(oid, value_bytes):
    return snmp._tlv(0x30, snmp._enc_oid(oid) + value_bytes)


class Agent(asyncio.DatagramProtocol):
    def connection_made(self, transport):
        self.t = transport

    def datagram_received(self, data, addr):
        _, msg, _ = snmp._read_tlv(data, 0)
        _, _, pos = snmp._read_tlv(msg, 0)
        _, comm, pos = snmp._read_tlv(msg, pos)
        assert comm == b"public"
        tag, pdu, _ = snmp._read_tlv(msg, pos)
        _, rid, p = snmp._read_tlv(pdu, 0)
        _, a, p = snmp._read_tlv(pdu, p)
        _, b, p = snmp._read_tlv(pdu, p)
        _, vbl, _ = snmp._read_tlv(pdu, p)
        oids, pos = [], 0
        while pos < len(vbl):
            _, vb, pos = snmp._read_tlv(vbl, pos)
            _, o, _ = snmp._read_tlv(vb, 0)
            oids.append(snmp._dec_oid(o))
        out = []
        if tag == 0xA0:  # GET
            for o in oids:
                out.append(varbind(o, enc_val(*MIB[o])) if o in MIB else varbind(o, b"\x81\x00"))
        elif tag == 0xA5:  # GETBULK
            reps = int.from_bytes(b, "big")
            cur = oids[0]
            ordered = sorted(MIB, key=key)
            for _ in range(reps):
                nxt = next((o for o in ordered if key(o) > key(cur)), None)
                if nxt is None:
                    out.append(varbind(cur, b"\x82\x00"))
                    break
                out.append(varbind(nxt, enc_val(*MIB[nxt])))
                cur = nxt
        else:
            raise AssertionError(tag)
        body = snmp._tlv(0xA2, snmp._tlv(0x02, rid) + snmp._enc_int(0) + snmp._enc_int(0) + snmp._tlv(0x30, b"".join(out)))
        self.t.sendto(snmp._tlv(0x30, snmp._enc_int(1) + snmp._tlv(0x04, b"public") + body), addr)


async def main():
    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(Agent, local_addr=("127.0.0.1", 0))
    port = transport.get_extra_info("sockname")[1]
    client = snmp.SnmpClient("127.0.0.1", "public", port, timeout=1.0, retries=1)

    got = await client.get(["1.3.6.1.2.1.1.5.0", "1.3.6.1.2.1.1.2.0", "1.3.6.1.2.1.1.3.0", "1.3.6.1.9.9.9"])
    assert got["1.3.6.1.2.1.1.5.0"] == "NAS1"
    assert got["1.3.6.1.2.1.1.2.0"].startswith(const.WD_ENTERPRISE_PREFIX.rstrip("."))
    assert got["1.3.6.1.2.1.1.3.0"] == 149501 and got["1.3.6.1.9.9.9"] is None

    big = await client.get(list(MIB))  # >10 OIDs: exercises chunking
    assert len(big) == len(MIB) and big["1.3.6.1.4.1.2021.4.5.0"] == 16274884

    walked = await client.walk(const.OID_HR_STORAGE_DESCR)
    assert len(walked) == 5 and walked["1.3.6.1.2.1.25.2.3.1.3.44"] == "/mnt/HD/HD_a2", walked

    fetcher = snmp_data.WdSnmpFetcher(client)
    d = await fetcher.fetch()
    assert fetcher.storage_index == 44
    assert d["name"] == "NAS1" and d["firmware"].startswith("5.33.103") and d["fan"] == "fan0: running"
    assert d["system_temp"] == 49 and d["raid_type"] == "raid5"
    assert d["cpu_percent"] == 8 and d["load_1"] == 0.13 and d["load_15"] == 0.09
    assert d["mem_used_percent"] == 5.3, d["mem_used_percent"]
    assert d["uptime"] == 516568, d["uptime"]
    s = d["storage"]
    assert s["size_bytes"] == 1823416295 * 32768 and s["used_percent"] == 3.3, s
    assert d["bays"][1] == {"present": True, "temp": 48, "serial": "8LHXUB9R", "model": "WDC WD201KFGX-68BKJN0"}
    assert snmp_data.compute_problems(d, None, "healthy", {}) == []

    # a drive drops out: its row disappears
    for suffix in ("5", "4", "3"):
        del MIB[f"{WD}.10.1.{suffix}.1"]
    d = await fetcher.fetch()
    assert d["bays"][1]["present"] is False and d["bays"][1]["serial"] is None
    assert snmp_data.compute_problems(d, None, "healthy", {}) == ["bay 1 drive not reporting"]
    print("fetched:", {k: d[k] for k in ("cpu_percent", "mem_used_percent", "uptime")})

    transport.close()
    dead = snmp.SnmpClient("127.0.0.1", "public", port, timeout=0.3, retries=0)
    try:
        await dead.get(["1.3.6.1.2.1.1.5.0"])
    except snmp.SnmpError:
        pass
    else:
        raise AssertionError("expected an error for a dead agent")
    print("snmp tests OK")


asyncio.run(main())
