#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from pathlib import Path
import tempfile,sys,os,struct,random,subprocess as sp,re,hashlib,json
import si_fixture as sf
from v4 import setup
D=sf.D;t,r,g,N,B=sf.t,sf.r,sf.g,sf.N,sf.B;nt=r.nt
sys.path.insert(0,str(D.parent/'twin-bank-data'))
# only CRC code is independent of the kernel implementation
def crc(z):
 c=0xffffffff
 for x in z:
  c^=x
  for i in range(8):c=(c>>1)^(0x82f63b78 if c&1 else 0)
 return c^0xffffffff
def wire(arena,whole,latest,expected_groups,old_records):
 sel=sorted((struct.unpack_from('<Q',arena,i*B+64)[0],i,arena[i*B:(i+1)*B])for i in [0,1])
 for gen,i,p in sel:assert p[:8]==b'RNTFDB04' and struct.unpack_from('<I',p,8)[0]==4 and crc(p[:-4])==struct.unpack_from('<I',p,B-4)[0]
 last=sel[-1];assert struct.unpack_from('<4I',last[2],72)==(0,0,0,0)
 gen,i,p=sel[0];assert gen+1==last[0];m,n,hd,seal=struct.unpack_from('<4I',p,72);assert m in (1,2) and n==4*m and hd==1
 head=arena[(2+i*2057)*B:(3+i*2057)*B];assert head[:8]==b'RNTFDH04' and struct.unpack_from('<Q',head,64)[0]==gen and crc(head)==seal
 active_owners=[struct.unpack_from('<Q',head,128+56*j)[0]for j in range(m)]
 known={};ng=struct.unpack_from('<I',head,88)[0];assert 0<ng<=expected_groups
 for j in range(ng):
  addr,before,after=struct.unpack_from('<QII',head,92+j*16)
  data=arena[(4116+2*i+j)*B:(4117+2*i+j)*B];assert data==whole[addr:addr+B] and crc(data)==after
  old=bytearray(data)
  for owner in active_owners:
   off,oldrec=old_records[owner]
   if off//B*B==addr:old[off-addr:off-addr+len(oldrec)]=oldrec
  assert crc(old)==before and old!=data
  known[addr]=[before,after]
 for j in range(m):
  owner=struct.unpack_from('<Q',head,128+56*j)[0];rank,ticks=struct.unpack_from('<QQ',head,128+56*j+40);assert rank>0 and ticks==latest[owner]
 return dict(members=m,groups=ng,homes=known)
def init(q,k,exe,ko,mode):
 e=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),('rust_ntfs.ko',0o100400,ko,0,0)]
 if mode in ('prepare','more'):e.append((mode,0o100444,b'1',0,0))
 raw=q/(mode+'.gz');raw.write_bytes(t.newc(e));return raw
