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

def raw_sizes(obj):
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
    def score(b, start, end):
        # Each record consists of an 8-byte address relocation and one ULEB128.
        if (start < 0 or end > len(b) or not 9 <= end-start <= 18
                or b[start:start+8] != bytes(8) or b[end-1] >= 128
                or any(v < 128 for v in b[start+8:end-1])):
            raise ValueError('unsupported stack entry encoding')
        return sum((v & 127) << (7*i) for i,v in enumerate(b[start+8:end]))
    names, values = [], []
    for section_i,s in enumerate(sh):
        if name(s) != '.stack_sizes':
            continue
        b = data(s)
        # Kbuild normally turns function-sections *off*. Unlike the standalone
        # comparison object, this has many entries referencing offsets of .text.
        # Resolve the original section, symbols and addends rather than assuming
        # nm order or silently turning function-sections back on.
        target = name(sh[s[6]])
        if target.startswith('.text.'):
            names.append(target[6:])
            values.append(score(b, 0, len(b)))
            continue
        if target != '.text':
            raise ValueError('unknown stack record text section')
        linked = [x for x in sh if x[1] == 4 and x[7] == section_i]
        if len(linked) != 1 or linked[0][9] != 24:
            raise ValueError('expected one ELF64 RELA table')
        rela = linked[0]
        syms = sh[rela[6]]
        if syms[1] != 2 or syms[9] != 24:
            raise ValueError('expected ELF64 symbol table')
        st = list(struct.iter_unpack('<IBBHQQ',data(syms)))
        strs = data(sh[syms[6]])
        functions = {}
        for str_off,info,_,sec,addr,size in st:
            if info & 15 == 2 and sec == s[6] and size:
                n = strs[str_off:strs.index(0,str_off)].decode()
                functions.setdefault(addr,[]).append(n)
        offsets = {}
        for offset,info,addend in struct.iter_unpack('<QQq',data(rela)):
            si = info >> 32
            if (info & 0xffffffff != 1 or si >= len(st)
                    or st[si][3] != s[6] or offset in offsets):
                raise ValueError('unknown or duplicate stack relocation')
            addr = st[si][4] + addend
            if addr not in functions:
                raise ValueError('stack relocation lacks a function symbol')
            offsets[offset] = functions[addr]
        positions = sorted(offsets)
        if not positions or positions[0] != 0:
            raise ValueError('missing first stack record')
        for a,z in zip(positions,positions[1:]+[len(b)]):
            frame = score(b,a,z)
            for func in offsets[a]:
                names.append(func)
                values.append(frame)
    if not names:
        raise ValueError('no .stack_sizes records')
    raw = {}
    for symbol, value in zip(names, values):
        raw[symbol] = max(raw.get(symbol, 0), value)
    return raw

def sizes(obj):
    raw = raw_sizes(obj)
    names, values = list(raw), list(raw.values())
    fields = subprocess.check_output(['c++filt', '-s', 'rust'],
             input='\n'.join(names)+'\n', text=True).splitlines()
    if len(fields) != len(names):
        raise ValueError('demangler record mismatch')
    found = {}
    for symbol, value in zip(fields, values):
        symbol = re.sub(r'::h[0-9a-f]{16}$','',symbol)
        symbol = re.sub(r'^parser\[[0-9a-f]+\]::','parser::',symbol)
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
