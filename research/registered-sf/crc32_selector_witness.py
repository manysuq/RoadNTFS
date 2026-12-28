# SPDX-License-Identifier: GPL-2.0-only
"""Pure CRC arithmetic for S-PERSISTENCE-ANALYSIS.md; no disk I/O."""
import struct
import zlib

PAGE = 4096
q = bytes(PAGE)
p = bytes.fromhex("410671db01") + bytes(PAGE - 5)
r = bytes([0x42]) * PAGE
t = bytes([0xA5]) * PAGE
assert len(p) == len(q) == PAGE
assert p != q and t not in (p, q)
assert p[512:] == q[512:]  # only one 512-byte sector differs


def fields(first):
    pages = (first, r, r, r)
    vector = struct.pack("<4I", *(zlib.crc32(page) for page in pages))
    return zlib.crc32(first), zlib.crc32(b"".join(pages)), vector, zlib.crc32(vector)


a = fields(q)
b = fields(p)
assert a == b
assert a == (
    0xC71C0011,
    0xCD333754,
    bytes.fromhex("11001cc7581e9923581e9923581e9923"),
    0xDFDDD12C,
)
print(f"page={a[0]:08x} payload={a[1]:08x} vector={a[2].hex()} vector_crc={a[3]:08x}")
print("Distinct 4KiB payloads; both existing S checksum fields identical.")
