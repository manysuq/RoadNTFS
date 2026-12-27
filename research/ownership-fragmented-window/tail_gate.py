#!/usr/bin/env python3
"""Normal partial-file COW, aligned physical allocation and exact logical visibility."""
from pathlib import Path
import tempfile,hashlib,struct,os
import runtime_time as stamped
fw=stamped.fw;rg=fw.rg;nt=fw.nt;B=4096;R=fw.R
TAGS=(b'RTELMD01',b'RTELHD01',b'RTELCK01')
def wire(cookie,kind,*a,**kw):
 b=bytearray(stamped.wire(cookie,kind,*a,**kw));b[:8]=TAGS[kind];struct.pack_into('<I',b,B-4,rg.typed.crc(b[:-4]));return bytes(b)
def prep(t,split,v,res,shape):
 a,r=len(v[0]),len(res);n=(a+B-1)//B;k=(r+B-1)//B;tail=a%B;assert tail==r%B and tail and k>=2
 f=rg.typed.generate(t,split,v,res,fragmented=True,fragment_profile=shape,registered_pages=(n,k),tail_bytes=tail)
 p=bytearray(fw.e.profile(f));p[:8]=b'RTELGEN1';struct.pack_into('<Q',p,24,a);struct.pack_into('<Q',p,184,r);struct.pack_into('<I',p,len(p)-4,rg.typed.crc(p[:-4]))
 with f['image'].open('r+b')as fp:
  fp.seek(f['ranges'][2]);fp.write(bytes(22*B))
  for kind,n in [(1,0),(0,4),(2,8)]:fp.seek(f['ranges'][2]+n*B);fp.write(wire(f['cookie'],kind,0,0)*2)
  fp.seek(f['ranges'][2]+16*B);fp.write(p);fp.flush();os.fsync(fp.fileno())
 f['regpin']=hashlib.sha256(p).digest();return f
