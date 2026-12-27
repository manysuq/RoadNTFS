#!/usr/bin/env python3
"""Normal, exclusively private-file QEMU compact exchange qualifier.
No public mount option. Never accepts an external image, drive or offset."""
from pathlib import Path
import tempfile,sys,struct,os,shutil
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-super'))
import super_gate as sg
R=sg.R;rg=sg.rg;B=rg.B;K=64
MAGIC=(b'RNPWMF01',b'RNPWHD01',b'RNPWCK01')
def wire(cookie,kind,*a,**kw):
    d=bytearray(sg.wire(cookie,kind,*a,**kw));d[:8]=MAGIC[kind];struct.pack_into('<I',d,B-4,rg.typed.crc(d[:-4]));return bytes(d)
def generate(t,split,v,res):
    assert len(res)==K*B
    f=sg.generate(t,split,v,res)
    with f['image'].open('r+b') as out:
        for kind,n in [(1,0),(0,4),(2,8)]:
            out.seek(f['ranges'][2]+n*B);out.write(wire(f['cookie'],kind,0,0)*2)
        out.flush();os.fsync(out.fileno())
    return f
def instrument(dst,f):
    sg.instrument(dst,f);shutil.copyfile(HERE.parents[1]/'compact_ownership.rs',dst/'pool_map.rs');shutil.copyfile(HERE/'pool_map.h',dst/'pool_map.h')
    p=dst/'guest_swap_rust.rs';s=p.read_text()
    s=R(s,'if i==2{ctl_len}else{length}','if i==2{ctl_len}else if i==1{64*B as u64}else{length}')
    # Keep independently registered owner/claim census and complete records
    # intact; just teach them the two distinct constant upper bounds.
    pos=s.index('#[path = "range_codec.rs"]')
    pre=s[:pos];s=s[pos:]
    s=R(s,'#[path = "range_codec.rs"]\nmod range_codec;', '''#[path = "pool_map.rs"]
mod pool_map;
const PS_MASK:usize=512;
fn ps_map(bytes:&[u8;PS_MASK])->Res<pool_map::Map>{
 if bytes[pool_map::K*2..].iter().any(|b|*b!=0){return Err(EUCLEAN);}
 let mut slots=[pool_map::FREE;pool_map::K];
 for(j,x)in slots.iter_mut().enumerate(){let v=u16_at(bytes,2*j)?;if v!=0{*x=v-1;}}
 pool_map::Map::new(slots).map_err(|_|EUCLEAN)
}''')
    s=s.replace('range_codec::MASK','PS_MASK')
    s=R(s,'let len=(range_codec::PAGES*B) as u64;', 'let map=ps_map(mask)?;let pages=[pool_map::N,pool_map::K][owner];let len=(pages*B) as u64;')
    s=R(s,'range_codec::encode(mask,owner,bases,&mut enc,MAX_RUNS)','map.encode(owner,bases,&mut enc,MAX_RUNS)')
    s=R(s,'range_codec::PlanError::Capacity','pool_map::Error::Capacity')
    s=R(s,'    let mut j=0;\n    for r in runs.all()?{', '    let mut expected=map.spans(owner,bases).map_err(|_|EUCLEAN)?.verifier();\n    let mut j=0usize;\n    for r in runs.all()?{')
    i=s.index('        if j>=range_codec::PAGES');j=s.index('    let at=usize::from',i)
    s=s[:i]+"""        let count=usize::try_from(r.bytes/(B as u64)).map_err(|_|OVERFLOW)?;
        if r.disk==SPARSE||r.disk%B as u64!=0{return Err(EUCLEAN);}
        expected.consume(j,r.disk/B as u64,count).map_err(|_|EUCLEAN)?;
        j=j.checked_add(count).ok_or(OVERFLOW)?;
    }
    expected.finish().map_err(|_|EUCLEAN)?;
"""+s[j:]
    s=R(s,'(range_codec::PAGES*B) as u64','([pool_map::N,pool_map::K][i]*B) as u64')
    s=R(s,'if bases[0].abs_diff(bases[1])<range_codec::PAGES as u64{return Err(EUCLEAN);}','''if !(bases[0].checked_add(pool_map::N as u64).ok_or(OVERFLOW)?<=bases[1] ||
       bases[1].checked_add(pool_map::K as u64).ok_or(OVERFLOW)?<=bases[0]){return Err(EUCLEAN);}
    ps_map(mask)?;''')
    p.write_text(pre+s)
    p=dst/'session_wire.h';s=p.read_text()
    for a,b in zip(sg.M,MAGIC):assert s.count(a.decode())==2;s=s.replace(a.decode(),b.decode())
    s=R(s,'    ss_wire(canonical,head,r);','''    if(!ps_valid(r->next)||(!head&&(!ps_valid(r->prior)||!ps_valid(r->base_mask)||
        (r->gen&&!ps_relation(r->prior,r->next)))))return -EUCLEAN;
    ss_wire(canonical,head,r);''');p.write_text(s)
    p=dst/'guest_swap_kernel.h';s=p.read_text();i=s.index('static unsigned int rside(');j=s.index('struct typed_work {',i);s=s[:i]+'#include "pool_map.h"\n'+s[j:]
    s=R(s,'        w->next[v/8]^=1u<<(v%8);','''        if(i&&folio_pos(batch->folios[i-1])>=folio_pos(batch->folios[i])){rc=-EUCLEAN;goto out;}
        rc=ps_change(w->prior,w->next,v);if(rc)goto out;''')
    i=s.index('            size_t end=i+1;unsigned int side=rside(');j=s.index('            rc=rntfs_map_direct_span',i)
    s=s[:i]+'''            size_t end=i+1;u64 base=rphys(w->next,i);
            while(end<SWAP_BYTES/B && rphys(w->next,end)==base+(end-i)*B)end++;
'''+s[j:];p.write_text(s)
if __name__=='__main__':
    v,res=rg.payload();k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    with tempfile.TemporaryDirectory() as name:
        t=Path(name);f=generate(t,True,v,res[:K*B]);instrument(t/'src',f);rg.base.build(t/'src',k)
    print('POOL_WRITE_BUILD_PASS')
