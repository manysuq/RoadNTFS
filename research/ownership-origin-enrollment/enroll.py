#!/usr/bin/env python3
"""A volume-independent laboratory module deriving both origin maps from
the independently enrolled native FILEs. Only synthetic regular images."""
from pathlib import Path
import tempfile,sys,struct,os,shutil,hashlib
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-origins'))
import fragment_gate as fg
import fragment_normal as normal
rg=fg.rg;B=fg.B;R=fg.R
def setup(dst):
    # The static fixture composer supplies the common kernel implementation.
    # Both placeholder declarations below are removed entirely before build;
    # neither a volume extent nor an MFT address is embedded in the binary.
    fg.instrument(dst,dict(header=(HERE/'enrolled.h').read_text(),origins=[[(0,1,4096)],[(0,4097,64)]]))
    p=dst/'pool_map.rs';s=p.read_text();s=R(s,'pub struct Span {','#[repr(C)]\npub struct Span {');p.write_text(s)
    p=dst/'vfs.c';s=p.read_text();s=R(s,'struct rntfs_sb {','''struct fragment_span {size_t vcn;u64 lcn;size_t pages;};
struct fragment_basis {size_t count[2];struct fragment_span spans[2][32];};
struct rntfs_sb {
    struct fragment_basis fragment;
''');s=R(s,'static int __init rntfs_init(void) { return register_filesystem(&rntfs_type); }','static int __init rntfs_init(void) { int err=en_load();return err?err:register_filesystem(&rntfs_type); }');p.write_text(s)
    p=dst/'guest_swap_rust.rs';s=p.read_text();i=s.index('include!("origin_const.rs");');j=s.index('#[inline(never)]\nfn fragment_seed',i)
    s=s[:i]+(HERE/'runtime.rs').read_text()+'\n'+s[j:]
    s=R(s,'fn fragment_seed(v:&Volume,rec:', 'fn fragment_seed(v:&Volume,bound:&OriginState,rec:')
    s=R(s,'let want=[ORIGIN_T,ORIGIN_R].get(side).copied().ok_or(EIO)?;', 'let want=bound.stream(side)?;')
    s=R(s,'fn range_expected(v:&Volume,owners:', 'fn range_expected(v:&Volume,bound:&OriginState,owners:')
    s=R(s,'let basis=fragment_basis(v)?;', 'let basis=bound.basis(v)?;')
    s=R(s,'fragment_seed(v,record_mut','fragment_seed(v,bound,record_mut')
    s=R(s,'fn rntfs_range_expected(state:*const c_void,target:', 'fn rntfs_range_expected(state:*const c_void,bind:*const c_void,target:')
    s=R(s,'    match range_expected(v,[target,reserved]', '''    if bind.is_null()||!bind.cast::<OriginState>().is_aligned(){return EINVAL;}
    let bound=unsafe{&*bind.cast::<OriginState>()};
    match range_expected(v,bound,[target,reserved]''')
    s=R(s,'fn typed_audit(v:&Volume,ctx:*mut c_void,owners:','fn typed_audit(v:&Volume,bound:&OriginState,all:&mut [Protected],ctx:*mut c_void,owners:')
    s=R(s,'    let mut all=[Protected::new(0,0,0,0,false);10];','    if all.len()!=72{return Err(EINVAL);}')
    s=R(s,'let origins=[ORIGIN_T,ORIGIN_R][i];','let origins=bound.stream(i)?;')
    s=R(s,'let mut found=[false;10]','let mut found=[false;72]')
    s=R(s,'fn rntfs_typed_audit(ctx:*mut c_void,state:*const c_void,','fn rntfs_typed_audit(ctx:*mut c_void,state:*const c_void,bind:*const c_void,area:*mut u64,')
    s=R(s,'    match typed_audit(v,ctx,own,','''    const _:()=assert!(core::mem::size_of::<Protected>()<=40&&core::mem::align_of::<Protected>()<=8);
    if bind.is_null()||!bind.cast::<OriginState>().is_aligned()||area.is_null()||!area.is_aligned(){return EINVAL;}
    let bound=unsafe{&*bind.cast::<OriginState>()};unsafe{core::ptr::write_bytes(area,0,72*5)};
    let pa=unsafe{slice::from_raw_parts_mut(area.cast::<Protected>(),72)};
    match typed_audit(v,bound,pa,ctx,own,''')
    assert all(x not in s for x in ('ORIGIN_T','ORIGIN_R','origin_const.rs','fragment_basis(v)'))
    p.write_text(s);(dst/'origin_const.rs').unlink()
    p=dst/'pool_map.h';s=p.read_text();i=s.index('struct native_origin_extent');j=s.index('static bool ps_valid',i)
    s=s[:i]+'''static u64 rphys(const struct rntfs_sb *mnt,const u8 *mask,size_t v)
{
    unsigned int j=rside(mask,v),o=!!j;size_t q=j?j-1:v,i;
    const struct fragment_basis *b=&mnt->fragment;
    for(i=0;i<b->count[o];i++){
        const struct fragment_span *s=&b->spans[o][i];
        if(q>=s->vcn && q-s->vcn<s->pages)return (s->lcn+q-s->vcn)*B;
    }
    return U64_MAX;
}
'''+s[j:];p.write_text(s)
    p=dst/'guest_swap_kernel.h';s=p.read_text();s=R(s,'struct typed_work {','''extern size_t rntfs_native_origin_size(void);
extern int rntfs_native_origin_derive(const void *,u64,u16,u64,u16,const u64 *,size_t,const u8 *,u8 *,void *);
struct typed_work {
    u64 fragment_census[72*5];
''')
    s=R(s,'rntfs_typed_audit(void *,const void *,const u64 *','rntfs_typed_audit(void *,const void *,const void *,u64 *,const u64 *')
    s=R(s,'rntfs_typed_audit(sb,mnt->parser,owners','rntfs_typed_audit(sb,mnt->parser,&mnt->fragment,w->fragment_census,owners')
    s=R(s,'rntfs_range_expected(const void *,u64,u16','rntfs_range_expected(const void *,const void *,u64,u16')
    assert s.count('rntfs_range_expected(mnt->parser,')==2;s=s.replace('rntfs_range_expected(mnt->parser,','rntfs_range_expected(mnt->parser,&mnt->fragment,')
    cstart=s.index('static int check_payload');cend=s.index('#include "session_wire.h"');seg=s[cstart:cend].replace('rphys(w->next,','rphys(sb->s_fs_info,w->next,');s=s[:cstart]+seg+s[cend:]
    s=s.replace('rphys(mnt->range_side,','rphys(mnt,mnt->range_side,').replace('rphys(w->next,','rphys(mnt,w->next,')
    s=R(s,'    rc=fence(sb);if(!rc)rc=ss_verify_open(sb,w);','''    if(rntfs_native_origin_size()!=sizeof(mnt->fragment)){rc=-EUCLEAN;goto out;}
    rc=rntfs_native_origin_derive(mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,
        swap_group_at,SWAP_GROUPS,swap_initial_groups,w->a,&mnt->fragment);if(rc)goto out;
    pr_info("NATIVE_FRAGMENT_BASIS groups=%u target_runs=%zu reserve_runs=%zu\\n",
       SWAP_GROUPS,mnt->fragment.count[0],mnt->fragment.count[1]);
    rc=fence(sb);if(!rc)rc=ss_verify_open(sb,w);''');p.write_text(s)
    p=dst/'super_kernel.h';s=p.read_text().replace('rphys(d->next,','rphys(m,d->next,').replace('rntfs_range_expected(mnt->parser,','rntfs_range_expected(mnt->parser,&mnt->fragment,');p.write_text(s)
