#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary read-only QEMU: exact complete grouped cohort versus scalar shadow."""
import argparse,fcntl,hashlib,importlib.util,json,os,re,struct,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
P=HERE.parent/'standard-direct-capture'/'test.py'
spec=importlib.util.spec_from_file_location('capture_ref',P);base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
sm,pr,nt,B,R,a,rg=base.sm,base.pr,base.nt,base.B,base.R,base.a,base.rg
sha=base.sha
def independent_plan(disk,ids,wire):
    # Independently parse all actual native mappings against the canonical
    # field bytes; no kernel candidate address or output supplies the oracle.
    m0=struct.unpack_from('<Q',disk,48)[0]*B
    mft,_,_=pr.stream(disk,pr.decode(disk[m0:m0+R]),0x80)
    def rec(n):return pr.decode(mft[n*R:(n+1)*R])
    at=len(a.DOMAIN)+9*8;rows=[]
    def field(tag):
        nonlocal at
        got,length=struct.unpack_from('<QQ',wire,at);assert got==tag
        start=at+16;at=start+length;assert at<=len(wire)
        return start,length
    def add(physical,offset,length):
        assert length>0 and physical%B==0 and physical+length<=len(disk)
        assert disk[physical:physical+length]==wire[offset:offset+length]
        assert all(physical>=p+n or p>=physical+length for p,_,n in rows)
        assert all(offset>=o+n or o>=offset+length for _,o,n in rows)
        rows.append((physical,offset,length))
    start,size=field(1);assert size==512;add(0,start,size)
    # Stream role order is wire order, not Rust's protected-span table order.
    for tag,owner,kind in [(2,0,0x80),(3,0,0xb0),(4,6,0x80),(5,1,0x80),
                           (6,10,0x80),(7,2,0x80),(8,ids[2],0x80)]:
        start,size=field(tag);native,runs,alloc=pr.stream(disk,rec(owner),kind)
        assert size==len(native)and native==wire[start:start+size]
        pos=0
        for v,l,n in runs:
            if pos==size:break
            assert v*B==pos
            length=min(size-pos,n*B);add(l*B,start+pos,length);pos+=length
        assert pos==size
    tag,index_count=struct.unpack_from('<QQ',wire,at);assert tag==9;at+=16
    index,runs,alloc=pr.stream(disk,rec(5),0xa0,a.I30)
    assert len(index)==alloc==index_count*B
    lcns=[l+j for _,l,n in runs for j in range(n)]
    for lcn in lcns:
        (l,)=struct.unpack_from('<Q',wire,at);at+=8;start,size=field(10)
        assert l==lcn and size==B;add(l*B,start,size)
    assert at==len(wire)
    payload=sum(n for _,_,n in rows);pages=sum((n+B-1)//B for _,_,n in rows)
    # Over and above the byte check above, independently pin order and
    # complete exact plan coordinates in the same 3LE64 ABI.
    return dict(spans=len(rows),payload=payload,pages=pages,
                sha=sha(b''.join(struct.pack('<QQQ',*row)for row in rows)),rows=rows)

def run(args):
    assert os.geteuid()!=0 and args.module.is_file()and not args.module.is_symlink() and 1<=args.rounds<=64
    k=Path(os.environ['RK_SWAP_MODULES']);ko=args.module.read_bytes()
    vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
    with tempfile.TemporaryDirectory(prefix='rntfs-exact-cohort-ro-')as tmp:
        z=Path(tmp);native=sm.stock_init(z)
        source=(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]
        guest=(HERE.parent/'standard-direct-capture'/'guest.c').read_text()
        guest=guest.replace('standard_native_audit','standard_native_compare').replace('rntfscohort','rntfscohortcmp')
        guest=guest.replace('standard_native_compare=1 ','standard_native_compare=1 direct_compare_rounds='+str(args.rounds)+' ')
        exe=sm.cc(z,'cohort',source+guest);rows=[]
        for density in args.density:
            d=z/density;d.mkdir()
            f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
            image=f['image'];seed=image.read_bytes();wire,counters,named,shape=base.bundle(image,f['ids'])
            digest=hashlib.sha256(wire).digest();plan=independent_plan(seed,f['ids'],wire)
            assert '$Bad' in named and '$SDS' in named
            entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),
                     ('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),
                     ('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),
                     ('roadntfs-direct-pin',0o100400,digest,0,0),('roadntfs-direct-seed',0o100400,wire,0,0),
                     ('expected',0o100400,v,0,0)]
            rd=d/'cohort.gz';rd.write_bytes(rg.typed.newc(entries))
            with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,image,rd,readonly=True)
                def lines(tag):return [dict(re.findall(r'(\w+)=(\w+)',x))for x in re.findall(tag+r' ([^\r\n]+)',log)]
                cohort=lines('DIRECT_COHORT');actual_plans=lines('DIRECT_PLAN');bench=lines('DIRECT_COMPARE')
                assert len(cohort)==len(actual_plans)==2 and len(bench)==4
                names=['initialized','allocated','streams','physical','sparse','protected','clusters','comparisons','keys','index']
                for x in cohort:
                    assert tuple(int(x[n])for n in names)==counters,(x,counters)
                    assert x['sha']==digest.hex()and int(x['bytes'])==len(wire)and int(x['initial'])==1
                for x in actual_plans:
                    assert x['sha']==plan['sha'] and all(int(x[n])==plan[n]for n in ('spans','payload','pages')),(x,plan)
                compared=[{k:int(v)for k,v in x.items()}for x in bench]
                assert [x['grouped']for x in compared]==[0,1,0,1]
                for x in compared:
                    assert x['rounds']==args.rounds and x['bytes']==args.rounds*plan['payload'] and x['pages']==args.rounds*plan['pages']
                    if x['grouped']:
                        assert x['hot']+x['fallback']==x['pages'] and x['batches']>0
                    else:assert x['hot']==x['fallback']==x['batches']==0
                diskstats=re.findall(r'DIRECT_RO_CYCLE index=(\d+) mount_ns=(\d+) read_sectors=(\d+) written_sectors=(\d+) flushes=(\d+)',log)
                assert [int(x[0])for x in diskstats]==[0,1]and all(x[3:]==('0','0')for x in diskstats),diskstats
                assert image.read_bytes()==seed
                native_rd=rg.typed.native_init(d,k,native,[v,r]);rg.base.runvm(k,image,native_rd,readonly=True)
                assert image.read_bytes()==seed
            assert nt.cli('ntfscat',str(image),'/stream.bin')==v
            assert nt.cli('ntfscat',str(image),'/lab-reserved.bin')==r
            rows.append(dict(case=density,seed_sha256=sha(seed),bundle_sha256=digest.hex(),bundle_bytes=len(wire),
                module_sha256=sha(ko),guest_sha256=sha(exe),cohort=cohort,independent_plan=plan,comparisons=compared,
                cycles=[list(map(int,x))for x in diskstats],all_payload_bytes_shadow=True,independent_physical_plan=True,
                whole_image_unchanged=True,stock_native_readonly=True,zero_disk_writes_and_flushes=True))
            if args.output:args.output.write_text(json.dumps(rows,indent=2)+'\n')
        print(json.dumps(rows,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',required=True,type=Path)
    p.add_argument('--density',nargs='+',choices=['sparse','dense'],default=['sparse','dense'])
    p.add_argument('--rounds',type=int,default=64);p.add_argument('--output',type=Path);run(p.parse_args())

