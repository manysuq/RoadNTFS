#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""One registered S adapter for exact logical EOF and allocated native spans."""
from pathlib import Path
import sys,struct,hashlib,os
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'ownership-fragmented-window'))
sys.path.insert(0,str(D.parent/'s-borrow-folios'))
import borrow
import runtime_time as stamped
fw=stamped.fw;rg=fw.rg;nt=fw.nt;B=4096
TAGS=(b'RTUXMD01',b'RTUXHD01',b'RTUXCK01')
def wire(cookie,kind,*a,**kw):
    z=bytearray(stamped.wire(cookie,kind,*a,**kw));z[:8]=TAGS[kind];struct.pack_into('<I',z,B-4,rg.typed.crc(z[:-4]));return bytes(z)
def prep(t,split,v,res,shape,*,control_pages=22,bystanders=0):
    a,r=len(v[0]),len(res);n=(a+B-1)//B;k=(r+B-1)//B;tail=a%B
    assert a>=r>0 and tail==r%B and (not tail or k>=2)
    f=rg.typed.generate(t,split,v,res,fragmented=True,fragment_profile=shape,registered_pages=(n,k),tail_bytes=tail or None,wide_reserve=True,control_pages=control_pages,bystanders=bystanders)
    p=bytearray(fw.e.profile(f));p[:8]=b'RTUXGEN1';struct.pack_into('<Q',p,24,a);struct.pack_into('<Q',p,184,r);struct.pack_into('<Q',p,192,control_pages*B);struct.pack_into('<I',p,len(p)-4,rg.typed.crc(p[:-4]))
    with f['image'].open('r+b')as fp:
        if tail:
            # Distinct known nonzero physical slack in this fresh synthetic
            # seed; neither byte sequence belongs to either logical file.
            for owner,runs in enumerate(f['origins']):
                _,lcn,pages=runs[-1];fp.seek((lcn+pages-1)*B+tail)
                fp.write(bytes((owner*97+j*11+23)&255 for j in range(B-tail)))
        fp.seek(f['ranges'][2]);fp.write(bytes(control_pages*B))
        for kind,n in [(1,0),(0,4),(2,8)]:
            fp.seek(f['ranges'][2]+n*B);fp.write(wire(f['cookie'],kind,0,0)*2)
        fp.seek(f['ranges'][2]+16*B);fp.write(p);fp.flush();os.fsync(fp.fileno())
    f['regpin']=hashlib.sha256(p).digest()
    assert nt.cli('ntfscat',str(f['image']),'/stream.bin')==v[0]
    assert nt.cli('ntfscat',str(f['image']),'/lab-reserved.bin')==res
    return f
