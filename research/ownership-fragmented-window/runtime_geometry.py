#!/usr/bin/env python3
"""Positive bounded file-size independent S kernel, no image/input-device API."""
from pathlib import Path
import tempfile,struct,os,shutil,hashlib
import per_mount as pm
fw=pm.fw;rg=fw.rg;nt=fw.nt;B=4096;R=fw.R
TAGS=(b'RNGWMD01',b'RNGWHD01',b'RNGWCK01')
def wire(cookie,kind,*a,**kw):
 w=bytearray(fw.wire(cookie,kind,*a,**kw));w[:8]=TAGS[kind];struct.pack_into('<I',w,B-4,rg.typed.crc(w[:-4]));return bytes(w)
def build(dst):
 pm.mount_build(dst)
 p=dst/'swap_fixture.h';s=p.read_text();s=R(s,'#define SWAP_BYTES (16ULL<<20)','#define EN_MAX_TARGET_PAGES 8192u\n#define EN_MAX_RESERVE_PAGES 256u');s=R(s,'struct en_state {','struct en_state {\n    size_t tp,rp;')
 s=s.replace('RNFGEN01','RNGGEN02');s=R(s,'get_unaligned_le64(p+24)!=SWAP_BYTES||','');s=R(s,'get_unaligned_le64(p+184)!=64ULL*EN_B||','')
 i=s.index('    dst->ctl=');s=s[:i]+'''    {
      u64 t=get_unaligned_le64(p+24),r=get_unaligned_le64(p+184);
      if(!r||!t||t<r||t%EN_B||r%EN_B||t/EN_B>EN_MAX_TARGET_PAGES||r/EN_B>EN_MAX_RESERVE_PAGES)goto out;
      dst->tp=t/EN_B;dst->rp=r/EN_B;
    }
'''+s[i:];p.write_text(s)
 p=dst/'pool_map.h';s=p.read_text().replace('#define PS_K 64u','#define PS_K (mnt->profile->rp)').replace('#define PS_N 4096u','#define PS_N (mnt->profile->tp)')
 s=s.replace('rntfs_window_valid(const u8','rntfs_window_valid(size_t,size_t,const u8').replace('rntfs_window_relation(const u8','rntfs_window_relation(size_t,size_t,const u8').replace('rntfs_window_propose(const u8','rntfs_window_propose(size_t,size_t,const u8')
 s=s.replace('ps_valid(const u8 *m){return !rntfs_window_valid(m);','ps_valid(const struct en_state *ep,const u8 *m){return !rntfs_window_valid(ep->tp,ep->rp,m);')
 s=s.replace('ps_relation(const u8 *a,const u8 *b){return !rntfs_window_relation(a,b);','ps_relation(const struct en_state *ep,const u8 *a,const u8 *b){return !rntfs_window_relation(ep->tp,ep->rp,a,b);')
 s=s.replace('rside(const u8','rside(const struct rntfs_sb *mnt,const u8').replace('rside(m,v)','rside(mnt,m,v)')
 s=s.replace('memcmp(m,"PM01",4)||m[4]>32','memcmp(m,"RWM1",4)||m[8]>32||get_unaligned_le16(m+4)!=PS_N||get_unaligned_le16(m+6)!=PS_K').replace('j<m[4]','j<m[8]').replace('m+8+4*j','m+12+4*j').replace('m+10+4*j','m+14+4*j')
 p.write_text(s)
 p=dst/'session_wire.h';s=p.read_text().replace('ps_valid(r->','ps_valid(enp,r->').replace('ps_relation(r->','ps_relation(enp,r->')
 for a,b in zip(fw.TAGS,TAGS):assert s.count(a.decode())==2;s=s.replace(a.decode(),b.decode())
 p.write_text(s)
 p=dst/'guest_swap_kernel.h';s=p.read_text();s=R(s,'sp_next[SWAP_BYTES/B]','sp_next[EN_MAX_TARGET_PAGES]');s=R(s,'    size_t i;u32 sum=~0U;int rc;','    struct rntfs_sb *mnt=sb->s_fs_info;size_t i;u32 sum=~0U;int rc;')
 s=s.replace('rside(w->','rside(mnt,w->').replace('SWAP_BYTES','(mnt->profile->tp*(u64)B)').replace('rntfs_window_propose(w->','rntfs_window_propose(PS_N,PS_K,w->').replace('sizeof(w->sp_next)','(PS_N*sizeof(*w->sp_next))')
 # Same independently registered target/reserve lengths must agree with the
 # two decoded real native FILE records before the mount becomes writable.
 s=R(s,'    rc=fence(sb);if(!rc)rc=ss_verify_open(sb,w);','''    if(mnt->fragment.pages[0]!=PS_N||mnt->fragment.pages[1]!=PS_K){rc=-EUCLEAN;goto out;}
    rc=fence(sb);if(!rc)rc=ss_verify_open(sb,w);''');p.write_text(s)
 p=dst/'vfs.c';s=R(p.read_text(),'struct fragment_basis {size_t count[2];','struct fragment_basis {size_t pages[2];size_t count[2];');p.write_text(s)
 p=dst/'super_kernel.h';s=p.read_text().replace('SWAP_BYTES/B','(m->profile->tp)');p.write_text(s)
 p=dst/'session_state.h';s=p.read_text().replace('sizeof(w->sp_next)','(mnt->profile->tp*sizeof(*w->sp_next))');p.write_text(s)
 shutil.copyfile(fw.D/'runtime_window.rs',dst/'window_ownership.rs')
 p=dst/'pool_map.rs';s=p.read_text();i=s.index('#[path="window_ownership.rs"]');s=s[:i]+'''#[path="window_ownership.rs"] mod window;
pub struct WindowMap(window::Window);
impl WindowMap {
 pub fn parse(b:&[u8;512],dims:[usize;2])->Result<Self,Error>{
  let g=window::Geometry::new(dims[0],dims[1]).map_err(werr)?;window::Window::decode(g,b).map(Self).map_err(werr)}
 pub fn origin_piece(&self,o:usize,v:usize)->Result<(usize,usize,usize),Error>{self.0.origin_piece(o,v).map_err(werr)}
 pub fn relation(&self,n:&Self)->Result<(),Error>{self.0.relation(&n.0).map_err(werr)}
 pub fn proposed(&self,v:usize,n:usize)->Result<[u8;512],Error>{self.0.exchange(v,n).map(|p|p.encode()).map_err(werr)}
}
fn werr(e:window::Error)->Error{match e{window::Error::Capacity=>Error::Capacity,_=>Error::Invalid}}
''';p.write_text(s)
 p=dst/'native_origins.rs';s=p.read_text();s=R(s,"    streams: [&'a [Span]; 2],","    pub dims:[usize;2],\n    streams: [&'a [Span]; 2],");s=R(s,"pub fn new(volume_pages: u64, streams:","pub fn new(volume_pages: u64, dims:[usize;2], streams:");s=R(s,'[N, K].iter().enumerate()', 'dims.iter().enumerate()');s=R(s,'Ok(Self { streams })','Ok(Self { dims,streams })');s=R(s,'let end = *[N, K].get(o)', 'let end = *self.dims.get(o)');s=s.split('#[cfg(test)]')[0]+(fw.D/'runtime_origins_tests.rs').read_text();p.write_text(s)
 p=dst/'guest_swap_rust.rs';s=p.read_text()
 s=R(s,'struct OriginState {count:', 'struct OriginState {pages:[usize;2],count:')
 s=R(s,'native_origins::Basis::new(v.geometry.volume_bytes/(B as u64),[self.stream','native_origins::Basis::new(v.geometry.volume_bytes/(B as u64),self.pages,[self.stream')
 s=R(s,'pool_map::K as u64*B as u64','bound.pages[1] as u64*B as u64')
 s=R(s,'if size!=[pool_map::N,pool_map::K][i]as u64*B as u64||init!=size||u64_at(a.raw,40)?!=size{return Err(EUCLEAN);}', '''if size==0||size%B as u64!=0||init!=size||u64_at(a.raw,40)?!=size{return Err(EUCLEAN);}
        let pages=usize::try_from(size/B as u64).map_err(|_|OVERFLOW)?;
        if pages>[8192,256][i] || (i==1 && pages>o.pages[0]){return Err(EOPNOTSUPP);}
        o.pages[i]=pages;''')
 s=R(s,'[pool_map::N,pool_map::K][side]','bound.pages[side]')
 s=R(s,'fn ps_map(bytes:','fn ps_map(dims:[usize;2],bytes:');s=R(s,'WindowMap::parse(bytes)','WindowMap::parse(bytes,dims)')
 s=R(s,'fn rntfs_window_valid(a:', 'fn rntfs_window_valid(n:usize,k:usize,a:');s=R(s,'fn rntfs_window_relation(a:', 'fn rntfs_window_relation(n:usize,k:usize,a:');s=R(s,'fn rntfs_window_propose(a:', 'fn rntfs_window_propose(target:usize,k:usize,a:')
 s=s.replace('ps_map(a)','ps_map([n,k],a)').replace('ps_map(b)','ps_map([n,k],b)').replace('ps_map(unsafe','ps_map([target,k],unsafe')
 s=R(s,'let map=ps_map(mask)?;let pages=[pool_map::N,pool_map::K][owner]','let map=ps_map(basis.dims,mask)?;let pages=basis.dims[owner]')
 s=R(s,'let basis=bound.basis(v)?;ps_map(mask)?;', 'let basis=bound.basis(v)?;ps_map(bound.pages,mask)?;')
 p.write_text(s)
