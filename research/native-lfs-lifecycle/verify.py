#!/usr/bin/env python3
"""Read only #75's pinned public sample, independently enumerate both
checkpoint forward intervals and physical replica coverage. Compare one
separate in-memory tail-to-circular wire transform to the Linux reader's
field conversion; no promotion is executed and no output image is created."""
import argparse
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import types
import zipfile

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
SOURCE=HERE.parent/'standard-native-reference'/'reference_audit.py'
spec=importlib.util.spec_from_file_location('reference_audit',SOURCE)
ref=importlib.util.module_from_spec(spec);spec.loader.exec_module(ref)

def check(b,msg):
    if not b:
        raise ValueError(msg)

def u32(b,i): return struct.unpack_from('<I',b,i)[0]
def u64(b,i): return struct.unpack_from('<Q',b,i)[0]

def interval(r,rr,cp):
    # Independent forward interval enumeration using the public parser's
    # native LSN mapping and direct static physical source reader.
    facts=dict(records=0,tables=0,opens=0,names=0,dirty=0,transactions=0,
               historical_open_links=0,inside_links=0,preceding_links=0,
               fragments=0,circular=0,tail2=0,tail3=0,unique2=0,unique3=0,
               target_fragments=0,target_missing2=0,target_missing3=0)
    unresolved=[]
    open_slots=set()
    for i,k in enumerate(('open_attributes','names','dirty_pages','transactions')):
        t=cp[k]
        if t is None:
            continue
        _,a,data,undo=r.op(t['lsn'])
        check(a.get_redo_operation()==29+i and a.get_undo_operation()==0
              and len(data)==t['bytes'] and not undo,'checkpoint table record')
        facts['tables']+=1
        if i==0:
            hdr,open_slots=r.table(data)
            facts['opens']=len(open_slots)
            for s in open_slots:
                entry=r.d.OpenAttributeEntry1(data[s:s+hdr['entry_size']])
                q=entry.get_lsn_of_open_record()
                if q:
                    check(q<=rr['current'],'open record reference after current')
                    facts['historical_open_links']+=q<rr['oldest']
                    if q>=rr['oldest']:unresolved.append(q)
        elif i==1:
            names=r.d.AttributeNamesDumpParser(data)
            facts['names']=sum(names.find_name_by_index(s) is not None for s in open_slots)
            check(names.find_name_by_index(24) is None,'unnamed MFT slot')
        elif i==2:
            hdr,allocated=r.table(data)
            facts['dirty']=len(allocated)
            for s in allocated:
                check(u32(data,s+4) in open_slots,'dirty target open attribute')
                x=u64(data,s+24)
                check(rr['oldest']<=x<=rr['current'],'dirty dependency range')
                unresolved.append(x)
        else:
            raise ValueError('unsupported transaction table in reference')
    lsn=rr['oldest'];seen=set();seq0=r.parser.lsn_to_seqnum(lsn)
    while True:
        check(lsn not in seen and lsn<=rr['current'] and len(seen)<1024,'forward interval')
        h,payload=r.lookup(lsn)
        for link in (h['prev'],h['undo_next']):
            if link==0:continue
            if link<rr['oldest']:
                facts['preceding_links']+=1
            else:
                check(link in seen,'prior link does not resolve in interval')
                facts['inside_links']+=1
        logical,off=r.parser.lsn_to_offset(lsn);seq=r.parser.lsn_to_seqnum(lsn)
        check(seq==seq0,'sample same epoch only')
        baseline=r.pages[2 if logical==47 else logical][0]
        header=baseline[off:off+48]
        cursor=0;remaining=len(payload);first=True
        while True:
            hdr=48 if first else 0
            take=min(remaining,4096-off-hdr)
            remaining-=take
            pad=(8-len(payload)%8)%8 if remaining==0 else 0
            end=off+hdr+take+pad
            check(0<=take and end<=4096 and pad==0,'native reference aligned fragment')
            expected=(header if first else b'')+payload[cursor:cursor+take]
            mask=0
            # DFIR independently decodes the native page descriptors.
            for physical,bit in ((logical,1),(2,2),(3,4)):
                page=r.parser.get_log_record_page_by_number(physical)
                if page is None:
                    continue
                if physical in (2,3):
                    if page.get_file_offset_11()!=logical*4096:continue
                    last=page.get_last_end_lsn()
                    if end>page.get_next_record_offset() or not page.get_flags()&1:continue
                else:
                    last=page.get_last_lsn()
                if not last or last<lsn or r.parser.lsn_to_seqnum(last)!=seq:continue
                if remaining==0 and (not page.get_flags()&1 or page.get_last_end_lsn()<lsn):continue
                check(page.buf[off:end]==expected,'independently observed replica bytes disagree')
                mask|=bit
            check(mask!=0,'no independently observed copy')
            facts['fragments']+=1
            facts['circular']+=bool(mask&1);facts['tail2']+=bool(mask&2);facts['tail3']+=bool(mask&4)
            facts['unique2']+=mask==2;facts['unique3']+=mask==4
            if logical==47:
                facts['target_fragments']+=1
                facts['target_missing2']+=not mask&2
                facts['target_missing3']+=not mask&4
            cursor+=take
            if remaining==0:
                break
            first=False;logical+=1;off=64
            check(logical<512,'wrapped interval not supported')
        check(cursor==len(payload),'full payload coverage')
        seen.add(lsn);facts['records']+=1
        if lsn==rr['current']:break
        if end>4048:
            logical+=1;end=64
        check(logical<512,'wrapped successor not supported')
        nxt=r.parser.offset_to_lsn(logical,end,seq)
        check(lsn<nxt<=rr['current'],'packed interval trace gap')
        lsn=nxt
    check(cp['checkpoint_start'] in seen and all(x in seen for x in unresolved),'root dependency reachability')
    for key in ('open_attributes','names','dirty_pages','transactions'):
        if cp[key]:
            check(cp[key]['lsn'] in seen,'root table outside interval')
    return facts,unresolved

