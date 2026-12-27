#!/usr/bin/env python3
"""Normal buffered exchange in a freshly generated, genuinely fragmented
native file pair. Geometry is bound to this laboratory image; no external
paths, device controls or user-selected addresses are accepted."""
from pathlib import Path
import tempfile,sys,struct,os,shutil
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-pool-write'))
import pool_write_gate as pg
R=pg.R;rg=pg.rg;B=rg.B;nt=rg.nt
TAGS=[b'RNFGMF01',b'RNFGHD01',b'RNFGCK01']
def wire(cookie,kind,*a,**kw):
    d=bytearray(pg.wire(cookie,kind,*a,**kw));d[:8]=TAGS[kind];struct.pack_into('<I',d,B-4,rg.typed.crc(d[:-4]));return bytes(d)
def generate(t,split,v,res,*,fragment_profile=0):
    f=rg.typed.generate(t,split,v,res,fragmented=True,fragment_profile=fragment_profile);c=f['ranges'][2]
    with f['image'].open('r+b') as out:
        out.seek(c);out.write(bytes(rg.typed.CTL))
        for kind,n in [(1,0),(0,4),(2,8)]:
            out.seek(c+n*B);out.write(wire(f['cookie'],kind,0,0)*2)
        out.flush();os.fsync(out.fileno())
    return f
def instrument(dst,f):
    pg.instrument(dst,f);p=dst/'guest_swap_rust.rs';s=p.read_text()
    shutil.copyfile(HERE.parents[1]/'native_origins.rs',dst/'native_origins.rs')
    # The writable C mapper and the explicit Rust enrollment constants are
    # generated from the same closed enrollment. The native kernel parser
    # independently reconstructs both seeded FILEs and compares ALL runs.
    rs=f['origins'];const=[];ch=[];assert all(1<=len(x)<=32 for x in rs)
    for o,ss in enumerate(rs):
        const.append('const ORIGIN_'+('T' if o==0 else 'R')+': &[pool_map::Span] = &['+','.join('pool_map::Span{vcn:%d,lcn:%d,pages:%d}'%tuple(a) for a in ss)+'];')
        ch.append('static const struct native_origin_extent fragment_'+str(o)+'[] = {'+','.join('{%d,%d,%d}'%tuple(a) for a in ss)+'};')
    (dst/'origin_const.rs').write_text('\n'.join(const))
    s=R(s,'const PS_MASK:usize=512;', (HERE/'fragment_expected.rs').read_text()+'\nconst PS_MASK:usize=512;')
    s=R(s,'owner:usize,bases:[u64;2],epoch:u64)', 'owner:usize,basis:native_origins::Basis<\'_>,epoch:u64)')
    s=R(s,'map.encode(owner,bases,&mut enc,MAX_RUNS)','basis.encode(&map,owner,&mut enc,MAX_RUNS)')
    s=R(s,'    let mut expected=map.spans(owner,bases).map_err(|_|EUCLEAN)?.verifier();','')
    s=R(s,'expected.consume(j,r.disk/B as u64,count)','basis.verify(&map,owner,j,r.disk/B as u64,count)')
    s=R(s,'expected.finish().map_err(|_|EUCLEAN)?;', 'if j!=pages{return Err(EUCLEAN);}')
    i=s.index('    let mut bases=[0u64;2];',s.index('fn range_expected('));j=s.index('    if epoch==0{',i)
    s=s[:i]+'''    let basis=fragment_basis(v)?;ps_map(mask)?;
    for i in 0..2{fragment_seed(v,record_mut(v,blk[i],p,out)?,owners[i],seq[i],i)?;}
'''+s[j:]
    s=R(s,'mask,i,bases,epoch)?;', 'mask,i,basis,epoch)?;')
    # Keep all existing full global ownership/bitmap overlap checks, just
    # protect EACH enrolled DATA extent individually instead of one per owner.
    cap=len(rs[0])+len(rs[1])+8
    s=R(s,'Protected::new(0,0,0,0,false);10','Protected::new(0,0,0,0,false);'+str(cap))
    s=R(s,'let mut found=[false;10]','let mut found=[false;'+str(cap)+']')
    i=s.index('        all[count]=Protected::new(ranges[i],');j=s.index('        let rec=typed_raw',i);s=s[:i]+s[j:]
    i=s.index('        let [r]=runs.all()? else',s.index('fn typed_audit'));j=s.index('    for disk in plan.',i)
    s=s[:i]+'''        let rr=runs.all()?;
        let expected_len=if i==0{length}else if i==1{pool_map::K as u64*B as u64}else{ctl_len};
        if size!=expected_len||init!=size||u64_at(a.raw,40)?!=size{return Err(EUCLEAN);}
        if i==2 {
            let [r]=rr else{return Err(EOPNOTSUPP);};
            if r.logical!=0||r.disk!=ranges[2]||r.bytes!=ctl_len{return Err(EUCLEAN);}
            all[count]=Protected::new(r.disk,r.bytes,owners[2],DATA,true);count+=1;
        }else{
            let origins=[ORIGIN_T,ORIGIN_R][i];
            if rr.len()!=origins.len()||origins.first().map(|z|z.lcn*B as u64)!=Some(ranges[i]){return Err(EUCLEAN);}
            for (r,z) in rr.iter().zip(origins){
                if r.logical!=z.vcn as u64*B as u64||r.disk!=z.lcn*B as u64||r.bytes!=z.pages as u64*B as u64{return Err(EUCLEAN);}
                all[count]=Protected::new(r.disk,r.bytes,owners[i],DATA,true);count+=1;
            }
        }
    }
'''+s[j:]
    p.write_text(s)
    ph=dst/'pool_map.h';s=ph.read_text();i=s.index('static u64 rphys');j=s.index('static bool ps_valid',i)
    fn='''struct native_origin_extent {u32 v,l,n;};
'''+ '\n'.join(ch)+'''
static u64 fragment_address(unsigned int o,size_t v)
{
    const struct native_origin_extent *p=o?fragment_1:fragment_0;
    size_t i,n=o?ARRAY_SIZE(fragment_1):ARRAY_SIZE(fragment_0);
    for(i=0;i<n;i++)if(v>=p[i].v && v-p[i].v<p[i].n)return ((u64)p[i].l+v-p[i].v)*B;
    return U64_MAX;
}
static u64 rphys(const u8 *m,size_t v)
{
    unsigned int j=rside(m,v);return j?fragment_address(1,j-1):fragment_address(0,v);
}
'''
    ph.write_text(s[:i]+fn+s[j:])
    sw=dst/'session_wire.h';s=sw.read_text()
    for a,b in zip(pg.MAGIC,TAGS):assert s.count(a.decode())==2;s=s.replace(a.decode(),b.decode())
    sw.write_text(s)
if __name__=='__main__':
    v,res=rg.payload();k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    with tempfile.TemporaryDirectory(prefix='rntfs-fg-build-') as td:
        t=Path(td);f=generate(t,True,v,res[:64*B]);print('NATIVE_ORIGINS',f['origins'],flush=True)
        instrument(t/'src',f);rg.base.build(t/'src',k)
    print('FRAGMENTED_WRITER_BUILD_PASS')
