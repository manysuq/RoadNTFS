#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Merge normal SI postimages in shared and split native FILE groups; kernel readback only."""
import os,sys,struct,subprocess as sp,tempfile,random,re,shutil,json
from pathlib import Path
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'twin-bank-data'))
import bank
sys.path.insert(0,str(D.parent/'multifile-cohort'))
import ordinary as bas
t,r,g,N,B=bas.t,bas.r,bas.g,bas.N,bas.B
A=138444736001234567;NEW=138444730007654321;B2=138444736103838383
def counts(z,owner):
 nt=r.nt;mft=nt.data(nt.rec_decode(z[nt.get(z,48,'Q')*B:nt.get(z,48,'Q')*B+1024],512))[3]
 off=nt.mapstart(mft,owner*1024,1024,B);rec=nt.rec_decode(z[off:off+1024],512)
 ent=[p for kind,p,n in nt.attrs(rec)if kind==16];assert len(ent)==1
 at=ent[0]+nt.get(rec,ent[0]+20,'H');return off,rec,at,struct.unpack_from('<4Q',rec,at)
def generate(src):
 bank.setup(src);q=src/'times_write.rs';q.write_bytes(q.read_bytes()+b'\n'+(D/'native_time_groups.rs').read_bytes()+b'\n'+(D/'fixture_test.rs').read_bytes())
def app(d):
 q=(D.parent/'ownership-swap/guest_native_init.c').read_text()
 q=q.replace('#include <errno.h>','#include <errno.h>\n#include <stdlib.h>\n#include <stdint.h>')
 before='  check(!umount("/mnt"),"native readonly unmount");'
 assert q.count(before)==1
 q=q.replace(before,'''  const char *names[]={"/mnt/stream.bin","/mnt/lab-reserved.bin"};uint64_t wanted[]={138444730007654321ULL,138444736103838383ULL};
  for(unsigned i=0;i<2;i++){struct stat s;check(!stat(names[i],&s),"native stat");uint64_t mt=((uint64_t)s.st_mtim.tv_sec+11644473600ULL)*10000000ULL+s.st_mtim.tv_nsec/100,ct=((uint64_t)s.st_ctim.tv_sec+11644473600ULL)*10000000ULL+s.st_ctim.tv_nsec/100;
    check(mt==wanted[i]&&ct==mt,"expected mtime and ctime visible through stock");printf("NATIVE_TIME_OWNER %u %llu %llu\\n",i,(unsigned long long)mt,(unsigned long long)ct);}
'''+before)
 src=d/'app.c';src.write_text(q);p=d/'app';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',src,'-o',p],check=True);return p.read_bytes()
def run():
 k=Path(os.environ['RK_SWAP_MODULES']).resolve();data=[random.Random(seed).randbytes(N)for seed in (3102,8673,404)];sec=random.Random(93).randbytes(N)
 with tempfile.TemporaryDirectory(prefix='rntfs-normal-shared-si-')as tmp:
  d=Path(tmp);generate(d/'src');bin=d/'unit'
  sp.run(['rustc','--edition=2021','-A','warnings','-C','opt-level=1','-C','link-arg=-fuse-ld=bfd','--test',d/'src/parser.rs','-o',bin],check=True)
  code=app(d)
  for split in (False,True):
   q=d/('split' if split else 'shared');q.mkdir();f=t.generate(q,split,data,sec);img=f['image'];img.rename(q/'seed.img');img=q/'seed.img';raw=img.read_bytes();ids=f['ids'];seq=f['seq'];groups=f['plans'];assert len(groups)==1+split
   (q/'owners').write_text(' '.join(map(str,(*ids,*seq,len(groups)))))
   sp.run([bin,'cohort_time_native_fixture::ordinary_merged_blocks','--test-threads=1'],env={**os.environ,'ROAD_TIME_FIXTURE':str(q),'RUST_MIN_STACK':'8388608'},check=True)
   proof=bytearray(raw)
   for e,times in enumerate(((A,B2),(NEW,B2))):
    for owner,ticks in zip(ids,times):
     off,rec,at,pre=counts(proof,owner);struct.pack_into('<2Q',rec,at+8,ticks,ticks);proof[off:off+1024]=r.nt.rec_encode(rec,512)
     assert counts(proof,owner)[3]==(pre[0],ticks,ticks,pre[3])
    actual=(q/f'actual-{e}.bin').read_bytes();assert actual==b''.join(proof[p:p+B]for p in groups)
   # Only verified generated groups reach a new ordinary temporary image.
   img.write_bytes(proof);rd=t.native_init(q,k,code,[data[0],sec]);out=g.runvm(k,img,rd,readonly=True)
   assert 'SWAP_NTFS3_READONLY=PASS' in out and out.count('NATIVE_TIME_OWNER ')==2 and img.read_bytes()==proof
   print('COHORT_NATIVE_SI_PLAN',json.dumps(dict(layout=q.name,owners=ids[:2],mft_homes=groups,reads_per_round=len(groups),staged_rounds=2,stock_native='passed',ordinary_time=[NEW,B2])),flush=True)
if __name__=='__main__':run()
