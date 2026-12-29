#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary read-only QEMU mount cohort with independent full native snapshot."""
import argparse,fcntl,hashlib,importlib.util,json,os,re,subprocess,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
P=HERE.parent/'standard-direct-authority'/'reference.py'
spec=importlib.util.spec_from_file_location('authority_ref',P);a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
sm,pr,nt,B,R=a.sm,a.pr,a.nt,a.B,a.R
rg=sm.rg
def bundle(image,ids):
    disk=image.read_bytes();assert image.is_file()and not image.is_symlink()and len(disk)==128<<20
    boot=disk[:512];at=a.u(boot,48,'Q')*B;volume=len(disk)//B
    mft,_,_=pr.stream(disk,pr.decode(disk[at:at+R]),0x80)
    def rec(n):return pr.decode(mft[n*R:(n+1)*R])
    target,reserve,control=ids
    mb,_,_=pr.stream(disk,rec(0),0xb0)
    vb,_,_=pr.stream(disk,rec(6),0x80)
    mirror,_,_=pr.stream(disk,rec(1),0x80)
    log,_,_=pr.stream(disk,rec(2),0x80)
    ctl,_,_=pr.stream(disk,rec(control),0x80)
    up,_,_=pr.stream(disk,rec(10),0x80)
    _,state,table,lcns,shape=pr.wrapped_inputs(disk,ids)
    _,_,pages=state
    assert mirror==mft[:B]and set(log)=={255}and log==nt.cli('ntfscat',str(image),'/$LogFile')
    assert vb==nt.cli('ntfscat',str(image),'/$Bitmap')
    lay=[target,a.u(rec(target),16,'H'),5,a.u(rec(5),16,'H'),volume,reserve,
         a.u(rec(reserve),16,'H'),control,a.u(rec(control),16,'H')]
    serial=a.DOMAIN+b''.join(a.q(x)for x in lay)
    for tag,val in [(1,boot),(2,mft),(3,mb),(4,vb),(5,mirror),(6,up),(7,log),(8,ctl)]:serial+=a.field(tag,val)
    serial+=a.q(9)+a.q(len(lcns))+b''.join(a.q(l)+a.field(10,p)for l,p in zip(lcns,pages))
    roles=[(0,0x80,b''),(0,0xb0,b''),(1,0x80,b''),(2,0x80,b''),(6,0x80,b''),(10,0x80,b''),
           (target,0x80,b''),(reserve,0x80,b''),(control,0x80,b''),(5,0xa0,a.I30)]
    spans=a.intervals(mft,roles,volume)
    counters,named=a.exhaustive(mft,mb,vb,spans,volume)
    # Independent parent traversal returns target location and complete key count.
    _,info=pr.one(*state,target,table,pr.TIMES[0])
    return serial,counters+(info['keys'],len(lcns)),named,shape
def sha(x):return hashlib.sha256(x).hexdigest()
def run(args):
    assert os.geteuid()!=0 and args.module.is_file()and not args.module.is_symlink()
    k=Path(os.environ['RK_SWAP_MODULES']);ko=args.module.read_bytes()
    vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
    with tempfile.TemporaryDirectory(prefix='rntfs-native-cohort-clean-')as tmp:
        z=Path(tmp);native=sm.stock_init(z)
        source=(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]
        exe=sm.cc(z,'cohort',source+(HERE/'guest.c').read_text());rows=[]
        for density in args.density:
            d=z/density;d.mkdir()
            f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
            image=f['image'];seed=image.read_bytes();serial,counters,named,shape=bundle(image,f['ids'])
            digest=hashlib.sha256(serial).digest()
            assert '$Bad' in named and '$SDS' in named
            entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),
                     ('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),
                     ('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),
                     ('roadntfs-direct-pin',0o100400,digest,0,0),('roadntfs-direct-seed',0o100400,serial,0,0),
                     ('expected',0o100400,v,0,0)]
            rd=d/'cohort.gz';rd.write_bytes(rg.typed.newc(entries))
            with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,image,rd,readonly=True)
                cohort=re.findall(r'DIRECT_COHORT ([^\r\n]+)',log);assert len(cohort)==2,cohort
                parsed=[dict(re.findall(r'(\w+)=(\w+)',x))for x in cohort]
                names=['initialized','allocated','streams','physical','sparse','protected','clusters','comparisons','keys','index']
                for x in parsed:
                    assert tuple(int(x[n])for n in names)==counters,(x,counters)
                    assert x['sha']==digest.hex()and int(x['bytes'])==len(serial)and int(x['initial'])==1
                diskstats=re.findall(r'DIRECT_RO_CYCLE index=(\d+) mount_ns=(\d+) read_sectors=(\d+) written_sectors=(\d+) flushes=(\d+)',log)
                assert [int(x[0])for x in diskstats]==[0,1]and all(x[3:]==('0','0')for x in diskstats),diskstats
                assert image.read_bytes()==seed
                native_rd=rg.typed.native_init(d,k,native,[v,r]);rg.base.runvm(k,image,native_rd,readonly=True)
                assert image.read_bytes()==seed
            assert nt.cli('ntfscat',str(image),'/stream.bin')==v
            assert nt.cli('ntfscat',str(image),'/lab-reserved.bin')==r
            rows.append(dict(case=density,seed_sha256=sha(seed),bundle_sha256=digest.hex(),bundle_bytes=len(serial),
                module_sha256=sha(ko),guest_sha256=sha(exe),cohort=parsed,cycles=[list(map(int,x))for x in diskstats],
                independent_native_census=True,complete_canonical_sha_match=True,zero_disk_writes_and_flushes=True,
                whole_image_unchanged=True,stock_native_readonly=True))
            if args.output:args.output.write_text(json.dumps(rows,indent=2)+'\n')
        print(json.dumps(rows,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',required=True,type=Path)
    p.add_argument('--density',nargs='+',choices=['sparse','dense'],default=['sparse','dense'])
    p.add_argument('--output',type=Path);run(p.parse_args())

