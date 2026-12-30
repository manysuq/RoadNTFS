#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate enrolled V3 stage: no changes in original runtime or DATA sink."""
import argparse,hashlib,importlib.util
from pathlib import Path
H=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('v2',H.parent/'standard-two-target-rust'/'stage.py')
v2=importlib.util.module_from_spec(spec);spec.loader.exec_module(v2)
def stage(out):
    v2.stage(out)
    p=out/'direct_native/authority.rs';s=p.read_text()
    def sub(a,b):
        nonlocal s
        assert s.count(a)==1,(a[:120],s.count(a));s=s.replace(a,b)
    sub('ROADNTFS-ST2-FULL-GRANT-V2\\0','ROADNTFS-ST2-FULL-GRANT-E2-V3\\0')
    sub('pub const V2_DATA:u64=16*1024*1024;', 'pub const V2_DATA:u64=16*1024*1024;\npub const V2_RESERVE:u64=8*1024*1024;')
    sub('u64::from(l.control),u64::from(l.control_seq),V2_DATA]', 'u64::from(l.control),u64::from(l.control_seq),V2_DATA,V2_RESERVE]')
    sub('l.version==2&&a.volume_clusters','l.version==3&&a.volume_clusters')
    a=s.index('    // Explicit synthetic V2 control content')
    b=s.index('\n}\nfn v2_allocatable',a)
    s=s[:a]+'    Ok(())'+s[b:]   # enrolled check only in validate_enrolled below
    sub('add(l.reserve,Some(l.reserve_seq),DATA,Name::Unnamed,V2_DATA,true)?;',
        'add(l.reserve,Some(l.reserve_seq),DATA,Name::Unnamed,V2_RESERVE,true)?;')
    sub('guard:[u64;2],loc:[parent::SelectedLocator;2],allocated:u64','guard:[u64;2],loc:[parent::SelectedLocator;2],allocated:u64,\n    origins:&\'a [Origin;3],control_at:u64,control_group:u64')
    sub('pub fn allocated(&self)->u64{self.allocated}', '''pub fn allocated(&self)->u64{self.allocated}
    pub fn origin(&self,t:usize)->Result<&Origin>{self.origins.get(t).ok_or(Error::Identity)}''')
    sub('pub fn validate_v2<','fn validate_v2<')
    sub('seen:&mut[u8;4096],plan:&mut[u64],w:&mut Workspace)->Result<V2Validated<\'a>>{',
        'seen:&mut[u8;4096],plan:&mut[u64],w:&mut Workspace,origins:&\'a mut [Origin;3])->Result<V2Validated<\'a>>{')
    # Reuse the now-dead census bitmap for exact native group ownership.
    # No extra u64 table, recursive sort, relaxed wire ordering or format change.
    sub('seen:&mut[u8;4096],plan:&mut[u64],w:&mut Workspace,origins:', 'seen:&mut[u8;4096],w:&mut Workspace,origins:')
    sub('v2_wire(s,l,p,plan)?;', 'v2_wire(s,l,p,seen)?;')
    sub('p:&[Span],plan:&mut[u64])->Result<usize>{', 'p:&[Span],set:&mut[u8;4096])->Result<usize>{')
    sub('    require(plan.len()>=V2_NGROUP,Error::Unsupported)?;\n    let mut n=1usize;plan[0]=0;',
        '    set.fill(0);set[0]=1;let mut n=1usize; // native boot group zero')
    sub('require(n<plan.len(),Error::Unsupported)?;plan[n]=c;n+=1;',
        'require(n<V2_NGROUP,Error::Unsupported)?;require(group_set::insert(set,c),Error::Identity)?;n+=1;')
    sub('    plan[..n].sort_unstable();\n    require(plan[..n].windows(2).all(|p|p[0]<p[1])&&s.wire.lcns==&plan[..n],Error::Identity)?;',
        '    require(group_set::matches(set,s.wire.lcns,n),Error::Identity)?;')
    sub('    Ok(V2Validated{proposal:V2Registered{seed:s,layout:l,coords:[a,b],guard,loc:[la,lb],allocated},shared:[root,reserve,control]})',
        '''    for t in l.target {plain_origin(s.base,t.file,t.file_seq,V2_DATA,scratch)?;}
    plain_origin(s.base,l.reserve,l.reserve_seq,V2_RESERVE,scratch)?;
    plain_origin(s.base,l.control,l.control_seq,(38*GROUP)as u64,scratch)?;
    origin_into(p,l.target[0].file,l.target[0].file_seq,V2_DATA,a.target,&mut origins[0])?;
    origin_into(p,l.target[1].file,l.target[1].file_seq,V2_DATA,b.target,&mut origins[1])?;
    origin_into(p,l.reserve,l.reserve_seq,V2_RESERVE,reserve,&mut origins[2])?;
    let control_at=v2_map(p,l.control,DATA,Name::Unnamed,0)?;
    for vcn in 0..38{require(v2_map(p,l.control,DATA,Name::Unnamed,vcn)?==control_at+vcn,Error::Identity)?;}
    Ok(V2Validated{proposal:V2Registered{seed:s,layout:l,coords:[a,b],guard,loc:[la,lb],allocated,origins,control_at,control_group:control},shared:[root,reserve,control]})''')
    # Report-only callers receive only a checked scalar; the original
    # authority constructor uses the identical private role check.
    sub("    pub fn admit(self)->Result<V2Registered<'a>>{", "    fn check_roles(&self)->Result<()>{")
    sub('        Ok(self.proposal)\n    }', """        Ok(())
    }
    pub(crate) fn checked_count(&self)->Result<u64>{self.check_roles()?;Ok(self.proposal.allocated)}
    pub fn admit(self)->Result<V2Registered<'a>>{self.check_roles()?;Ok(self.proposal)}
""".rstrip())
    # No public entry that authorizes a grant before exact native enrollment checks.
    a=s.index("pub fn register_v2<'a,H:")
    s=s[:a]+'\n'+(H/'enrollment.rs').read_text()+'\nmod group_set;\n';p.write_text(s)
    module=out/'direct_native'/'authority'
    module.mkdir(exist_ok=True)
    (module/'group_set.rs').write_text((H/'group_set.rs').read_text())
    p=out/'direct_native/capture.rs';s=p.read_text()
    # Split off-stack init without copying pending page arrays on kernel stack.
    a='''        let s=registered.snapshot();require(live==s.wire.bytes,Error::Changed)?;'''
    assert s.count(a)==1
    s=s.replace(a,'''        let (targets,guard)=Self::proofs(&registered,live,w)?;
        Ok(Self{registered,live,targets,guard,book:LeaseBook::EMPTY,
            pair:core::array::from_fn(|_|MetaDelta{physical:0,offset:0,after:[0;GROUP]}),active:None,requested:None,offered:[None;2],closed:false})
    }
    fn proof_target(registered:&V2Registered<'a>,t:usize,w:&mut StampWork)->Result<TargetProofV2>{
        let s=registered.snapshot();''')
    a='''        Ok(Self{registered,live,targets,guard,book:LeaseBook::EMPTY,
            pair:core::array::from_fn(|_|MetaDelta{physical:0,offset:0,after:[0;GROUP]}),active:None,requested:None,offered:[None;2],closed:false})
    }
    fn current'''
    assert s.count(a)==1;s=s.replace(a,'''        Ok((targets,guard))
    }
    /// Initialized only after all fallible checks; caller provides aligned,
    /// uniquely owned, nonoverlapping off-stack storage and stable inputs.
    pub unsafe fn bind_at(dst:*mut Self,registered:V2Registered<'a>,live:&'b mut[u8],w:&mut StampWork)->Result<()> {
        let(targets,guard)=Self::proofs(&registered,live,w)?;
        unsafe{
            ptr::addr_of_mut!((*dst).registered).write(registered);
            ptr::addr_of_mut!((*dst).live).write(live);
            ptr::addr_of_mut!((*dst).targets).write(targets);
            ptr::addr_of_mut!((*dst).guard).write(guard);
            ptr::addr_of_mut!((*dst).book).write(LeaseBook::EMPTY);
            ptr::write_bytes(ptr::addr_of_mut!((*dst).pair).cast::<MetaDelta>(),0,2);
            ptr::addr_of_mut!((*dst).active).write(None);
            ptr::addr_of_mut!((*dst).requested).write(None);
            ptr::addr_of_mut!((*dst).offered).write([None;2]);
            ptr::addr_of_mut!((*dst).closed).write(false);
        }Ok(())
    }
    pub fn origin(&self,t:usize)->Result<&super::authority::Origin>{self.registered.origin(t)}
    fn current''')
    a="""        let mut bind=|t:usize|->Result<TargetProofV2>{"""
    assert s.count(a)==1;s=s.replace(a,'')
    a="""        };
        let targets=[bind(0)?,bind(1)?];
        let lcn=registered.guard();"""
    b="""    }
    fn proof_guard(registered:&V2Registered<'a>,w:&mut StampWork)->Result<GuardProofV2>{
        let s=registered.snapshot();
        let lcn=registered.guard();"""
    assert s.count(a)==1;s=s.replace(a,b)
    a="""        Ok((targets,guard))
    }"""
    b="""        Ok(guard)
    }
    fn proofs(registered:&V2Registered<'a>,live:&[u8],w:&mut StampWork)->Result<([TargetProofV2;2],GuardProofV2)>{
        require(live==registered.snapshot().wire.bytes,Error::Changed)?;
        Ok(([Self::proof_target(registered,0,w)?,Self::proof_target(registered,1,w)?],Self::proof_guard(registered,w)?))
    }
    // Do not return or assemble both large proofs on the mount's kernel
    // stack. The inactive owner slot retains no resources on partial bind.
    // Enforce that this fieldwise initialization never leaks a Drop type.
    #[inline(never)]
    unsafe fn proof_target_at(registered:&V2Registered<'a>,t:usize,w:&mut StampWork,dst:*mut TargetProofV2)->Result<()>{
        const _: ()=assert!(!core::mem::needs_drop::<TargetProofV2>());
        let p=Self::proof_target(registered,t,w)?;
        unsafe{dst.write(p);}Ok(())
    }"""
    assert s.count(a)==1;s=s.replace(a,b)
    a="""        let(targets,guard)=Self::proofs(&registered,live,w)?;
        unsafe{
            ptr::addr_of_mut!((*dst).registered).write(registered);
            ptr::addr_of_mut!((*dst).live).write(live);
            ptr::addr_of_mut!((*dst).targets).write(targets);"""
    b="""        require(live==registered.snapshot().wire.bytes,Error::Changed)?;
        let guard=Self::proof_guard(&registered,w)?;
        unsafe{
            let p=ptr::addr_of_mut!((*dst).targets).cast::<TargetProofV2>();
            Self::proof_target_at(&registered,0,w,p)?;
            Self::proof_target_at(&registered,1,w,p.add(1))?;
            ptr::addr_of_mut!((*dst).registered).write(registered);
            ptr::addr_of_mut!((*dst).live).write(live);"""
    assert s.count(a)==1;s=s.replace(a,b)
    p.write_text(s)
    p=out/'parser.rs';assert hashlib.sha256(p.read_bytes()).hexdigest()=='1d14bd4f409e0c599678a060c4ee84a93c67eaa6540a60f46d8deee081f37823'
    p.write_text(p.read_text()+'\nmod v2_enrolled_ffi;\n')
    (out/'v2_enrolled_ffi.rs').write_text((H/'ffi.rs').read_text())
    (out/'standard_v2_adapter.c').write_text((H/'adapter.c').read_text())
    (out/'st2_ffi.h').write_text((H/'st2_ffi.h').read_text())
    p=out/'Makefile';s=p.read_text();assert s.count('rust_ntfs-y := vfs.o parser.o')==1
    p.write_text(s.replace('rust_ntfs-y := vfs.o parser.o','rust_ntfs-y := vfs.o parser.o standard_v2_adapter.o'))
    # The pinned staged file is shared with older experimental stages. Apply the
    # audited transformation only here, never to the original driver tree.
    import subprocess
    parent=out/'direct_native'/'parent.rs'
    assert hashlib.sha256(parent.read_bytes()).hexdigest()=='cf97b8c9c074423caac9ec18853696fb2ff64375f286c4edf0925fe865390ec2'
    subprocess.run(['patch','--batch','--forward','--fuzz=0','-s','-p1','-i',str(H/'parent-workspace.patch')],cwd=out,check=True)
    assert hashlib.sha256(parent.read_bytes()).hexdigest()=='75a8eef00c47046cdfae9a477ca3baaa20e702c445816e9be6d70d8a8d8b7429'
    # Keep generic native reads unchanged. The E2 monomorph refuses only
    # unsupported shapes at the independent read itself.
    parser=out/'parser.rs'
    assert hashlib.sha256(parser.read_bytes()).hexdigest()=='b3f9c1fd7045dd2bfa98e3a587ef5d11088487605f6275cd8eed5583d85d827c'
    subprocess.run(['patch','--batch','--forward','--fuzz=0','-s','-p1','-i',str(H/'native-lookup-profile.patch')],cwd=out,check=True)
    assert hashlib.sha256(parser.read_bytes()).hexdigest()=='cc8fa7444cee425ec1150bc1e8a98bee666dcab44472243cd05659959cc6df00'
    # Native I30 open/bitmap decode into their one existing run buffer.
    subprocess.run(['patch','--batch','--forward','--fuzz=0','-s','-p1','-i',str(H/'native-run-buffer.patch')],cwd=out,check=True)
    assert hashlib.sha256(parser.read_bytes()).hexdigest()=='40e602b4efee320994dcdbecff3337bc100fc0a8920996a2518abe8f624968a9'
    # Explicit bounded cursor replaces recursive native I30 traversal.
    subprocess.run(['patch','--batch','--forward','--fuzz=0','-s','-p1','-i',str(H/'native-index-cursor.patch')],cwd=out,check=True)
    assert hashlib.sha256(parser.read_bytes()).hexdigest()=='2449423ce2317f45c719df39c9700bce3fba50293bced6dacabee5548652ec47'
    parser.write_text(parser.read_text()+'\n#[cfg(any(st2_host,st2_snapshot))] mod st2_seed_input;\n')
    (out/'st2_seed_input.rs').write_text((H/'seed_input.rs').read_text())
    vfs=out/'vfs.c'
    text=vfs.read_text()
    include='#include "guest_swap_kernel.h"'
    assert text.count(include)==1
    vfs.write_text(text.replace(include,include+'\n#include "st2_verify_ro_kernel.h"'))
    (out/'st2_verify_ro_kernel.h').write_text((H/'verify-ro-kernel.h').read_text())
    return out
if __name__=='__main__':
    q=argparse.ArgumentParser();q.add_argument('--out',type=Path,required=True);a=q.parse_args();stage(a.out)
