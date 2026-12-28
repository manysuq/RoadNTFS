#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Independent bytewise zlib-compatible identity for the fixed 4-KiB shift."""
import binascii,random
B=4096;U=(1<<32)-1
basis=[binascii.crc32(bytes(B),(1<<i)^U)^U for i in range(32)]
table=[[0for _ in range(256)]for _ in range(4)]
for i in range(4):
    for j in range(256):
        for k in range(8):
            if (j>>k)&1:table[i][j]^=basis[i*8+k]
def combine(a,c):
    for i in range(4):c^=table[i][(a>>(8*i))&255]
    return c
r=random.Random(27451)
for n in (1,2,3,7,32,256,2048):
    a=ref=0
    for _ in range(n):
        p=r.randbytes(B);a=combine(a,binascii.crc32(p));ref=binascii.crc32(p,ref)
        assert a==ref
print('CRC32_FIXED_SHIFT_PASS')
