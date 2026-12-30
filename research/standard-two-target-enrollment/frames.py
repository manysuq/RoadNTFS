#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check three x86-64 frame regressions on the *supplied* ELF relocatable.

Only individual compiler frames are checked, not whole calls, callbacks,
recursion, dynamic allocation or the running kernel's available headroom.
"""
import json
import re
import struct
import subprocess
import sys
from pathlib import Path

LIMITS = {
    'rntfs_st2_init': 1024,
    'parser::direct_native::parent::checked_scoped': 1024,
    'parser::direct_native::parent::walk': 768,
}

def sizes(obj):
    raw = Path(obj).read_bytes()
    if raw[:6] != b'\x7fELF\x02\x01':
        raise ValueError('ELF64 little-endian object required')
    h = struct.unpack_from('<16sHHIQQQIHHHHHH', raw)
    if h[1:3] != (1, 62) or h[11] != 64 or not 0 < h[13] < h[12]:
        raise ValueError('x86-64 relocatable with ordinary section table required')
    sh = [struct.unpack_from('<IIQQQQIIQQ', raw, h[6] + i*64) for i in range(h[12])]
    def data(s):
        if s[4]+s[5] > len(raw):
            raise ValueError('section outside object')
        return raw[s[4]:s[4]+s[5]]
    strings = data(sh[h[13]])
    def name(s):
        return strings[s[0]:strings.index(0, s[0])].decode()
    names, values = [], []
    for s in sh:
        if name(s) != '.stack_sizes':
            continue
        b = data(s)
        # One LLVM per-function section, with the pointer relocated at link.
        if not (9 <= len(b) <= 18 and b[:8] == bytes(8) and b[-1] < 128
                and all(v >= 128 for v in b[8:-1])):
            raise ValueError('unsupported stack entry encoding')
        target = name(sh[s[6]])
        if not target.startswith('.text.'):
            raise ValueError('function-sections required')
        names.append(target[6:])
        values.append(sum((v & 127) << (7*i) for i,v in enumerate(b[8:])))
    if not names:
        raise ValueError('no .stack_sizes records')
    fields = subprocess.check_output(['c++filt', '-s', 'rust'],
             input='\n'.join(names)+'\n', text=True).splitlines()
    if len(fields) != len(names):
        raise ValueError('demangler record mismatch')
    found = {}
    for symbol, value in zip(fields, values):
        symbol = re.sub(r'::h[0-9a-f]{16}$','',symbol)
        if symbol in LIMITS:
            found[symbol] = max(found.get(symbol, 0), value)
    if found.keys() != LIMITS.keys():
        raise ValueError('expected frame absent: '+str(sorted(LIMITS.keys()-found.keys())))
    return found

def main():
    if len(sys.argv) != 2:
        print('usage: frames.py parser.o',file=sys.stderr);return 2
    try:
        found = sizes(sys.argv[1])
    except (OSError,ValueError,IndexError,struct.error,subprocess.CalledProcessError) as e:
        print(str(e),file=sys.stderr);return 2
    ok = all(found[n] <= cap for n,cap in LIMITS.items())
    print(json.dumps({'frames_bytes': found, 'limits_bytes': LIMITS,
                      'individual_frames_pass': ok, 'whole_call_proven': False},sort_keys=True))
    return 0 if ok else 1

if __name__ == '__main__':
    raise SystemExit(main())
