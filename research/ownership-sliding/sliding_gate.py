#!/usr/bin/env python3
"""Normal private QEMU fixture only. Retains original physical allocation
census, dirty guard, complete eager DATA checksum and native MFT fences."""
from pathlib import Path
import tempfile,sys,struct,os,shutil
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-pool-write'))
import pool_write_gate as pg
R=pg.R;rg=pg.rg;nt=rg.nt;B=pg.B
M=(b'RNSLMF01',b'RNSLHD01',b'RNSLCK01')
def wire(cookie,kind,*a,**kw):
 d=bytearray(pg.wire(cookie,kind,*a,**kw));d[:8]=M[kind];struct.pack_into('<I',d,B-4,rg.typed.crc(d[:-4]));return bytes(d)
def gen(t,split,v,res):
 f=pg.generate(t,split,v,res)
 with f['image'].open('r+b')as fp:
  for kind,n in [(1,0),(0,4),(2,8)]:fp.seek(f['ranges'][2]+n*B);fp.write(wire(f['cookie'],kind,0,0)*2)
  fp.flush();os.fsync(fp.fileno())
 return f
def instrument(dst,f):
 pg.instrument(dst,f);shutil.copyfile(HERE/'sliding.rs',dst/'pool_map.rs');shutil.copyfile(HERE/'relative_map.h',dst/'pool_map.h')
 p=dst/'guest_swap_rust.rs';s=p.read_text();i=s.index('const PS_MASK:usize=512;');j=s.index('#[inline(never)]\nfn range_record',i);s=s[:i]+(HERE/'sliding_ffi.rs').read_text()+'\n'+s[j:]
 i=s.index('        for n in 0..count{if r.disk/B as u64');j=s.index('        j+=count;',i)
 s=s[:i]+'''        let mut n=0;while n<count {
            let tail=map.view(owner,j+n).map_err(|_|EUCLEAN)?.1;
            if map.phys(owner,j+n,bases).map_err(|_|EUCLEAN)?!=r.disk/B as u64+n as u64{return Err(EUCLEAN);}
            n+=tail.min(count-n);
        }
'''+s[j:];p.write_text(s)
 p=dst/'session_wire.h';s=p.read_text()
 for a,b in zip(pg.MAGIC,M):assert s.count(a.decode())==2;s=s.replace(a.decode(),b.decode())
 p.write_text(s)
 p=dst/'guest_swap_kernel.h';s=p.read_text()
 i=s.index('    memcpy(w->prior,mnt->range_side,RMASK);memcpy(w->next,w->prior,RMASK);');j=s.index('    rc=expected(mnt,w,epoch);',i)
 s=s[:i]+'''    memcpy(w->prior,mnt->range_side,RMASK);
    {u16 touched[PS_K];if(!batch->count||batch->count>PS_K){rc=-EOPNOTSUPP;goto out;}
     for(i=0;i<batch->count;i++){size_t v=folio_pos(batch->folios[i])/B;
       if(v>=PS_N||(i&&touched[i-1]>=v)){rc=-EUCLEAN;goto out;}touched[i]=v;}
     rc=rntfs_sl_plan(w->prior,touched,batch->count,w->next);if(rc)goto out;}
'''+s[j:];p.write_text(s)
if __name__=='__main__':
 k=Path(os.environ['RK_SWAP_MODULES']).resolve();v,res=rg.payload()
 with tempfile.TemporaryDirectory()as nm:
  t=Path(nm);f=gen(t,True,v,res[:64*B]);instrument(t/'src',f);rg.base.build(t/'src',k)
 print('SLIDING_BUILD_PASS')
