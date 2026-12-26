#!/usr/bin/env python3
"""Safe read-only ALSA sequencer probe for a connected RME Fireface UCX II.

Sends ONLY:
  1. Register dump request: 0x3e04 = 0x67cd (with odd parity)
  2. One level meter request: subid 2 (F0 00 20 0D 10 02 F7)

Never writes any mixer, volume, gain, phantom power, clock, or routing register.
Saves decoded output to artifacts/research/ucx2-live-dump.json.
"""
import ctypes
import fcntl
import json
import os
import select
import struct
import subprocess
import sys
import time
from pathlib import Path

SYSEX_HEAD = bytes([0xF0, 0x00, 0x20, 0x0D, 0x10])
DUMP_CMD = 0x3E0467CD  # register 0x3e04, value 0x67cd

# Linux ALSA sequencer constants (64-bit little-endian Linux x86_64)
SNDRV_SEQ_OPEN_DUPLEX = 3
SNDRV_SEQ_EVENT_SYSEX = 130
SNDRV_SEQ_EVENT_LENGTH_VARIABLE = 1 << 2
SNDRV_SEQ_EVENT_LENGTH_MASK = 3 << 2
SNDRV_SEQ_QUEUE_DIRECT = 253
SNDRV_SEQ_ADDRESS_SUBSCRIBERS = 254

SNDRV_SEQ_PORT_CAP_READ = 1 << 0
SNDRV_SEQ_PORT_CAP_WRITE = 1 << 1
SNDRV_SEQ_PORT_CAP_SUBS_READ = 1 << 5
SNDRV_SEQ_PORT_CAP_SUBS_WRITE = 1 << 6
SNDRV_SEQ_PORT_CAP_NO_EXPORT = 1 << 7
SNDRV_SEQ_PORT_CAP_INACTIVE = 1 << 8
SNDRV_SEQ_PORT_CAP_UMP_ENDPOINT = 1 << 9

SNDRV_SEQ_PORT_TYPE_MIDI_GENERIC = 1 << 1
SNDRV_SEQ_PORT_TYPE_APPLICATION = 1 << 20

# _IOC(dir, type, nr, size)
def _ioc(d, t, nr, sz):
    return (d << 30) | (sz << 16) | (ord(t) << 8) | nr

_IOC_READ = 2
_IOC_WRITE = 1
_IOC_RW = 3

# Exact struct sizes from linux/sound/asequencer.h on x86_64
SZ_CLIENT_INFO = 188
SZ_PORT_INFO = 168
SZ_PORT_SUBSCRIBE = 80
SZ_CLIENT_POOL = 88
SZ_SEQ_EVENT = 28

IOCTL_CLIENT_ID = _ioc(_IOC_READ, "S", 0x01, 4)
IOCTL_GET_CLIENT_INFO = _ioc(_IOC_RW, "S", 0x10, SZ_CLIENT_INFO)
IOCTL_SET_CLIENT_INFO = _ioc(_IOC_WRITE, "S", 0x11, SZ_CLIENT_INFO)
IOCTL_CREATE_PORT = _ioc(_IOC_RW, "S", 0x20, SZ_PORT_INFO)
IOCTL_GET_PORT_INFO = _ioc(_IOC_RW, "S", 0x22, SZ_PORT_INFO)
IOCTL_SUBSCRIBE_PORT = _ioc(_IOC_WRITE, "S", 0x30, SZ_PORT_SUBSCRIBE)
IOCTL_GET_CLIENT_POOL = _ioc(_IOC_RW, "S", 0x4B, SZ_CLIENT_POOL)
IOCTL_SET_CLIENT_POOL = _ioc(_IOC_WRITE, "S", 0x4C, SZ_CLIENT_POOL)
IOCTL_QUERY_NEXT_CLIENT = _ioc(_IOC_RW, "S", 0x51, SZ_CLIENT_INFO)
IOCTL_QUERY_NEXT_PORT = _ioc(_IOC_RW, "S", 0x52, SZ_PORT_INFO)


def odd_parity(word: int) -> int:
    w = word & 0x7FFFFFFF
    if bin(w).count("1") % 2 == 0:
        w |= 0x80000000
    return w


def put_word(w: int) -> bytes:
    return bytes((w >> (7 * i)) & 0x7F for i in range(5))


def get_word(p: bytes) -> int:
    w = 0
    for i in range(5):
        w |= (p[i] & 0x7F) << (7 * i)
    return w


def make_reg_msg(word: int) -> bytes:
    return SYSEX_HEAD + bytes([0]) + put_word(odd_parity(word)) + bytes([0xF7])


def make_level_req() -> bytes:
    return SYSEX_HEAD + bytes([2, 0xF7])