def build(dst):
    borrow.build(dst)
    def replace(name,a,b):
        p=dst/name;s=p.read_text();assert s.count(a)==1,(name,a,s.count(a));p.write_text(s.replace(a,b))
    replace('swap_fixture.h','RTSWGEN1','RTUXGEN1')
    replace('swap_fixture.h','size_t tp,rp;','size_t tp,rp;u64 logical[2];')
    replace('swap_fixture.h','if(!r||!t||t<r||t%EN_B||r%EN_B||t/EN_B>EN_MAX_TARGET_PAGES||r/EN_B>EN_MAX_RESERVE_PAGES)goto out;', '''if(!r||!t||t<r||t%EN_B!=r%EN_B||(t%EN_B&&r<=EN_B)||
         t>(u64)EN_MAX_TARGET_PAGES*EN_B||r>(u64)EN_MAX_RESERVE_PAGES*EN_B)goto out;''')
    replace('swap_fixture.h','dst->tp=t/EN_B;dst->rp=r/EN_B;', 'dst->logical[0]=t;dst->logical[1]=r;dst->tp=DIV_ROUND_UP(t,EN_B);dst->rp=DIV_ROUND_UP(r,EN_B);')
    p=dst/'session_wire.h';s=p.read_text()
    for a,b in zip(stamped.TAGS,TAGS):
        assert s.count(a.decode())==2;s=s.replace(a.decode(),b.decode())
    p.write_text(s)
    replace('vfs.c','struct fragment_basis {size_t pages[2];','struct fragment_basis {u64 logical[2];size_t pages[2];')
    replace('vfs.c','    bool borrowed;\n    u32 crc_shift','    bool borrowed,tail_valid;\n    u8 tail_data[RNTFS_SCRATCH]; /* only composed partial physical EOF */\n    u32 crc_shift')
    replace('vfs.c','    b->count=0;b->nr=0;b->time_batch=(struct rntfs_dirtystamp){};','    b->count=0;b->nr=0;b->tail_valid=false;b->time_batch=(struct rntfs_dirtystamp){};')
    # One explicit on-volume format; the independently verified logical
    # lengths choose whether the matched-terminal restriction applies.
    replace('pool_map.rs','pub struct WindowMap(window::Window);','pub struct WindowMap(window::Window,bool);')
    replace('pool_map.rs','pub fn parse(b:&[u8;512],dims:[usize;2])->Result<Self,Error>{','pub fn parse(b:&[u8;512],dims:[usize;2],tail:bool)->Result<Self,Error>{')
    replace('pool_map.rs','window::Window::decode(g,b).map(Self).map_err(werr)','{let m=window::Window::decode(g,b).map_err(werr)?;if tail{m.tail_pair().map_err(werr)?;}Ok(Self(m,tail))}')
    replace('pool_map.rs','self.0.relation(&n.0).map_err(werr)','if self.1!=n.1{return Err(Error::Invalid);}self.0.relation_with_tail(&n.0,self.1).map_err(werr)')
    replace('pool_map.rs','self.0.exchange(v,n).map(|p|p.encode()).map_err(werr)','(if self.1{self.0.exchange_matched_tail(v,n)}else{self.0.exchange(v,n)}).map(|p|p.encode()).map_err(werr)')
    for name in ('valid','relation','propose'):
        replace('pool_map.h','rntfs_window_'+name+'(size_t,size_t,','rntfs_window_'+name+'(size_t,size_t,u8,')
    replace('pool_map.h','rntfs_window_valid(ep->tp,ep->rp,m)','rntfs_window_valid(ep->tp,ep->rp,!!(ep->logical[0]%B),m)')
    replace('pool_map.h','rntfs_window_relation(ep->tp,ep->rp,a,b)','rntfs_window_relation(ep->tp,ep->rp,!!(ep->logical[0]%B),a,b)')
    replace('pool_map.h','  if(batch->borrowed){\n   const void *src=kmap_local_folio(batch->folios[i],0);','''  if(batch->borrowed&&batch->tail_valid&&i+1==n)memcpy(p,batch->tail_data,B);
  else if(batch->borrowed){
   const void *src=kmap_local_folio(batch->folios[i],0);''')
    p=dst/'parser.rs';p.write_text(p.read_text()+'\n'+(fw.D/'tail_query.rs').read_text())
    p=dst/'guest_swap_kernel.h';p.write_text('extern int rntfs_lab_cached_alloc_piece(const void *,const void *,u64,u64,u64 *,u64 *);\n'+p.read_text())
    replace('guest_swap_kernel.h','owners,seq,ranges,(mnt->profile->tp*(u64)B),CTL_BYTES','owners,seq,ranges,mnt->profile->logical[0],CTL_BYTES')
    replace('guest_swap_kernel.h','if(mnt->fragment.pages[0]!=PS_N||mnt->fragment.pages[1]!=PS_K)','if(mnt->fragment.pages[0]!=PS_N||mnt->fragment.pages[1]!=PS_K||memcmp(mnt->fragment.logical,mnt->profile->logical,sizeof(mnt->fragment.logical)))')
    replace('guest_swap_kernel.h','i_size_read(inode)!=(mnt->profile->tp*(u64)B)','i_size_read(inode)!=mnt->profile->logical[0]')
    replace('guest_swap_kernel.h','iocb->ki_pos>(mnt->profile->tp*(u64)B)||count>(mnt->profile->tp*(u64)B)-iocb->ki_pos','iocb->ki_pos>mnt->profile->logical[0]||count>mnt->profile->logical[0]-iocb->ki_pos')
    replace('guest_swap_kernel.h','cap=min_t(size_t,PS_K,s_window_pages);','cap=min_t(size_t,PS_K-!!(mnt->profile->logical[0]%B),s_window_pages);')
    replace('guest_swap_kernel.h','rntfs_map_direct_span(mnt->parser,data->parser,0,B,&phys,&span)','rntfs_lab_cached_alloc_piece(mnt->parser,data->parser,0,mnt->profile->logical[0],&phys,&span)')
    replace('guest_swap_kernel.h','rntfs_map_direct_span(mnt->parser,future,i*B,B,&phys,&span)','rntfs_lab_cached_alloc_piece(mnt->parser,future,i*B,mnt->profile->logical[0],&phys,&span)')
    replace('guest_swap_kernel.h','m->len!=m->slots*B||!IS_ALIGNED(m->off,B)||m->off<end||m->off>(mnt->profile->tp*(u64)B)||m->len>(mnt->profile->tp*(u64)B)-m->off','!IS_ALIGNED(m->off,B)||m->off<end||m->off>=mnt->profile->logical[0]||m->len!=min_t(u64,m->slots*B,mnt->profile->logical[0]-m->off)')
    replace('guest_swap_kernel.h','rntfs_window_propose(PS_N,PS_K,w->prior','rntfs_window_propose(PS_N,PS_K,!!(mnt->profile->logical[0]%B),w->prior')
    replace('guest_swap_kernel.h','static int typed_publish_locked(struct inode *inode,const struct rntfs_buffered_batch *batch)','static int typed_publish_locked(struct inode *inode,struct rntfs_buffered_batch *batch)')
    replace('guest_swap_kernel.h','    memcpy(w->sp_next,mnt->sp_crc,(PS_N*sizeof(*w->sp_next)));','''    batch->tail_valid=false;
    if(mnt->profile->logical[0]%B&&folio_pos(batch->folios[batch->count-1])/B==PS_N-1){
        size_t visible=mnt->profile->logical[0]%B;u64 dest=rphys(mnt,w->next,PS_N-1);
        /* Matched terminal ownership means neither hidden suffix can
         * become visible elsewhere. Preserve exact existing destination
         * physical suffix, not the zeroed logical pagecache slack.
         * Borrowed mode assembles only this one full physical page. */
        if(dest==U64_MAX){rc=-EUCLEAN;goto out;}
        rc=rntfs_read_disk(sb,dest,w->a,B);if(rc)goto out;
        if(batch->borrowed){
            struct folio *f=batch->folios[batch->count-1];const void *src;
            if(!folio_test_writeback(f)||!folio_test_uptodate(f)||folio_test_dirty(f)){rc=-EUCLEAN;goto out;}
            src=kmap_local_folio(f,0);memcpy(batch->tail_data,src,visible);kunmap_local(src);
            memcpy(batch->tail_data+visible,w->a+visible,B-visible);batch->tail_valid=true;
        }else memcpy(batch->data+(batch->count-1)*B+visible,w->a+visible,B-visible);
    }
    memcpy(w->sp_next,mnt->sp_crc,(PS_N*sizeof(*w->sp_next)));''')
    replace('guest_swap_kernel.h','            src=kmap_local_folio(f,0);page_crc=typed_crc(src,B);kunmap_local(src);','''            if(batch->tail_valid&&i+1==batch->count)page_crc=typed_crc(batch->tail_data,B);
            else{src=kmap_local_folio(f,0);page_crc=typed_crc(src,B);kunmap_local(src);}''')
    replace('guest_swap_rust.rs','struct OriginState {pages:', 'struct OriginState {logical:[u64;2],pages:')
    replace('guest_swap_rust.rs','let expected_len=if i==0{length}else if i==1{bound.pages[1] as u64*B as u64}else{ctl_len};','let expected_len=if i==0{length}else if i==1{bound.logical[1]}else{ctl_len};')
    replace('guest_swap_rust.rs','if size!=expected_len||init!=size||u64_at(a.raw,40)?!=size','if size!=expected_len||init!=size||u64_at(a.raw,40)?!=size.div_ceil(B as u64)*B as u64')
    replace('guest_swap_rust.rs','if size==0||size%B as u64!=0||init!=size||u64_at(a.raw,40)?!=size{return Err(EUCLEAN);}','''if size==0||size>8192*B as u64||init!=size||
           u64_at(a.raw,40)?!=size.div_ceil(B as u64)*B as u64{return Err(EOPNOTSUPP);}
        o.logical[i]=size;
        if i==1&&(size>o.logical[0]||size%B as u64!=o.logical[0]%B as u64||
                   (size%B as u64!=0&&size<=B as u64)){return Err(EOPNOTSUPP);}''')
    replace('guest_swap_rust.rs','let pages=usize::try_from(size/B as u64)','let pages=usize::try_from(size.div_ceil(B as u64))')
    replace('guest_swap_rust.rs','size!=bound.pages[side] as u64*B as u64||init!=size||u64_at(a.raw,40)?!=size','size!=bound.logical[side]||init!=size||u64_at(a.raw,40)?!=bound.pages[side]as u64*B as u64')
    replace('guest_swap_rust.rs','fn ps_map(dims:[usize;2],bytes:','fn ps_map(dims:[usize;2],tail:bool,bytes:')
    replace('guest_swap_rust.rs','WindowMap::parse(bytes,dims)','WindowMap::parse(bytes,dims,tail)')
    replace('guest_swap_rust.rs','fn rntfs_window_valid(n:usize,k:usize,a:','fn rntfs_window_valid(n:usize,k:usize,tail:u8,a:')
    replace('guest_swap_rust.rs','fn rntfs_window_relation(n:usize,k:usize,a:','fn rntfs_window_relation(n:usize,k:usize,tail:u8,a:')
    replace('guest_swap_rust.rs','fn rntfs_window_propose(target:usize,k:usize,a:','fn rntfs_window_propose(target:usize,k:usize,tail:u8,a:')
    p=dst/'guest_swap_rust.rs';s=p.read_text()
    assert s.count('ps_map([n,k],a)')==2;s=s.replace('ps_map([n,k],a)','ps_map([n,k],tail!=0,a)')
    assert s.count('ps_map([n,k],b)')==1;s=s.replace('ps_map([n,k],b)','ps_map([n,k],tail!=0,b)')
    assert s.count('ps_map([target,k],unsafe')==1;s=s.replace('ps_map([target,k],unsafe','ps_map([target,k],tail!=0,unsafe')
    p.write_text(s)
    replace('guest_swap_rust.rs',"owner:usize,basis:native_origins::Basis<'_>,epoch:u64)", "owner:usize,basis:native_origins::Basis<'_>,epoch:u64,visible:u64)")
    replace('guest_swap_rust.rs','let map=ps_map(basis.dims,mask)?;','let map=ps_map(basis.dims,visible%B as u64!=0,mask)?;')
    replace('guest_swap_rust.rs','if size!=len||init!=len||u64_at(a.raw,40)?!=len', 'if size!=visible||init!=size||u64_at(a.raw,40)?!=len')
    replace('guest_swap_rust.rs','ps_map(bound.pages,mask)?;','ps_map(bound.pages,bound.logical[0]%B as u64!=0,mask)?;')
    replace('guest_swap_rust.rs','?,mask,i,basis,epoch)?;', '?,mask,i,basis,epoch,bound.logical[i])?;')
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    z=p.parse_args().out.absolute()
    assert not z.exists() and not z.is_symlink();build(z)