def expected_transform(r):
    # The documented v1.1 wire conversion of a reader's already-selected
    # tail page, NOT its selection or promotion/recovery algorithm. Build
    # only a separate byte array and compare exact bytes in a subprocess PIPE.
    tail=r.parser.get_log_record_page_by_number(2)
    b=bytearray(tail.buf)
    struct.pack_into('<Q',b,8,tail.get_last_end_lsn())
    struct.pack_into('<HH',b,20,1,1)
    off,num=struct.unpack_from('<HH',b,4)
    check((off,num)==(40,9),'USA layout')
    tag=0x3456
    struct.pack_into('<H',b,off,tag)
    for i in range(1,num):
        trailer=i*512-2
        b[off+2*i:off+2*i+2]=b[trailer:trailer+2]
        struct.pack_into('<H',b,trailer,tag)
    # Independent parser must recognize the separately encoded circular page.
    page=r.d.LogRecordPage(bytes(b),47,64)
    check(page.get_last_lsn()==tail.get_last_end_lsn() and
          page.get_next_record_offset()==tail.get_next_record_offset() and
          page.get_page_count()==page.get_page_position()==1 and
          page.buf[64:]==tail.buf[64:],'independent candidate wire decode')
    return bytes(b)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--archive',required=True);p.add_argument('--dfir',required=True)
    p.add_argument('--trace-bin',required=True);a=p.parse_args()
    archive=ref.pinned(a.archive,ref.ARCHIVE,8*1024*1024)
    dbytes=ref.pinned(a.dfir,ref.DFIR,200000)
    d=types.ModuleType('pinned_dfir_external')
    exec(compile(dbytes,'pinned public dfir_ntfs/LogFile.py','exec'),d.__dict__)
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        log=z.read('SampleTinyNtfsVolume/$LogFile');part=z.read('SampleTinyNtfsVolume/partition.dd')
    check(ref.digest(log)==ref.LOG and ref.digest(part)==ref.PARTITION,'sample digest')
    ref.SampleVolume(part,log)
    r=ref.Reference(log,d);cp=r.checkpoints()
    roots=[];dependencies=[]
    for rr,c in zip(r.rstr,cp):
        f,unresolved=interval(r,rr,c);roots.append(f)
        dependencies.extend([rr['oldest'],rr['current'],rr['restart'],c['checkpoint_start'],*unresolved])
        for key in ('open_attributes','names','dirty_pages','transactions'):
            if c[key]: dependencies.append(c[key]['lsn'])
    check(roots[0]['target_missing3']>0 and
          all(f['target_missing2']==0 and f['target_fragments']>0 for f in roots),
          'observed tail2-only latest root coverage')
    check(r.raw(47)==b'\xff'*4096,'sample target shape, not free-space decision')
    candidate=expected_transform(r)
    result=subprocess.run([a.trace_bin],input=log,stdout=subprocess.PIPE,check=True)
    actual=result.stdout.decode('ascii').splitlines()
    expected=[f"roots {min(dependencies)} {max(rr['current'] for rr in r.rstr)} 47"]
    fields=('records','tables','opens','names','dirty','transactions','historical_open_links',
            'inside_links','preceding_links','fragments','circular','tail2','tail3','unique2','unique3',
            'target_fragments','target_missing2','target_missing3')
    for rr,c,f in zip(r.rstr,cp,roots):
        expected.append(f"root {rr['page']} {rr['oldest']} {rr['current']} {c['checkpoint_start']} "
                        +' '.join(str(f[k]) for k in fields))
    expected.append('candidate 2 47 '+candidate.hex())
    # These are explicit blocked obligations, not observed native transitions.
    common=1|2
    dirty=256 if any(f['dirty'] for f in roots) else 0
    history=1024 if any(f['historical_open_links'] or f['preceding_links'] for f in roots) else 0
    for i,b in enumerate((4,8|16,8|16,8|32|512,8|64|512|history,8|32|128|512|history)):
        expected.append(f"blocked {i} {common|dirty|b}")
    check(len(actual)==len(expected),'structural comparison row count')
    for i,(x,y) in enumerate(zip(actual,expected)):
        check(x==y,f'exact independent comparison mismatch row {i} (candidate bytes omitted)')
    check(not r.parser.writable and r.stream.getvalue()==log and
          ref.digest(log)==ref.LOG and ref.digest(part)==ref.PARTITION,'source changed')
    print(json.dumps(dict(scope='static pinned synthetic native intervals and in-memory candidate only',
                          roots=roots,oldest_retained_lsn=min(dependencies),
                          current_lsn=max(rr['current'] for rr in r.rstr),logical_target=47,
                          root_record_incidence=sum(f['records'] for f in roots),
                          root_fragment_incidence=sum(f['fragments'] for f in roots),
                          source2_unanimous_coverage=True,source3_candidate_refused=True,
                          candidate_exact_bytes_compared=len(candidate),
                          candidate_sha256=hashlib.sha256(candidate).hexdigest(),
                          candidate_independent_decoder=True,blocked_transitions=6,
                          exact_rows_equal=len(expected),source_bytes_unchanged=True,
                          archive_sha256=ref.ARCHIVE,log_sha256=ref.LOG),indent=2))
if __name__=='__main__':main()

