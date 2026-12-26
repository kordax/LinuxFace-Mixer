#!/usr/bin/env python3
"""Restore connected RME Fireface UCX II to exact user settings:
- CC Mix = 1 (8 Ch. + Phones)
- Main AN 1/2 centered at 0.0 dB, unmuted, stereo
- Phones PH 7/8 centered at -8.5 dB, unmuted, stereo, volcal -5.50 dB, Low gain
- IN 1/2 stereo, gain 0, 48V off; IN 3/4 mono, ref +4dBu, Hi-Z on
Sends single-word SysEx writes with 35ms pacing to avoid USB MIDI FIFO drops.
"""
import fcntl
import os
import struct
import sys
import time

SYSEX_HEAD = bytes([0xF0, 0x00, 0x20, 0x0D, 0x10])
KEEPALIVE_CMD = 0x3F000000

SNDRV_SEQ_EVENT_SYSEX = 130
SNDRV_SEQ_EVENT_LENGTH_VARIABLE = 1 << 2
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


def _ioc(d, t, nr, sz):
    return (d << 30) | (sz << 16) | (ord(t) << 8) | nr


SZ_CLIENT_INFO = 188
SZ_PORT_INFO = 168
SZ_PORT_SUBSCRIBE = 80
SZ_CLIENT_POOL = 88

IOCTL_CLIENT_ID = _ioc(2, "S", 0x01, 4)
IOCTL_GET_CLIENT_INFO = _ioc(3, "S", 0x10, SZ_CLIENT_INFO)
IOCTL_SET_CLIENT_INFO = _ioc(1, "S", 0x11, SZ_CLIENT_INFO)
IOCTL_CREATE_PORT = _ioc(3, "S", 0x20, SZ_PORT_INFO)
IOCTL_SUBSCRIBE_PORT = _ioc(1, "S", 0x30, SZ_PORT_SUBSCRIBE)
IOCTL_GET_CLIENT_POOL = _ioc(3, "S", 0x4B, SZ_CLIENT_POOL)
IOCTL_SET_CLIENT_POOL = _ioc(1, "S", 0x4C, SZ_CLIENT_POOL)
IOCTL_QUERY_NEXT_CLIENT = _ioc(3, "S", 0x51, SZ_CLIENT_INFO)
IOCTL_QUERY_NEXT_PORT = _ioc(3, "S", 0x52, SZ_PORT_INFO)


def odd_parity(word: int) -> int:
    w = word & 0x7FFFFFFF
    if bin(w).count("1") % 2 == 0:
        w |= 0x80000000
    return w


def put_word(w: int) -> bytes:
    return bytes((w >> (7 * i)) & 0x7F for i in range(5))


def reg_cmd(reg: int, val: int) -> int:
    return ((reg & 0x7FFF) << 16) | (val & 0xFFFF)


def make_reg_msg(word: int) -> bytes:
    return SYSEX_HEAD + bytes([0]) + put_word(odd_parity(word)) + bytes([0xF7])


def make_sysex_event(src_client: int, src_port: int, payload: bytes) -> bytes:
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
    return hdr + payload


def build_restore_commands() -> list[tuple[int, str]]:
    cmds = [
        # Control room Main Mono off (stereo)
        (reg_cmd(0x3051, 0), "CTLROOM_MAINMONO = 0 (stereo)"),
    ]

    # Exact pre-15:37 IN 1/2 (Mic/Line): mute=0, stereo=1, gain=0, 48V=0
    for ch, name in ((0, "IN1"), (1, "IN2")):
        base = ch * 0x40
        cmds.extend([
            (reg_cmd(base + 0x00, 0), f"{name} mute = 0"),
            (reg_cmd(base + 0x02, 1), f"{name} stereo = 1"),
            (reg_cmd(base + 0x08, 0), f"{name} gain = 0"),
            (reg_cmd(base + 0x09, 0), f"{name} 48V = 0"),
        ])

    # Exact pre-15:37 IN 3/4 (Inst/Line): mute=0, stereo=0, ref=+4dBu(1), Hi-Z=1
    for ch, name in ((2, "IN3"), (3, "IN4")):
        base = ch * 0x40
        cmds.extend([
            (reg_cmd(base + 0x00, 0), f"{name} mute = 0"),
            (reg_cmd(base + 0x02, 0), f"{name} stereo = 0"),
            (reg_cmd(base + 0x09, 1), f"{name} ref = +19dBu(1)"),
            (reg_cmd(base + 0x0B, 1), f"{name} Hi-Z = 1"),
        ])

    # Exact centered OUT 1/2 (Main AN 1/2): vol=0, pan=0, mute=0, stereo=1, ref=1, crossfeed=0, volcal=0
    for o, name in ((0, "AN1"), (1, "AN2")):
        base = 0x0500 + o * 0x40
        cmds.extend([
            (reg_cmd(base + 0x00, 0), f"{name} vol = 0.0 dB"),
            (reg_cmd(base + 0x01, 0), f"{name} pan = 0 (center)"),
            (reg_cmd(base + 0x02, 0), f"{name} mute = 0"),
            (reg_cmd(base + 0x04, 1), f"{name} stereo = 1"),
            (reg_cmd(base + 0x09, 1), f"{name} ref = +13dBu(1)"),
            (reg_cmd(base + 0x0A, 0), f"{name} crossfeed = 0"),
            (reg_cmd(base + 0x0B, 0), f"{name} volcal = 0.00 dB"),
        ])

    # Exact centered pre-15:37 OUT 7/8 (Phones PH 7/8): vol=-85 (-8.5 dB), pan=0, mute=0, stereo=1, gain=0 (Low), crossfeed=0, volcal=-550 (-5.50 dB)
    for o, name in ((6, "PH7"), (7, "PH8")):
        base = 0x0500 + o * 0x40
        cmds.extend([
            (reg_cmd(base + 0x00, (-85) & 0xFFFF), f"{name} vol = -8.5 dB"),
            (reg_cmd(base + 0x01, 0), f"{name} pan = 0 (center)"),
            (reg_cmd(base + 0x02, 0), f"{name} mute = 0"),
            (reg_cmd(base + 0x04, 1), f"{name} stereo = 1"),
            (reg_cmd(base + 0x09, 0), f"{name} gain = Low(0)"),
            (reg_cmd(base + 0x0A, 0), f"{name} crossfeed = 0"),
            (reg_cmd(base + 0x0B, (-550) & 0xFFFF), f"{name} volcal = -5.50 dB"),
        ])

    # Clean symmetrical crosspoints for Main AN 1/2 and Phones PH 7/8
    unity = 0x9000  # 0.0 dB in RME crosspoint encoding
    cmds.extend([
        (reg_cmd(0x4020, unity), "PB1 -> AN1 = 0.0 dB"),
        (reg_cmd(0x4060, 0x0000), "PB1 -> AN2 = off"),
        (reg_cmd(0x4021, 0x0000), "PB2 -> AN1 = off"),
        (reg_cmd(0x4061, unity), "PB2 -> AN2 = 0.0 dB"),
        (reg_cmd(0x41A0, unity), "PB1 -> PH7 = 0.0 dB"),
        (reg_cmd(0x41E0, 0x0000), "PB1 -> PH8 = off"),
        (reg_cmd(0x41A1, 0x0000), "PB2 -> PH7 = off"),
        (reg_cmd(0x41E1, unity), "PB2 -> PH8 = 0.0 dB"),
        (reg_cmd(0x41A6, 0x0000), "PB7 -> PH7 = off"),
        (reg_cmd(0x41E7, 0x0000), "PB8 -> PH8 = off"),
    ])

    # Finally switch UCX II CC Mix back to 8 Ch. + Phones (value 1)
    cmds.append((reg_cmd(0x307B, 1), "HARDWARE_CCMIX = 1 (8 Ch. + Phones)"))
    return cmds