def make_sysex_event(src_client: int, src_port: int, payload: bytes) -> bytes:
    # struct snd_seq_event (28 bytes on x86_64):
    # type(B), flags(B), tag(B), queue(B), time(8B), src(BB), dst(BB), ext(len:I, ptr:Q)
    hdr = struct.pack(
        "<BBBBIIBBBBII",
        SNDRV_SEQ_EVENT_SYSEX,
        SNDRV_SEQ_EVENT_LENGTH_VARIABLE,
        0,
        SNDRV_SEQ_QUEUE_DIRECT,
        0,
        0,
        src_client,
        src_port,
        SNDRV_SEQ_ADDRESS_SUBSCRIBERS,
        0,
        len(payload),
        0,
    ) + b"\x00\x00\x00\x00"
    assert len(hdr) == 28, len(hdr)
    return hdr + payload


def probe_ucx2(capture_seconds: float = 2.0) -> dict:
    # First check actual struct sizes with a quick sanity check
    result = {
        "device_found": False,
        "client": None,
        "port": None,
        "card": None,
        "client_name": None,
        "sysex_count": 0,
        "registers": {},
        "meter_packets": {},
        "unknown_subids": [],
        "raw_messages_summary": [],
        "alsa_stream0": "",
        "pactl_card_info": "",
        "errors": [],
    }

    try:
        card_stream = Path("/proc/asound/card3/stream0")
        if card_stream.exists():
            result["alsa_stream0"] = card_stream.read_text(errors="replace")
    except OSError as e:
        result["errors"].append(f"stream0 read: {e}")

    try:
        env = dict(os.environ, LC_ALL="C")
        proc = subprocess.run(
            ["pactl", "list", "cards"],
            capture_output=True, text=True, timeout=3, env=env,
        )
        if proc.returncode == 0:
            chunks = proc.stdout.split("Card #")
            for ch in chunks:
                if "Fireface UCX II" in ch or "2a39" in ch:
                    result["pactl_card_info"] = "Card #" + ch[:3000]
                    break
    except Exception as e:
        result["errors"].append(f"pactl: {e}")

    try:
        fd = os.open("/dev/snd/seq", os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError as e:
        result["errors"].append(f"open /dev/snd/seq: {e}")
        return result

    try:
        # Query our client ID
        cid_buf = bytearray(4)
        fcntl.ioctl(fd, IOCTL_CLIENT_ID, cid_buf)
        me_client = struct.unpack_from("<i", cid_buf, 0)[0]

        # Set client name
        ci = bytearray(SZ_CLIENT_INFO)
        struct.pack_into("<i", ci, 0, me_client)
        fcntl.ioctl(fd, IOCTL_GET_CLIENT_INFO, ci)
        name_bytes = b"LinuxFace Mixer Probe\x00"
        ci[8:8 + len(name_bytes)] = name_bytes
        fcntl.ioctl(fd, IOCTL_SET_CLIENT_INFO, ci)

        # Increase input pool so full dump fits
        pool = bytearray(SZ_CLIENT_POOL)
        struct.pack_into("<i", pool, 0, me_client)
        try:
            fcntl.ioctl(fd, IOCTL_GET_CLIENT_POOL, pool)
            cur_in = struct.unpack_from("<i", pool, 8)[0]
            if cur_in < 8000:
                struct.pack_into("<i", pool, 8, 8000)
                fcntl.ioctl(fd, IOCTL_SET_CLIENT_POOL, pool)
        except OSError as e:
            result["errors"].append(f"set_pool: {e}")

        # Find Fireface UCX II client and control port 1
        target_client = None
        target_port = None
        target_name = None
        target_card = None

        qci = bytearray(SZ_CLIENT_INFO)
        struct.pack_into("<i", qci, 0, -1)
        while True:
            try:
                fcntl.ioctl(fd, IOCTL_QUERY_NEXT_CLIENT, qci)
            except OSError:
                break
            cnum = struct.unpack_from("<i", qci, 0)[0]
            cname = bytes(qci[8:72]).split(b"\x00", 1)[0].decode("utf-8", "replace")
            if cname.startswith("Fireface UCX II"):
                target_client = cnum
                target_name = cname
                # struct snd_seq_client_info: card is at offset 124 on x86_64
                # client(4), type(4), name(64), filter(4), multicast(8), event_filter(32), num_ports(4), event_lost(4), card(4)
                target_card = struct.unpack_from("<i", qci, 124)[0]
                # Query ports
                ports = []
                qpi = bytearray(SZ_PORT_INFO)
                qpi[0] = cnum & 0xFF
                qpi[1] = 255
                while len(ports) < 16:
                    try:
                        fcntl.ioctl(fd, IOCTL_QUERY_NEXT_PORT, qpi)
                    except OSError:
                        break
                    pnum = qpi[1]
                    # struct snd_seq_port_info: addr(2), name(64), pad(2), capability(I at 68), type(I at 72)
                    caps = struct.unpack_from("<I", qpi, 68)[0]
                    if caps & (SNDRV_SEQ_PORT_CAP_UMP_ENDPOINT | SNDRV_SEQ_PORT_CAP_INACTIVE):
                        continue
                    need = (
                        SNDRV_SEQ_PORT_CAP_READ
                        | SNDRV_SEQ_PORT_CAP_WRITE
                        | SNDRV_SEQ_PORT_CAP_SUBS_READ
                        | SNDRV_SEQ_PORT_CAP_SUBS_WRITE
                    )
                    if (caps & need) == need:
                        pname = bytes(qpi[2:66]).split(b"\x00", 1)[0].decode("utf-8", "replace")
                        ports.append((pnum, pname, caps))
                if len(ports) >= 2:
                    target_port = ports[1][0]
                result["ports_found"] = ports
                break

        if target_client is None or target_port is None:
            result["errors"].append(f"UCX II control port not found (client={target_client}, port={target_port})")
            return result

        result["device_found"] = True
        result["client"] = target_client
        result["port"] = target_port
        result["card"] = target_card
        result["client_name"] = target_name

        # Create local port
        pi = bytearray(SZ_PORT_INFO)
        pi[0] = me_client & 0xFF
        pname = b"Probe\x00"
        pi[2:2 + len(pname)] = pname
        struct.pack_into(
            "<I", pi, 68,
            SNDRV_SEQ_PORT_CAP_READ | SNDRV_SEQ_PORT_CAP_WRITE | SNDRV_SEQ_PORT_CAP_NO_EXPORT,
        )
        struct.pack_into(
            "<I", pi, 72,
            SNDRV_SEQ_PORT_TYPE_MIDI_GENERIC | SNDRV_SEQ_PORT_TYPE_APPLICATION,
        )
        fcntl.ioctl(fd, IOCTL_CREATE_PORT, pi)
        me_port = pi[1]

        # Subscribe bidirectionally
        sub = bytearray(SZ_PORT_SUBSCRIBE)
        sub[0], sub[1], sub[2], sub[3] = target_client, target_port, me_client, me_port
        fcntl.ioctl(fd, IOCTL_SUBSCRIBE_PORT, sub)

        sub2 = bytearray(SZ_PORT_SUBSCRIBE)
        sub2[0], sub2[1], sub2[2], sub2[3] = me_client, me_port, target_client, target_port
        fcntl.ioctl(fd, IOCTL_SUBSCRIBE_PORT, sub2)

        def send_sysex(data: bytes):
            pkt = make_sysex_event(me_client, me_port, data)
            os.write(fd, pkt)

        # Send ONLY dump request and level request
        dump_pkt = make_reg_msg(DUMP_CMD)
        lvl_pkt = make_level_req()
        send_sysex(dump_pkt)
        time.sleep(0.05)
        send_sysex(lvl_pkt)

        # Capture replies
        sysex_buf = bytearray()
        in_sysex = False
        deadline = time.monotonic() + capture_seconds
        last_lvl = time.monotonic()

        while time.monotonic() < deadline:
            if time.monotonic() - last_lvl > 0.4:
                try:
                    send_sysex(lvl_pkt)
                except OSError:
                    pass
                last_lvl = time.monotonic()
            rem = max(0.01, min(0.1, deadline - time.monotonic()))
            r, _, _ = select.select([fd], [], [], rem)
            if not r:
                continue
            try:
                chunk = os.read(fd, 16384)
            except BlockingIOError:
                continue
            except OSError as e:
                result["errors"].append(f"read: {e}")
                continue
            off = 0
            while off + 28 <= len(chunk):
                ev_type, ev_flags = chunk[off], chunk[off + 1]
                src_c, src_p = chunk[off + 12], chunk[off + 13]
                if (ev_flags & SNDRV_SEQ_EVENT_LENGTH_MASK) != SNDRV_SEQ_EVENT_LENGTH_VARIABLE:
                    off += 28
                    continue
                ext_len = struct.unpack_from("<I", chunk, off + 16)[0] & 0x3FFFFFFF
                off += 28
                if off + ext_len > len(chunk):
                    break
                if ev_type == SNDRV_SEQ_EVENT_SYSEX and src_c == target_client and src_p == target_port:
                    data = chunk[off:off + ext_len]
                    for b in data:
                        if b == 0xF0:
                            in_sysex = True
                            sysex_buf = bytearray([b])
                        elif not in_sysex:
                            continue
                        elif b >= 0xF8:
                            continue
                        elif b & 0x80 and b != 0xF7:
                            in_sysex = False
                        else:
                            sysex_buf.append(b)
                            if b == 0xF7:
                                _handle_msg(bytes(sysex_buf), result)
                                in_sysex = False
                off += ((ext_len + 27) // 28) * 28

    finally:
        os.close(fd)

    return result


def _handle_msg(msg: bytes, result: dict):
    if len(msg) < 7 or not msg.startswith(SYSEX_HEAD) or msg[-1] != 0xF7:
        result["raw_messages_summary"].append(f"non-rme len={len(msg)} head={msg[:6].hex()}")
        return
    result["sysex_count"] += 1
    subid = msg[5]
    payload = msg[6:-1]
    n_words = len(payload) // 5
    result["raw_messages_summary"].append(
        f"subid={subid} bytes={len(msg)} words={n_words} rem={len(payload) % 5}"
    )
    if subid == 0:
        for i in range(n_words):
            w = get_word(payload[i * 5:(i + 1) * 5])
            reg = (w >> 16) & 0x7FFF
            val = w & 0xFFFF
            signed_val = val - 0x10000 if val >= 0x8000 else val
            parity_bit = (w >> 31) & 1
            result["registers"][f"0x{reg:04x}"] = {
                "val": val,
                "hex": f"0x{val:04x}",
                "signed": signed_val,
                "parity": parity_bit,
                "raw": f"0x{w:08x}",
            }
    elif 1 <= subid <= 5:
        channels = []
        for i in range(n_words // 3):
            lo = get_word(payload[(i * 3) * 5:(i * 3 + 1) * 5])
            hi = get_word(payload[(i * 3 + 1) * 5:(i * 3 + 2) * 5])
            pk = get_word(payload[(i * 3 + 2) * 5:(i * 3 + 3) * 5])
            channels.append({
                "ch": i,
                "rms_lo": f"0x{lo:08x}",
                "rms_hi": f"0x{hi:08x}",
                "peak_raw": f"0x{pk:08x}",
                "peak_low4": pk & 0xF,
                "peak_shift4_24": f"0x{(pk >> 4) & 0xFFFFFF:06x}",
                "peak_bit27": (pk >> 27) & 1,
                "peak_bits28_31": (pk >> 28) & 0xF,
            })
        key = f"subid_{subid}"
        # Keep the latest packet for each subid
        result["meter_packets"][key] = {
            "n_words": n_words,
            "n_channels": n_words // 3,
            "rem_words": n_words % 3,
            "channels": channels,
        }
    else:
        result["unknown_subids"].append({"subid": subid, "len": len(msg), "head": msg[:16].hex()})


def print_summary(res: dict):
    print(f"Found: {res['device_found']} | Client: {res['client']}:{res['port']} ({res['client_name']}) | Card: {res['card']}")
    print(f"SysEx packets: {res['sysex_count']} | Unique registers: {len(res['registers'])}")
    if res["errors"]:
        print("Errors:", res["errors"])
    regs = res["registers"]
    # Key system registers
    print("\n--- Global / System / Clock / Status Registers (0x3000..0x30ff, 0x3e00..0x3fff) ---")
    for k in sorted(regs.keys()):
        r = int(k, 16)
        if (0x3000 <= r <= 0x30FF) or r >= 0x3E00:
            v = regs[k]
            print(f"  {k}: {v['hex']} (u={v['val']:5d}, s={v['signed']:6d})")
    print("\n--- Channel 0 (AN 1 In) & Channel 20 (AN 1 Out) & Channel 26 (PH 7 Out) ---")
    for ch, label in [(0, "IN 0 (AN 1)"), (2, "IN 2 (AN 3)"), (4, "IN 4 (AN 5)"), (20, "OUT 0 (AN 1)"), (26, "OUT 6 (PH 7)")]:
        found = [(k, regs[k]) for k in sorted(regs.keys()) if (int(k, 16) >> 6) == ch and int(k, 16) < 0x1000]
        if found:
            print(f"  [{label}] {len(found)} regs:", ", ".join(f"0x{int(k,16)&0x3f:02x}={v['hex']}" for k, v in found))
    print("\n--- Room EQ Registers (0x3400..0x36ff) ---")
    req = [k for k in sorted(regs.keys()) if 0x3400 <= int(k, 16) <= 0x36FF]
    print(f"  Count: {len(req)}", req[:40])
    for k in req[:36]:
        v = regs[k]
        print(f"  {k}: {v['hex']} (u={v['val']}, s={v['signed']})")
    print("\n--- Meter Packets ---")
    for k, mp in sorted(res["meter_packets"].items()):
        sample = mp["channels"][:3]
        print(f"  {k}: words={mp['n_words']} ch={mp['n_channels']} rem={mp['rem_words']} sample={sample}")


if __name__ == "__main__":
    out_path = Path("artifacts/research/ucx2-live-dump.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # Fix exact struct snd_seq_event packing size check first using gcc if available
    res = probe_ucx2(capture_seconds=2.5)
    out_path.write_text(json.dumps(res, indent=2))
    print_summary(res)
    print(f"\nSaved full dump to {out_path}")