def prep(t,split,v,res,shape,*,comparison_arena=False,media_mib=128):
 # The existing fixture writer generates only new temp files. A dynamic
 # registered profile changes normal file sizes, not trusted host paths.
 f=rg.typed.generate(t,split,v,res,fragmented=True,fragment_profile=shape,registered_pages=(len(v[0])//B,len(res)//B),comparison_arena=comparison_arena,media_mib=media_mib)
 p=bytearray(fw.e.profile(f));p[:8]=b'RNGGEN02';struct.pack_into('<Q',p,24,len(v[0]));struct.pack_into('<Q',p,184,len(res));struct.pack_into('<I',p,len(p)-4,rg.typed.crc(p[:-4]));p=bytes(p)
 with f['image'].open('r+b')as fp:
  fp.seek(f['ranges'][2]);fp.write(bytes(22*B))
  for kind,n in [(1,0),(0,4),(2,8)]:fp.seek(f['ranges'][2]+n*B);fp.write(wire(f['cookie'],kind,0,0)*2)
  fp.seek(f['ranges'][2]+16*B);fp.write(p);fp.flush();os.fsync(fp.fileno())
 f['regpin']=hashlib.sha256(p).digest();return f
if __name__=='__main__':
 with tempfile.TemporaryDirectory()as tmp:
  p=Path(tmp)/'module';build(p);rg.base.build(p,Path(os.environ['RK_SWAP_MODULES']))
 print('DYNAMIC_GEOMETRY_MODULE_BUILT')