def build(dst):
 stamped.build(dst)
 p=dst/'swap_fixture.h';s=p.read_text().replace('RTSWGEN1','RTELGEN1');s=R(s,'size_t tp,rp;', 'size_t tp,rp;u64 logical[2];')
 s=R(s,'if(!r||!t||t<r||t%EN_B||r%EN_B||t/EN_B>EN_MAX_TARGET_PAGES||r/EN_B>EN_MAX_RESERVE_PAGES)goto out;', '''if(r<=EN_B||!t||t<r||t%EN_B==0||r%EN_B!=t%EN_B||t>EN_MAX_TARGET_PAGES*(u64)EN_B||r>EN_MAX_RESERVE_PAGES*(u64)EN_B)goto out;''')
 s=R(s,'dst->tp=t/EN_B;dst->rp=r/EN_B;', 'dst->logical[0]=t;dst->logical[1]=r;dst->tp=DIV_ROUND_UP(t,EN_B);dst->rp=DIV_ROUND_UP(r,EN_B);');p.write_text(s)
 p=dst/'session_wire.h';s=p.read_text()
 for a,b in zip(stamped.TAGS,TAGS):assert s.count(a.decode())==2;s=s.replace(a.decode(),b.decode())
 p.write_text(s)
 p=dst/'pool_map.rs';s=p.read_text()
 s=R(s,'window::Window::decode(g,b).map(Self).map_err(werr)', 'let m=window::Window::decode(g,b).map_err(werr)?;m.tail_pair().map_err(werr)?;Ok(Self(m))')
 s=R(s,'self.0.relation(&n.0)', 'self.0.relation_with_tail(&n.0,true)')
 s=R(s,'self.0.exchange(v,n)', 'self.0.exchange_matched_tail(v,n)');p.write_text(s)
 p=dst/'vfs.c';s=R(p.read_text(),'struct fragment_basis {size_t pages[2];','struct fragment_basis {u64 logical[2];size_t pages[2];');p.write_text(s)
 p=dst/'parser.rs';s=p.read_text()+'\n'+(fw.D/'tail_query.rs').read_text();p.write_text(s)
 p=dst/'guest_swap_kernel.h';s=p.read_text();s='extern int rntfs_lab_cached_alloc_piece(const void *,const void *,u64,u64,u64 *,u64 *);\n'+s
 s=R(s,'owners,seq,ranges,(mnt->profile->tp*(u64)B),CTL_BYTES','owners,seq,ranges,mnt->profile->logical[0],CTL_BYTES')
 s=R(s,'if(mnt->fragment.pages[0]!=PS_N||mnt->fragment.pages[1]!=PS_K)', 'if(mnt->fragment.pages[0]!=PS_N||mnt->fragment.pages[1]!=PS_K||memcmp(mnt->fragment.logical,mnt->profile->logical,sizeof(mnt->fragment.logical)))')
 s=R(s,'i_size_read(inode)!=(mnt->profile->tp*(u64)B)','i_size_read(inode)!=mnt->profile->logical[0]')
 s=R(s,'iocb->ki_pos>(mnt->profile->tp*(u64)B)||count>(mnt->profile->tp*(u64)B)-iocb->ki_pos','iocb->ki_pos>mnt->profile->logical[0]||count>mnt->profile->logical[0]-iocb->ki_pos')
 s=R(s,'buffered_work->capacity=PS_K;', 'buffered_work->capacity=PS_K-1;')
 s=R(s,'rntfs_map_direct_span(mnt->parser,future,i*B,B,&phys,&span)','rntfs_lab_cached_alloc_piece(mnt->parser,future,i*B,mnt->profile->logical[0],&phys,&span)')
 s=R(s,'m->len!=m->slots*B||!IS_ALIGNED(m->off,B)||m->off<end||m->off>(mnt->profile->tp*(u64)B)||m->len>(mnt->profile->tp*(u64)B)-m->off','!IS_ALIGNED(m->off,B)||m->off<end||m->off>=mnt->profile->logical[0]||m->len!=min_t(u64,m->slots*B,mnt->profile->logical[0]-m->off)')
 s=R(s,'    memcpy(w->sp_next,mnt->sp_crc,(PS_N*sizeof(*w->sp_next)));','''    if(folio_pos(batch->folios[batch->count-1])/B==PS_N-1){
        size_t visible=mnt->profile->logical[0]%B;u64 dest=rphys(mnt,w->next,PS_N-1);
        /* Preserve hidden bytes in their existing physical allocation. Neither
         * terminal block may ever enter a fully visible logical position. */
        if(!visible||dest==U64_MAX){rc=-EUCLEAN;goto out;}
        rc=rntfs_read_disk(sb,dest,w->a,B);if(rc)goto out;
        memcpy(batch->data+(batch->count-1)*B+visible,w->a+visible,B-visible);
    }
    memcpy(w->sp_next,mnt->sp_crc,(PS_N*sizeof(*w->sp_next)));''');p.write_text(s)
 p=dst/'guest_swap_rust.rs';s=p.read_text();s=R(s,'struct OriginState {pages:', 'struct OriginState {logical:[u64;2],pages:')
 s=R(s,'let expected_len=if i==0{length}else if i==1{bound.pages[1] as u64*B as u64}else{ctl_len};','let expected_len=if i==0{length}else if i==1{bound.logical[1]}else{ctl_len};')
 s=R(s,'if size!=expected_len||init!=size||u64_at(a.raw,40)?!=size','if size!=expected_len||init!=size||u64_at(a.raw,40)?!=size.div_ceil(B as u64)*B as u64')
 s=R(s,'if size==0||size%B as u64!=0||init!=size||u64_at(a.raw,40)?!=size{return Err(EUCLEAN);}','''if size==0 || size>8192*B as u64 || size%B as u64==0 || init!=size ||
           u64_at(a.raw,40)?!=size.div_ceil(B as u64)*B as u64{return Err(EOPNOTSUPP);}
        o.logical[i]=size;
        if i==1&&(size<=B as u64||size%B as u64!=o.logical[0]%B as u64){return Err(EOPNOTSUPP);}''')
 s=R(s,'let pages=usize::try_from(size/B as u64)', 'let pages=usize::try_from(size.div_ceil(B as u64))')
 s=R(s,'size!=bound.pages[side] as u64*B as u64||init!=size||u64_at(a.raw,40)?!=size','size!=bound.logical[side]||init!=size||u64_at(a.raw,40)?!=bound.pages[side]as u64*B as u64')
 s=R(s,"owner:usize,basis:native_origins::Basis<'_>,epoch:u64)", "owner:usize,basis:native_origins::Basis<'_>,epoch:u64,visible:u64)")
 s=R(s,'if size!=len||init!=len||u64_at(a.raw,40)?!=len', 'if size!=visible||init!=size||u64_at(a.raw,40)?!=len')
 s=R(s,'?,mask,i,basis,epoch)?;', '?,mask,i,basis,epoch,bound.logical[i])?;')
 p.write_text(s)
if __name__=='__main__':
 with tempfile.TemporaryDirectory()as tmp:
  p=Path(tmp)/'module';build(p);rg.base.build(p,Path(os.environ['RK_SWAP_MODULES']))
 print('MATCHED_EOF_KERNEL_BUILT')
