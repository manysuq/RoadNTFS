#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Budget direct Rust frames for the isolated report-only Kbuild object.

Do not infer a total kernel stack bound from these numbers. The named
external calls require independent caller/callee and kernel-stack review.
"""
import json,re,subprocess,sys
from collections import defaultdict
from functools import lru_cache
from frames import raw_sizes

ROOT='rntfs_st2_verify_ro'
LIMIT=8192
# The read-only path must not reach the old owner or write/flush callbacks.
BRIDGES={'memcpy','memset','bcmp','rntfs_read_disk','rntfs_read_disk_bulk',
         'rntfs_st2_ro_context','rntfs_st2_ro_compare','rntfs_direct_sha','__x86_return_thunk'}

def measure(obj):
    frames=raw_sizes(obj)
    raw={}
    for line in subprocess.check_output(['nm','-nS','--defined-only',obj],text=True).splitlines():
        p=line.split()
        if len(p)==4 and p[2] in ('T','t'):
            raw[p[3]]=(int(p[0],16),int(p[1],16))
    primary={}
    for name in frames:
        if name not in raw or not raw[name][1]:
            raise ValueError('frame without sized text symbol')
        addr,size=raw[name]
        if addr in primary and primary[addr]!=name:
            raise ValueError('ambiguous function start')
        primary[addr]=name
    calls=defaultdict(set); external=defaultdict(set); unresolved=defaultdict(set)
    owner=None
    for line in subprocess.check_output(['objdump','-drw','-j','.text',obj],text=True).splitlines():
        m=re.match(r'^([0-9a-f]+) <.*>:$',line)
        if m:
            owner=primary.get(int(m[1],16))
            continue
        if not owner: continue
        m=re.search(r'\b(callq?|jmpq?|lcall|ljmp|syscall|sysret)\s+([^\t]+)',line)
        if not m: continue
        op,operand=m.groups()
        if op not in ('call','callq','jmp','jmpq'):
            unresolved[owner].add(op);continue
        rel=re.search(r'R_X86_64_(?:PLT32|PC32)\s+(\S+)',line)
        if rel:
            target=rel[1].removesuffix('-0x4')
            if target in frames: calls[owner].add(target)
            else: external[owner].add(target)
            continue
        addr=re.match(r'([0-9a-f]+) ',operand)
        if not addr:
            unresolved[owner].add('unresolved control transfer');continue
        addr=int(addr[1],16)
        start,size=raw[owner]
        if op.startswith('jmp') and start<=addr<start+size: continue
        if addr in primary: calls[owner].add(primary[addr])
        else: unresolved[owner].add('control transfer not to known text')
    if ROOT not in frames: raise ValueError('missing report-only entry')
    names=set();boundaries={}
    def display(n):
        return subprocess.check_output(['c++filt','-s','rust',n],text=True).strip()
    def allowed(n):
        if n in BRIDGES:return True
        d=display(n)
        return re.match(r'^core(?:\[[0-9a-f]+\])?::(?:panicking::|slice::index::|str::converts::)',d) is not None
    active=set()
    @lru_cache(None)
    def visit(n):
        if n in active: raise ValueError('recursive direct call')
        if unresolved[n]: raise ValueError('unresolved transfer in reachable function')
        active.add(n);names.add(n)
        frame=frames[n]+8 # explicit conservative return address per edge
        result=frame; outgoing={}
        for x in external[n]:
            if not allowed(x): raise ValueError('unexpected external boundary: '+display(x))
            outgoing[x]=frame
        for child in calls[n]:
            size,edges=visit(child)
            result=max(result,frame+size)
            for x,v in edges.items():outgoing[x]=max(outgoing.get(x,0),frame+v)
        active.remove(n)
        return result,outgoing
    top,boundaries=visit(ROOT)
    return dict(internal_frames_bytes=top,limit_bytes=LIMIT,reachable_frames=len(names),
                external_prefix_bytes={display(k):v for k,v in sorted(boundaries.items())},
                reachable_direct_graph_acyclic=True,whole_call_proven=False)

def main():
    if len(sys.argv)!=2:return 2
    try:
        result=measure(sys.argv[1])
    except (ValueError,OSError,KeyError,subprocess.CalledProcessError) as e:
        print(str(e),file=sys.stderr);return 2
    print(json.dumps(result,sort_keys=True))
    return int(result['internal_frames_bytes']>LIMIT)
if __name__=='__main__':raise SystemExit(main())
