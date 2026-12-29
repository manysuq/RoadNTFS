#!/usr/bin/env python3
"""Compare Rust placement/retention arithmetic against pinned public native
record bytes and the separately pinned independent DFIR parser. Static only."""
import argparse
import collections
import importlib.util
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import types
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'standard-native-reference' / 'reference_audit.py'
spec = importlib.util.spec_from_file_location('reference_audit',SOURCE)
ref = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ref)

def check(b, msg):
    if not b:
        raise ValueError(msg)

def fnv(data):
    h = 0xcbf29ce484222325
    for v in data:
        h = ((h ^ v) * 0x100000001b3) & ((1<<64)-1)
    return f'{h:016x}'

def trace_oracle(r,lsn,payload,flags):
    # Independent iterative span walker using the external parser's native
    # LSN mappings. No arithmetic from the Rust implementation is imported.
    p,off = r.parser.lsn_to_offset(lsn)
    seq = r.parser.lsn_to_seqnum(lsn)
    check(4 <= p < 512 and 64 <= off <= 4048, 'start geometry')
    cursor = 0
    rem = len(payload)
    rows = []
    actual_sources = []
    while True:
        hdr = 48 if not rows else 0
        take = min(rem,4096-off-hdr)
        rem -= take
        check(take>=0, 'negative fragment')
        pad = (8-len(payload)%8)%8 if rem==0 else 0
        rows.append((seq,p,off,hdr,cursor,take,pad))
        actual_sources.append(2 if p==47 else p)
        cursor += take
        end = off+hdr+take+pad
        check(end<=4096,'fragment extent')
        if rem==0:
            break
        p += 1
        if p==512:
            p,seq=4,seq+1
        off=64
    last_seq,last_page,last_off=seq,p,end
    skip=0
    if end>4048:
        skip=4096-end
        p+=1
        if p==512:
            p,seq=4,seq+1
        end=64
    nxt=r.parser.offset_to_lsn(p,end,seq)
    check(cursor==len(payload) and nxt>lsn,'span consistency')
    line=f"rec {lsn} {len(payload)} {flags} {len(rows)} {last_seq} {last_page} {last_off} {nxt} {skip} {fnv(payload)}"
    line += ''.join(' '+':'.join(map(str,f)) for f in rows)
    return line,nxt,rows,actual_sources

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--archive',required=True)
    p.add_argument('--dfir',required=True)
    p.add_argument('--trace-bin',required=True)
    a=p.parse_args()
    archive=ref.pinned(a.archive,ref.ARCHIVE,8*1024*1024)
    dbytes=ref.pinned(a.dfir,ref.DFIR,200000)
    d=types.ModuleType('pinned_dfir_external')
    exec(compile(dbytes,'pinned public dfir_ntfs/LogFile.py','exec'),d.__dict__)
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        log=z.read('SampleTinyNtfsVolume/$LogFile')
        part=z.read('SampleTinyNtfsVolume/partition.dd')
    check(ref.digest(log)==ref.LOG and ref.digest(part)==ref.PARTITION,'sample digest')
    # Independently resolve actual native $LogFile DATA from partition bytes.
    ref.SampleVolume(part,log)
    r=ref.Reference(log,d)
    cp=r.checkpoints()
    raw=list(r.parser.parse_ntfs_records(False))
    raw_exact={}
    truncated=[]
    rows={}
    multi=0
    header_only=0
    for rec in raw:
        l=rec.lsn
        check(l not in raw_exact,'duplicate historical LSN')
        h,b=r.lookup(l)
        if b!=rec.buf:
            # The known raw-only parser limitation: this dirty table crosses
            # logical page 47, which is not materialized in the circular file.
            check(l==1072576 and len(rec.buf)==464 and len(b)==3136 and
                  b[:464]==rec.buf and h['source_pages']==[46,2],
                  'unexpected independent raw historical disagreement')
            truncated.append(l)
            continue
        row,nxt,frags,sources=trace_oracle(r,l,b,h['flags'])
        check(sources==h['source_pages'],'actual historical physical source')
        raw_exact[l]=nxt
        rows[l]=row
        multi+=len(frags)>1
        header_only+=frags[0][4]==0 and len(frags)>1
    check(len(raw)==791 and len(raw_exact)==790 and truncated==[1072576],
          'native raw coverage')
    sorted_raw=sorted(raw_exact)
    adjacency=sum(raw_exact[x]==y for x,y in zip(sorted_raw,sorted_raw[1:]))
    check(adjacency==len(sorted_raw)-1,'observed historical packed successor links')
    # The additional checkpoint references are independently structurally
    # validated by ref.checkpoints(), but not all visible to raw DFIR scan.
    cp_lsns=set(c['restart_lsn'] for c in cp)
    for c in cp:
        for name in ('open_attributes','names','dirty_pages','transactions'):
            if c[name]:
                cp_lsns.add(c[name]['lsn'])
    extra=cp_lsns-set(rows)
    for l in cp_lsns:
        h,b=r.lookup(l)
        row,nxt,frags,sources=trace_oracle(r,l,b,h['flags'])
        check(sources==h['source_pages'],'checkpoint physical source')
        if l in rows:
            check(rows[l]==row,'consistent historical and checkpoint placement')
        rows[l]=row
        if l==1072576:
            check(nxt==1072982 and len(frags)==2,'dirty continuation to previous checkpoint')
        if l in (1072982,1073073):
            off=frags[-1][2]+sum(frags[-1][i] for i in (3,5,6))
            check(off in [t['next_record_off'] for t in r.tails],
                  'checkpoint explicit native tail end')
    # Compute conservative minimum by inspecting both roots plus all four
    # allocated entries in the actual older dirty page table.
    dependencies=[]
    unresolved=[]
    for rr,c in zip(r.rstr,cp):
        dependencies.extend([rr['current'],rr['oldest'],rr['restart'],c['checkpoint_start']])
        for name in ('open_attributes','names','dirty_pages','transactions'):
            if c[name]:
                dependencies.append(c[name]['lsn'])
        if c['dirty_pages']:
            _,_,data,_=r.op(c['dirty_pages']['lsn'])
            _,allocated=r.table(data)
            unresolved.extend(struct.unpack_from('<Q',data,off+24)[0] for off in allocated)
    dependencies.extend(unresolved)
    check(len(unresolved)==4 and all(unresolved),'observed dirty dependencies')
    oldest=min(dependencies)
    latest=max(x['current'] for x in r.rstr)
    h,b=r.lookup(latest)
    _,cursor,_,_=trace_oracle(r,latest,b,h['flags'])
    def remaining(lsn):
        og,_=r.parser.lsn_to_offset(oldest)
        ng,_=r.parser.lsn_to_offset(lsn)
        osq=r.parser.lsn_to_seqnum(oldest)
        nsq=r.parser.lsn_to_seqnum(lsn)
        return 508-((nsq-osq)*508+ng-og)
    header=[
        f"tails {r.tails[0]['destination']} {r.tails[1]['destination']} {r.tails[0]['end_lsn']} "
        f"{r.tails[1]['end_lsn']} {r.tails[0]['next_record_off']} {r.tails[1]['next_record_off']}",
        f"retention {oldest} {latest} {len(unresolved)} {cursor} {remaining(cursor)}",
    ]
    n=cursor;last=0
    for size in (40,112,3136):
        last=n
        # Exact client length and location, only arithmetic. The zero bytes
        # here are not written anywhere and do not encode native operations.
        _,n,_,_=trace_oracle(r,n,bytes(size),0)
    header.append(f"hypothetical 3 {40+112+3136} {cursor} {last} {n} {remaining(n)}")
    lsns=sorted(rows)
    result=subprocess.run([a.trace_bin,*map(str,lsns)],input=log,stdout=subprocess.PIPE,check=True)
    actual=result.stdout.decode('ascii').splitlines()
    expected=header+[rows[l] for l in lsns]
    if actual!=expected:
        for i,(x,y) in enumerate(zip(actual,expected)):
            if x!=y:
                raise ValueError(f'first structural difference row {i}: observed {x}; expected {y}')
        raise ValueError(f'row count disagreement: {len(actual)} != {len(expected)}')
    check(not r.parser.writable and r.stream.getvalue()==log and
          ref.digest(log)==ref.LOG and ref.digest(part)==ref.PARTITION,'reference changed')
    print(json.dumps(dict(scope='static pinned synthetic native reference; hypothetical layout only',
                          raw_dfir_records=len(raw),raw_payloads_agree=len(raw_exact),
                          raw_truncated_dirty_table_lsn=truncated[0],
                          raw_packed_successors_agree=adjacency,raw_multipage=multi,
                          raw_header_only_first_page=header_only,checkpoint_structural_extra=len(extra),
                          checkpoint_structural_extra_lsns=sorted(extra),total_record_span_rows=len(lsns),
                          exact_comparison_rows=len(expected),oldest_retained_lsn=oldest,
                          latest_current_lsn=latest,dirty_dependencies=len(unresolved),
                          proposed_first_lsn=cursor,whole_page_capacity_including_cursor=remaining(cursor),
                          hypothetical_next_lsn=n,hypothetical_remaining=remaining(n),
                          input_sha_unchanged=True,archive_sha256=ref.ARCHIVE,
                          log_sha256=ref.LOG),indent=2))

if __name__=='__main__':main()