def run(prebuilt=None,elide=False):
 k=Path(os.environ['RK_SWAP_MODULES']).resolve();data=[random.Random(seed).randbytes(N)for seed in (3102,8673,404)];sec=random.Random(93).randbytes(N)
 with tempfile.TemporaryDirectory(prefix='rntfs-normal-clock-groups-')as tmp:
  d=Path(tmp)
  if prebuilt is None:setup(d/'src');ko=g.build(d/'src',k)
  else:
   assert prebuilt.is_file() and not prebuilt.is_symlink()
   ko=prebuilt.read_bytes()
  source=(D.parent/'ownership-range/range_bench_init.c').read_text().split('int main(void)')[0]+(D/'ordinary.c').read_text().replace('GEN_FLAGS',sf.bas.base.FLAGS)
  if elide:
   assert prebuilt is not None and source.count('cohort_ms=20 wal_pipeline=1')==1
   source=source.replace('cohort_ms=20 wal_pipeline=1','cohort_ms=20 wal_pipeline=1 wal_elide_home=1')
  app=d/'ordinary';cc=d/'app.c';cc.write_text(source)
  sp.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Wno-misleading-indentation','-Werror',cc,'-o',app],check=True)
  rd={m:init(d,k,app.read_bytes(),ko,m)for m in ('prepare','first','more')}
  for split in (False,True):
   q=d/('split' if split else 'shared');q.mkdir();f=t.generate(q,split,data,sec);img=f['image'];arena=q/'arena.bin';arena.write_bytes(bytes(4120*B));nt.cli('ntfscp','-q',str(img),str(arena),'/.rustntfs-journal')
   bit=nt.cli('ntfscat',str(img),'/$Bitmap');g.runvm(k,img,rd['prepare'])
   baseline=img.read_bytes();proof=bytearray(baseline);target=list(map(bytearray,(data[0],sec)));ids=f['ids'][:2];latest={};groups=f['plans']
   kctl=int(re.search(r'Dumping Inode (\d+)',nt.cli('ntfsinfo','-F','/.rustntfs-journal',str(img)).decode())[1])
   _,jrec,_,_=sf.counts(proof,kctl);jr=nt.data(jrec)[3];assert len(jr)==1 and jr[0][2]==4120;jstart=jr[0][1]*B
   for mode,first in [('first',1),('more',4)]:
    log=g.runvm(k,img,rd[mode]);records=[tuple(map(int,a))for a in re.findall(r'COTIME_ACK e=(\d+) owner=(\d+) ticks=(\d+)',log)];assert [(e,k)for e,k,_ in records]==[(e,k) for e in range(first,first+3)for k in range(2)]
    gstat=re.search(r'MULTI_COHORT pairs=(\d+) solo=(\d+)',log);assert gstat and int(gstat[1])>=1
    if elide:assert 'RNTFS_HOME_ELISION pages=8' in log
    preceding={}
    for e,l,ticks in records:
     own=ids[l];latest[own]=ticks;start=(37+2*(e%2))*B
     target[l][start:start+4*B]=bytes((l*71+e*33+j*7)&255 for j in range(4*B))
     off,rec,at,prior=sf.counts(proof,own);preceding[own]=(off,bytes(proof[off:off+1024]));struct.pack_into('<2Q',rec,at+8,ticks,ticks);proof[off:off+1024]=nt.rec_encode(rec,512)
    for begin,val in zip(f['ranges'],target):proof[begin:begin+len(val)]=val
    current=img.read_bytes();on=nt.cli('ntfscat',str(img),'/.rustntfs-journal');assert on==current[jstart:jstart+len(on)]
    proof[jstart:jstart+len(on)]=on
    assert proof==current,'unmatched non-control byte '+str(next(i for i,(a,b)in enumerate(zip(proof,current))if a!=b))
    for own in ids:assert sf.counts(proof,own)[3][1:3]==(latest[own],latest[own])
    decoded=wire(on,current,latest,len(groups),preceding)
    assert nt.cli('ntfscat',str(img),'/$Bitmap')==bit
    for nm,value in zip(('stream.bin','lab-reserved.bin'),target):assert nt.cli('ntfscat',str(img),'/'+nm)==value
    # Fresh stock reader checks both DATA streams and *both* actual times.
    sk=(D.parent/'ownership-swap/guest_native_init.c').read_text().replace('#include <errno.h>','#include <errno.h>\n#include <stdint.h>')
    probe='  unsigned long long exp[]={'+','.join(str(latest[x])+'ULL'for x in ids)+'};const char *name[]={"/mnt/stream.bin","/mnt/lab-reserved.bin"};for(unsigned i=0;i<2;i++){struct stat s;check(!stat(name[i],&s),"native stat");check((((uint64_t)s.st_mtim.tv_sec+11644473600ULL)*10000000ULL+s.st_mtim.tv_nsec/100)==exp[i] && (s.st_ctim.tv_sec==s.st_mtim.tv_sec&&s.st_ctim.tv_nsec==s.st_mtim.tv_nsec),"native both clocks");}\n'
    key='  check(!umount("/mnt"),"native readonly unmount");';assert sk.count(key)==1;cc.write_text(sk.replace(key,probe+key));sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',cc,'-o',app],check=True)
    rdstock=t.native_init(q,k,app.read_bytes(),target);out=g.runvm(k,img,rdstock,readonly=True)
    assert 'SWAP_NTFS3_READONLY=PASS' in out and img.read_bytes()==current
    print('V4_ORDINARY',json.dumps(dict(layout=q.name,session=mode,owners=ids,ack=records,group=[int(gstat[i])for i in (1,2)],native_groups=decoded,exact_volume_bytes=len(current),native_ro='passed',sha=[hashlib.sha256(z).hexdigest()for z in target])),flush=True)
if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser(description="Ordinary two-owner QEMU test with optional prebuilt module");p.add_argument('--module',type=Path);p.add_argument('--elide',action='store_true');a=p.parse_args();run(a.module,a.elide)
