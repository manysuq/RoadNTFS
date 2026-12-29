// SPDX-License-Identifier: GPL-2.0-only
//! C ABI for the isolated native capture gate. No references escape this call.
#![allow(unreachable_pub)]
use core::{ffi::c_void,mem::{size_of,align_of},slice};
use super::direct_native::{self as d,authority::{Layout,TrustedSha256},capture::{self,Workspace,ReadExact},parent::Binding};
extern "C"{
    fn rntfs_direct_locked_read(ctx:*mut c_void,off:u64,out:*mut u8,len:usize)->i32;
    fn rntfs_direct_sha(data:*const u8,len:usize,out:*mut u8);
}
struct Reader(*mut c_void);
impl ReadExact for Reader{
    fn read(&mut self,physical:u64,out:&mut[u8])->d::Result<()>{
        if unsafe{rntfs_direct_locked_read(self.0,physical,out.as_mut_ptr(),out.len())}==0{Ok(())}else{Err(d::Error::Changed)}
    }
}
// The canonical serialization emitted by the authority must be exactly the
// loaded external file. Hash its actual complete bytes with Linux SHA256;
// no caller-selected provider or digest-only shortcut.
struct KernelSha<'a>{bytes:&'a[u8],pos:usize}
impl TrustedSha256 for KernelSha<'_>{
    fn update(&mut self,chunk:&[u8])->d::Result<()>{
        let end=self.pos.checked_add(chunk.len()).ok_or(d::Error::Shape)?;
        if self.bytes.get(self.pos..end)!=Some(chunk){return Err(d::Error::Identity)}
        self.pos=end;Ok(())
    }
    fn finish(self)->d::Result<[u8;32]>{
        if self.pos!=self.bytes.len(){return Err(d::Error::Shape)}
        let mut digest=[0;32];
        unsafe{rntfs_direct_sha(self.bytes.as_ptr(),self.bytes.len(),digest.as_mut_ptr());}
        Ok(digest)
    }
}
#[no_mangle]
pub extern "C" fn rntfs_direct_workspace_size()->usize{size_of::<Workspace<'static>>()}
#[no_mangle]
pub unsafe extern "C" fn rntfs_direct_capture_verify(ctx:*mut c_void,seed:*const u8,expected:*const u8,
    len:usize,current:*mut u8,layout:*const u64,work:*mut c_void,work_len:usize,report:*mut u64)->i32{
    if ctx.is_null()||seed.is_null()||expected.is_null()||current.is_null()||
        layout.is_null()||work.is_null()||report.is_null()||len==0||len>capture::MAX_BUNDLE||
        work_len!=size_of::<Workspace<'static>>()||(work as usize)%align_of::<Workspace<'static>>()!=0{
        return -22;
    }
    // C owns nonoverlapping allocations: immutable seed, temporary current,
    // a 9-word immutable identity, aligned private workspace and 12-word
    // output, all exclusively accessible here for the synchronous call.
    let ids=unsafe{slice::from_raw_parts(layout,9)};
    let convert=||->Option<Layout>{Some(Layout{binding:Binding{file:ids[0].try_into().ok()?,
        file_seq:ids[1].try_into().ok()?,parent:ids[2].try_into().ok()?,
        parent_seq:ids[3].try_into().ok()?,volume_clusters:ids[4]},
        reserve:ids[5].try_into().ok()?,reserve_seq:ids[6].try_into().ok()?,
        control:ids[7].try_into().ok()?,control_seq:ids[8].try_into().ok()?})};
    let identity=match convert(){Some(x)=>x,None=>return -117};
    let bytes=unsafe{slice::from_raw_parts(seed,len)};
    let out=unsafe{slice::from_raw_parts_mut(current,len)};
    let digest=unsafe{*expected.cast::<[u8;32]>()};
    // At this boundary C passes freshly kvzalloc'ed storage. Construct the
    // actual Rust value in-place before borrowing it; no reference-bearing
    // Block is initialized until a checked snapshot prefix is constructed.
    let p=work.cast::<Workspace<'_>>();
    unsafe{p.write(Workspace::EMPTY);}
    let w=unsafe{&mut *p};
    let mut reader=Reader(ctx);
    match capture::capture(bytes,out,digest,identity,KernelSha{bytes,pos:0},&mut reader,w,false){
        Ok(x)=>{
            let s=unsafe{slice::from_raw_parts_mut(report,12)};
            s.copy_from_slice(&[x.records as u64,x.allocated_records as u64,x.nonresident_streams as u64,
                x.physical_runs as u64,x.sparse_runs as u64,x.protected_spans as u64,x.protected_clusters,
                x.alias_comparisons,x.parent.keys as u64,x.parent.pages as u64,x.parent.depth as u64,
                u64::from(x.parent.initial_exact)]);
            0
        },
        Err(d::Error::Unsupported)=>-95,
        Err(d::Error::Identity)=>-129,
        Err(_)=>-117,
    }
}

