"""DUML v1 framing for the SDC serial link.

The SDC serial protocol is DJI's standard DUML v1 frame, as used on DJI
drones, remotes and batteries (see dji-firmware-tools, comm_dat2pcap.py):

    0     0x55 start byte
    1-2   uint16 LE: bits 0-9 frame length (whole frame), bits 10-15 version (1)
    3     CRC8 of bytes 0-2 (poly 0x31 reflected, init 0x77)
    4     sender:   bits 0-4 device type, bits 5-7 device index
    5     receiver: same layout
    6-7   uint16 LE sequence number (a reply reuses the request's number)
    8     command type: bit 7 = this is a reply, bits 5-6 = ack wanted
          (0 none, 1 before exec, 2 after exec)
    9     command set
    10    command id
    11..  payload
    -2    CRC16 of everything before it (poly 0x1021 reflected, init 0x3692), LE

Byte 3 depends only on the length, so the frame types that used to be told
apart by it ("0x38", "0x9C", ...) are really told apart by frame length.
Command set + command id is the real frame type.

Pure Python, no dependencies. Run `python3 duml.py` for a self-test.
"""

DEVICE_TYPES = {
    0: "ANY", 1: "CAMERA", 2: "APP", 3: "FLYC", 4: "GIMBAL", 5: "CENTER",
    6: "RC", 7: "WIFI", 8: "DM368", 9: "HD", 10: "PC", 11: "BATTERY",
    12: "ESC", 13: "DM368_GND", 14: "OFDM", 15: "LED", 16: "GEAR", 21: "RTK",
}

HEADER_LEN = 11
MIN_FRAME_LEN = HEADER_LEN + 2


def crc8(data, crc=0x77):
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8C if crc & 1 else crc >> 1
    return crc


def crc16(data, crc=0x3692):
    # Same as the reflected CRC16 with init 0x496C used in host_mppt.py:
    # 0x496C bit-reversed is 0x3692.
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return crc


def device_name(b):
    return f"{DEVICE_TYPES.get(b & 0x1F, b & 0x1F)}[{b >> 5}]"


def encode(sender, receiver, seq, cmd_type, cmd_set, cmd_id, payload=b""):
    """Build a complete frame. sender/receiver are raw bytes (e.g. 0xAB)."""
    length = MIN_FRAME_LEN + len(payload)
    if length > 0x3FF:
        raise ValueError("payload too long for DUML v1")
    tag = length | (1 << 10)
    buf = bytearray([0x55, tag & 0xFF, tag >> 8])
    buf.append(crc8(buf))
    buf += bytes([sender, receiver, seq & 0xFF, (seq >> 8) & 0xFF,
                  cmd_type, cmd_set, cmd_id])
    buf += payload
    c = crc16(buf)
    return bytes(buf + bytes([c & 0xFF, c >> 8]))


def decode(frame):
    """Split one validated frame into its fields."""
    return {
        "length": len(frame),
        "sender": frame[4],
        "receiver": frame[5],
        "seq": frame[6] | (frame[7] << 8),
        "cmd_type": frame[8],
        "is_reply": bool(frame[8] & 0x80),
        "ack": (frame[8] >> 5) & 3,
        "cmd_set": frame[9],
        "cmd_id": frame[10],
        "payload": bytes(frame[HEADER_LEN:-2]),
    }


def frames(buf):
    """Yield every CRC-valid frame in a byte buffer, skipping garbage."""
    i = 0
    while i + MIN_FRAME_LEN <= len(buf):
        if buf[i] != 0x55:
            i += 1
            continue
        length = (buf[i + 1] | (buf[i + 2] << 8)) & 0x3FF
        if (length < MIN_FRAME_LEN or i + length > len(buf)
                or crc8(buf[i:i + 3]) != buf[i + 3]):
            i += 1
            continue
        f = buf[i:i + length]
        if crc16(f[:-2]) == (f[-2] | (f[-1] << 8)):
            yield bytes(f)
            i += length
        else:
            i += 1


def describe(frame):
    d = decode(frame)
    kind = "reply" if d["is_reply"] else f"req ack={d['ack']}"
    return (f"{device_name(d['sender'])} -> {device_name(d['receiver'])} "
            f"seq={d['seq']} {kind} cmd={d['cmd_set']:02X}/{d['cmd_id']:02X} "
            f"payload={d['payload'].hex(' ')}")


if __name__ == "__main__":
    # Frames built by host_mppt.py, with the CRCs it computes.
    known = [
        "55 0e 04 66 ab 00 01 00 40 00 01 01 37 91",
        "55 0e 04 66 ab eb 01 00 40 5a 01 01 b4 35",
        "55 0e 04 66 ab eb 01 00 40 5a 02 01 dc 1f",
        "55 17 04 38 ab 00 01 00 40 5a 03 01 64 14 fd 02 01 01 00 71 01 1e 6d",
    ]
    stream = b"\x00\xff" + b"".join(bytes.fromhex(k) for k in known)
    found = list(frames(stream))
    assert [f.hex(" ") for f in found] == known, found
    for f in found:
        d = decode(f)
        assert encode(d["sender"], d["receiver"], d["seq"], d["cmd_type"],
                      d["cmd_set"], d["cmd_id"], d["payload"]) == f
        print(describe(f))
    # Byte 3 is a function of length only (the old "Class_B" values).
    for length, old_name in [(14, 0x66), (23, 0x38), (24, 0x20),
                             (42, 0x9C), (203, 0x2D)]:
        tag = length | (1 << 10)
        assert crc8(bytes([0x55, tag & 0xFF, tag >> 8])) == old_name
    print("ok")
