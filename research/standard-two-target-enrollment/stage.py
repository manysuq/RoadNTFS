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
    sub('guard:[u64;2],loc:[parent::SelectedLocator;2],allocated:u64','guard:[u64;2],loc:[parent::SelectedLocator;2],allocated:u64,\n    origins:[Origin;3],control_at:u64,control_group:u64')
    sub('pub fn allocated(&self)->u64{self.allocated}', '''pub fn allocated(&self)->u64{self.allocated}
    pub fn origin(&self,t:usize)->Result<&Origin>{self.origins.get(t).ok_or(Error::Identity)}''')
    sub('pub fn validate_v2<','fn validate_v2<')
    sub('    Ok(V2Validated{proposal:V2Registered{seed:s,layout:l,coords:[a,b],guard,loc:[la,lb],allocated},shared:[root,reserve,control]})',
        '''    for t in l.target {plain_origin(s.base,t.file,t.file_seq,V2_DATA,scratch)?;}
    plain_origin(s.base,l.reserve,l.reserve_seq,V2_RESERVE,scratch)?;
    plain_origin(s.base,l.control,l.control_seq,(38*GROUP)as u64,scratch)?;
    let origins=[origin_from(p,l.target[0].file,l.target[0].file_seq,V2_DATA,a.target)?,
        origin_from(p,l.target[1].file,l.target[1].file_seq,V2_DATA,b.target)?,
        origin_from(p,l.reserve,l.reserve_seq,V2_RESERVE,reserve)?];
    let control_at=v2_map(p,l.control,DATA,Name::Unnamed,0)?;
    for vcn in 0..38{require(v2_map(p,l.control,DATA,Name::Unnamed,vcn)?==control_at+vcn,Error::Identity)?;}
    Ok(V2Validated{proposal:V2Registered{seed:s,layout:l,coords:[a,b],guard,loc:[la,lb],allocated,origins,control_at,control_group:control},shared:[root,reserve,control]})''')
    # No public entry that authorizes a grant before exact native enrollment checks.
    a=s.index("pub fn register_v2<'a,H:")
    s=s[:a]+'\n'+(H/'enrollment.rs').read_text();p.write_text(s)
    p=out/'direct_native/capture.rs';s=p.read_text()
    # Split off-stack init without copying pending page arrays on kernel stack.
    a='''        let s=registered.snapshot();require(live==s.wire.bytes,Error::Changed)?;'''
    assert s.count(a)==1
    s=s.replace(a,'''        let (targets,guard)=Self::proofs(&registered,live,w)?;
        Ok(Self{registered,live,targets,guard,book:LeaseBook::EMPTY,
            pair:core::array::from_fn(|_|MetaDelta{physical:0,offset:0,after:[0;GROUP]}),active:None,requested:None,offered:[None;2],closed:false})
    }
    fn proofs(registered:&V2Registered<'a>,live:&[u8],w:&mut StampWork)->Result<([TargetProofV2;2],GuardProofV2)>{
        let s=registered.snapshot();require(live==s.wire.bytes,Error::Changed)?;''')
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
    p.write_text(s)
    p=out/'parser.rs';assert hashlib.sha256(p.read_bytes()).hexdigest()=='1d14bd4f409e0c599678a060c4ee84a93c67eaa6540a60f46d8deee081f37823'
    p.write_text(p.read_text()+'\nmod v2_enrolled_ffi;\n')
    (out/'v2_enrolled_ffi.rs').write_text((H/'ffi.rs').read_text())
    (out/'standard_v2_adapter.c').write_text((H/'adapter.c').read_text())
    (out/'st2_ffi.h').write_text((H/'st2_ffi.h').read_text())
    p=out/'Makefile';s=p.read_text();assert s.count('rust_ntfs-y := vfs.o parser.o')==1
    p.write_text(s.replace('rust_ntfs-y := vfs.o parser.o','rust_ntfs-y := vfs.o parser.o standard_v2_adapter.o'))
    return out
if __name__=='__main__':
    q=argparse.ArgumentParser();q.add_argument('--out',type=Path,required=True);a=q.parse_args();stage(a.out)