def main() -> int:
    fd = os.open("/dev/snd/seq", os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        cid_buf = bytearray(4)
        fcntl.ioctl(fd, IOCTL_CLIENT_ID, cid_buf)
        me_client = struct.unpack_from("<i", cid_buf, 0)[0]

        ci = bytearray(SZ_CLIENT_INFO)
        struct.pack_into("<i", ci, 0, me_client)
        fcntl.ioctl(fd, IOCTL_GET_CLIENT_INFO, ci)
        nb = b"LinuxFace Mixer Restore\x00"
        ci[8:8 + len(nb)] = nb
        fcntl.ioctl(fd, IOCTL_SET_CLIENT_INFO, ci)

        pool = bytearray(SZ_CLIENT_POOL)
        struct.pack_into("<i", pool, 0, me_client)
        fcntl.ioctl(fd, IOCTL_GET_CLIENT_POOL, pool)
        struct.pack_into("<i", pool, 8, 8000)
        fcntl.ioctl(fd, IOCTL_SET_CLIENT_POOL, pool)

        target_client = None
        target_port = None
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
                ports = []
                qpi = bytearray(SZ_PORT_INFO)
                qpi[0] = cnum & 0xFF
                qpi[1] = 255
                while len(ports) < 16:
                    try:
                        fcntl.ioctl(fd, IOCTL_QUERY_NEXT_PORT, qpi)
                    except OSError:
                        break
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
                        ports.append(qpi[1])
                if len(ports) >= 2:
                    target_port = ports[1]
                break

        if target_client is None or target_port is None:
            print("ERROR: RME Fireface UCX II control port not found", file=sys.stderr)
            return 1

        pi = bytearray(SZ_PORT_INFO)
        pi[0] = me_client & 0xFF
        pn = b"Restore\x00"
        pi[2:2 + len(pn)] = pn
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

        sub = bytearray(SZ_PORT_SUBSCRIBE)
        sub[0], sub[1], sub[2], sub[3] = target_client, target_port, me_client, me_port
        fcntl.ioctl(fd, IOCTL_SUBSCRIBE_PORT, sub)
        sub2 = bytearray(SZ_PORT_SUBSCRIBE)
        sub2[0], sub2[1], sub2[2], sub2[3] = me_client, me_port, target_client, target_port
        fcntl.ioctl(fd, IOCTL_SUBSCRIBE_PORT, sub2)

        def drain():
            while True:
                try:
                    os.read(fd, 16384)
                except (BlockingIOError, OSError):
                    break

        def send_word(word: int):
            os.write(fd, make_sysex_event(me_client, me_port, make_reg_msg(word)))

        print(f"Connected to Fireface UCX II at ALSA seq {target_client}:{target_port}")
        send_word(KEEPALIVE_CMD)
        time.sleep(0.05)
        drain()

        cmds = build_restore_commands()
        for word, desc in cmds:
            send_word(word)
            time.sleep(0.035)
            drain()
            print(f"  OK: {desc} (0x{word:08x})")

        print(f"Completed {len(cmds)} paced single-word writes.")
        return 0
    finally:
        os.close(fd)


if __name__ == "__main__":
    raise SystemExit(main())
