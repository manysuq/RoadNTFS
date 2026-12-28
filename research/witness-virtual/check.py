#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary content tests. No interruption, corruption or device IO."""
from compare import certificate, struct, rg, B
a=bytes(B); b=bytes([0xff])*B
last=bytearray(a);last[-1]=128
old=[a,a,b,last];new=[a,last,a,a]
z=certificate(bytes(B),61,old,new)
assert z[:8]==b'WSCLEAN1' and struct.unpack_from('<5I',z,1680)==(61,65536,65535,0,65534)
assert struct.unpack_from('<I',z,B-4)[0]==rg.typed.crc(z[:-4])
print('WITNESS_CLEAN_CERTIFICATES_PASS')