def profile(f):
    with f['image'].open('rb') as rd:boot=rd.read(512);rd.seek(f['cp']);control=rd.read(B)
    h=bytearray(256);h[:8]=b'RNFGEN01';length=256+512+5*B+4
    struct.pack_into('<IIQQI',h,8,1,length,128<<20,16<<20,len(f['plans']))
    struct.pack_into('<4Q',h,40,f['ranges'][2],f['cp'],f['guard'],f['mirror']);struct.pack_into('<6Q',h,72,*f['ids'],*f['seq'])
    struct.pack_into('<4Q',h,120,*f['ranges'][:2],*(f['plans']+[0])[:2]);h[152:184]=f['cookie'];struct.pack_into('<QQ',h,184,64*B,22*B)
    # No extra origin span or absolute LCN is present in this format.
    result=bytes(h)+boot+control+b''.join(f['groups'][0]).ljust(2*B,b'\0')+b''.join(f['clean']);assert len(result)+4==length
    return result+struct.pack('<I',rg.typed.crc(result))
def main():
    k=Path(os.environ['RK_SWAP_MODULES']);hsh=[];maps=[]
    with tempfile.TemporaryDirectory(prefix='rntfs-bound-runtime-origin-')as tmp:
        dst=Path(tmp)/'src';setup(dst);ko=rg.base.build(dst,k);digest=hashlib.sha256(ko).hexdigest()
        def init(t,f,compiled,exe,original):
            assert ko is compiled;p=profile(f);hsh.append(hashlib.sha256(p).hexdigest());maps.append(f["origins"])
            entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-seed',0o100400,p,0,0),('expected-0',0o100400,original,0,0)]
            rd=t/'enrolled.gz';rd.write_bytes(rg.typed.newc(entries));return rd
        for split,shape in [(False,0),(True,0),(True,1)]:normal.main(split,module=ko,init=init,fragment_profile=shape)
        assert len(set(hsh))==3 and maps[-1][0]!=maps[0][0] and maps[-1][1]!=maps[0][1];print('SAME_MODULE_FRAGMENTED_ENROLLMENT_PASS',digest,*hsh,flush=True)
if __name__=='__main__':main()
