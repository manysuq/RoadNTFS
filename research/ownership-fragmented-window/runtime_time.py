#!/usr/bin/env python3
"""A versioned, time-bearing on-volume fragment-window contract."""
from pathlib import Path
import tempfile,hashlib,struct,os
import runtime_geometry as rgm
import stamp_support
fw=rgm.fw;rg=fw.rg;nt=fw.nt;B=4096;R=fw.R
TAGS=(b'RTSWMD01',b'RTSWHD01',b'RTSWCK01')
def wire(cookie,kind,*a,**kw):
 b=bytearray(rgm.wire(cookie,kind,*a,**kw));b[:8]=TAGS[kind];struct.pack_into('<I',b,B-4,rg.typed.crc(b[:-4]));return bytes(b)
def prep(t,split,v,res,shape):
 f=rgm.prep(t,split,v,res,shape);p=bytearray(fw.e.profile(f));p[:8]=b'RTSWGEN1';struct.pack_into('<Q',p,24,len(v[0]));struct.pack_into('<Q',p,184,len(res));struct.pack_into('<I',p,len(p)-4,rg.typed.crc(p[:-4]))
 with f['image'].open('r+b')as fp:
  for kind,n in [(1,0),(0,4),(2,8)]:fp.seek(f['ranges'][2]+n*B);fp.write(wire(f['cookie'],kind,0,0)*2)
  fp.seek(f['ranges'][2]+16*B);fp.write(p);fp.flush();os.fsync(fp.fileno())
 f['regpin']=hashlib.sha256(p).digest();return f
def build(dst):
 rgm.build(dst)
 stamp_support.add_capture(dst,R)
 p=dst/'swap_fixture.h';p.write_text(R(p.read_text(),'RNGGEN02','RTSWGEN1'))
 p=dst/'session_wire.h';s=p.read_text()
 for a,b in zip(rgm.TAGS,TAGS):assert s.count(a.decode())==2;s=s.replace(a.decode(),b.decode())
 p.write_text(s)
 # Grammar: first 496 bytes hold a complete, otherwise unchanged coordinate
 # table; tail is an independent content serial + native UTC timestamp.
 p=dst/'window_ownership.rs';s=p.read_text().replace('if x.iter().all(|b|*b==0)','if x[..496].iter().all(|b|*b==0)').replace('if x[p..].iter().any','if x[p..496].iter().any');p.write_text(s)
 p=dst/'times_write.rs';p.write_text(R(p.read_text(),'fn si_location(record:', 'pub(crate) fn si_location(record:'))
 p=dst/'guest_swap_rust.rs';s=p.read_text();s=R(s,'pool_map::WindowMap::parse(bytes,dims).map_err(|_|EUCLEAN)','''let rank=u64_at(bytes,496)?;let ticks=u64_at(bytes,504)?;
 if (rank==0&&ticks!=0)||ticks>i64::MAX as u64{return Err(EUCLEAN);}
 pool_map::WindowMap::parse(bytes,dims).map_err(|_|EUCLEAN)''')
 s=R(s,'let got=(||ps_map([n,k],a)?.relation(&ps_map([n,k],b)?).map_err(|_|EUCLEAN))();','''let got=(||{
 let old=ps_map([n,k],a)?;let new=ps_map([n,k],b)?;
 let prior=u64_at(a,496)?;let current=u64_at(b,496)?;
 if current==0||current<prior||(current==prior&&a[504..]!=b[504..]){return Err(EUCLEAN);}
 old.relation(&new).map_err(|_|EUCLEAN)})();''')
 i=s.index('fn range_record(');j=s.index('    let at=usize::from(u16_at(rec,4)?);',i)
 s=s[:j]+'''    if owner==0 && u64_at(mask,496)?!=0 {
        let ticks=u64_at(mask,504)?;let at=namespace::times_write::si_location(rec,u16_at(rec,16)?)?;
        let stamp=ticks.to_le_bytes();rec.get_mut(at+8..at+16).ok_or(EUCLEAN)?.copy_from_slice(&stamp);
        rec.get_mut(at+16..at+24).ok_or(EUCLEAN)?.copy_from_slice(&stamp);
    }
'''+s[j:];p.write_text(s)
if __name__=='__main__':
 with tempfile.TemporaryDirectory()as tmp:
  p=Path(tmp)/'module';build(p);rg.base.build(p,Path(os.environ['RK_SWAP_MODULES']))
 print('STAMPED_GEOMETRY_MODULE_BUILT')
