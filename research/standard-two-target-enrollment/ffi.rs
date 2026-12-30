// SPDX-License-Identifier: GPL-2.0-only
//! Enrolled two-target research adapter; only native read/qualification and
//! unique private expected owner/borrow lifecycle. NO write or ACK export.
#![allow(unreachable_pub)]
use core::{ffi::c_void,mem::{size_of,align_of,MaybeUninit},ptr,slice};
use super::direct_native::{self as d,authority::*,parent::{Binding,Block,CandidateSlots},capture::{V2Owner,V2Action,StampWork,MetaDelta}};
extern "C"{
    fn rntfs_direct_locked_read(ctx:*mut c_void,off:u64,out:*mut u8,len:usize)->i32;
    fn rntfs_direct_sha(data:*const u8,len:usize,out:*mut u8);
    fn rntfs_st2_ro_context(ctx:*mut c_void)->i32;
    fn rntfs_st2_ro_compare(ctx:*mut c_void,off:u64,expected:*const u8,count:usize)->i32;
}
const ACTIVE:u64=0x5354324f574e4552;
const RELEASED:u64=0x53543252454c5344;
const MAX_INPUT:usize=32*1024*1024;
#[repr(C)]
#[derive(Clone,Copy)]
pub struct Bytes{pub p:*const u8,pub n:usize}
#[repr(C)]
#[derive(Clone,Copy)]
pub struct BlockDesc{pub lcn:u64,pub data:Bytes}
#[repr(C)]
#[derive(Clone,Copy)]
pub struct Blocks{pub p:*const BlockDesc,pub n:usize}
#[repr(C)]
pub struct Input{
    pub ids:[u64;18],pub raw:Bytes,pub fields:[Bytes;8],pub index:[Blocks;3],
    pub lcns:*const u64,pub count:usize,pub wire:Bytes,pub pin_seed:[u8;32],pub pin_en:[u8;32],
}
#[derive(Clone,Copy)]
#[repr(C)]
pub struct MutBytes{pub p:*mut u8,pub n:usize}
struct BindWs{
    nodes:[[MaybeUninit<Block<'static>>;128];3],spans:[Span;V2_NSPAN],
    scratch:[u8;1024],seen:[u8;4096],authority:Workspace,origins:[Origin;3]
}
struct Slot{magic:u64,borrow:u64,token:u64,live:*mut u8,n:usize,protect:*const Protected,parser:*const c_void,value:MaybeUninit<V2Owner<'static,'static>>}
#[repr(C)]
pub struct View{pub pair:*const MetaDelta,pub before:[*const u8;2],pub token:u64}
#[repr(C)]
#[derive(Clone,Copy)]
pub struct InitReport{pub validated:u64,pub groups:u64,pub allocated:u64,pub target:[u64;2],pub parent:[u64;2],pub leaf:[u64;2]}
fn err(e:d::Error)->i32{match e{d::Error::Unsupported=>-95,d::Error::Identity=>-129,_=>-117}}
fn range(p:*const u8,n:usize,align:usize)->Option<(usize,usize)>{
    let a=p as usize;if a==0||a%align!=0||n==0||n>isize::MAX as usize{return None}
    Some((a,a.checked_add(n)?))
}
fn overlaps(a:(usize,usize),b:(usize,usize))->bool{a.0<b.1&&b.0<a.1}
fn good(p:*const u8,n:usize,align:usize,mutables:&[(usize,usize)])->bool{
    range(p,n,align).is_some_and(|r|!mutables.iter().any(|&m|overlaps(m,r)))
}
fn mrange(b:&MutBytes,exact:usize,align:usize)->Option<(usize,usize)>{
    if b.n!=exact{return None}range(b.p,b.n,align)
}
unsafe fn raw(b:Bytes)->&'static[u8]{unsafe{slice::from_raw_parts(b.p,b.n)}}
fn layout(ids:&[u64;18])->Option<V2Layout>{
    if ids[6]!=V2_DATA||ids[7]!=V2_RESERVE{return None}
    let b=|i:usize|Some(Binding{file:ids[i].try_into().ok()?,file_seq:ids[i+1].try_into().ok()?,parent:ids[i+2].try_into().ok()?,parent_seq:ids[i+3].try_into().ok()?,volume_clusters:ids[i+4]});
    Some(V2Layout{version:ids[0],root_seq:ids[1].try_into().ok()?,reserve:ids[2].try_into().ok()?,reserve_seq:ids[3].try_into().ok()?,
        control:ids[4].try_into().ok()?,control_seq:ids[5].try_into().ok()?,target:[b(8)?,b(13)?]})
}
struct ShaMatch<'a>{bytes:&'a[u8],at:usize}
impl TrustedSha256 for ShaMatch<'_>{
    fn update(&mut self,chunk:&[u8])->d::Result<()>{
        let at=self.at.checked_add(chunk.len()).ok_or(d::Error::Shape)?;
        if self.bytes.get(self.at..at)!=Some(chunk){return Err(d::Error::Identity)}
        self.at=at;Ok(())
    }
    fn finish(self)->d::Result<[u8;32]>{
        if self.at!=self.bytes.len(){return Err(d::Error::Shape)}
        Ok(hash(self.bytes))
    }
}
fn hash(b:&[u8])->[u8;32]{let mut h=[0;32];unsafe{rntfs_direct_sha(b.as_ptr(),b.len(),h.as_mut_ptr())};h}
#[cfg(not(st2_snapshot))]
#[no_mangle] pub extern "C" fn rntfs_st2_slot_size()->usize{size_of::<Slot>()}
#[cfg(not(st2_snapshot))]
#[no_mangle] pub extern "C" fn rntfs_st2_stamp_size()->usize{size_of::<StampWork>()}
#[cfg(not(st2_snapshot))]
#[no_mangle] pub extern "C" fn rntfs_st2_shadow_size()->usize{size_of::<CandidateSlots>()}
unsafe fn lookup_control(ctx:*mut c_void,parser:*const c_void,l:V2Layout,up:&[u8],
    dir:*mut u8,file:*mut u8,work:*mut u8,wn:usize,en:&mut[u8])->d::Result<()>{
    // Independently read the actual native UpCase before native root lookup.
    let mut ui=MaybeUninit::<super::FileInfo>::uninit();
    if unsafe{super::rntfs_info(ctx,parser,10,dir,4096,ui.as_mut_ptr())}!=0{return Err(d::Error::Identity)}
    let ui=unsafe{ui.assume_init()};
    if ui.directory!=0||ui.size!=131072||up.len()!=131072{return Err(d::Error::Identity)}
    for (i,b) in up.chunks(4096).enumerate(){
        if unsafe{super::rntfs_file_read(ctx,parser,10,ui.sequence,(i*4096)as u64,dir,b.len(),file,4096)}!=b.len()as i32||
            unsafe{slice::from_raw_parts(dir,b.len())}!=b{return Err(d::Error::Changed)}
    }
    let mut root=MaybeUninit::<super::FileInfo>::uninit();
    let rc=unsafe{super::rntfs_info(ctx,parser,5,dir,4096,root.as_mut_ptr())};
    if rc!=0{return Err(d::Error::Identity)}
    let root=unsafe{root.assume_init()};
    if root.directory==0||root.sequence!=l.root_seq{return Err(d::Error::Identity)}
    let mut ino=0;let mut info=MaybeUninit::<super::FileInfo>::uninit();let name=b"lab-control.bin";
    let rc=unsafe{super::ffi_index_lookup::<true>(ctx,parser,5,root.sequence,up.as_ptr(),name.as_ptr(),name.len(),dir,file,work,wn,&mut ino,info.as_mut_ptr())};
    if rc!=1{return Err(d::Error::Identity)}
    let info=unsafe{info.assume_init()};
    #[cfg(st2_host)]
    {
        // The general C ABI resolves the same live control from the same
        // native reader independently. Compare all metadata, not just inode.
        let mut other_ino=0;let mut other=MaybeUninit::<super::FileInfo>::uninit();
        let rc=unsafe{super::rntfs_index_lookup(ctx,parser,5,root.sequence,up.as_ptr(),name.as_ptr(),
            name.len(),dir,file,work,wn,&mut other_ino,other.as_mut_ptr())};
        if rc!=1{return Err(d::Error::Identity)}
        let o=unsafe{other.assume_init()};
        if other_ino!=ino||(o.size,o.sequence,o.directory,o.reserved,o.nlink,o.times)!=
            (info.size,info.sequence,info.directory,info.reserved,info.nlink,info.times){return Err(d::Error::Changed)}
    }
    if ino!=u64::from(l.control)||info.sequence!=l.control_seq||info.directory!=0||info.nlink!=1||info.reserved[0]!=0||info.size!=(EN_PAGES*4096)as u64{return Err(d::Error::Identity)}
    for (i,b) in en.chunks_mut(4096).enumerate(){
        let rc=unsafe{super::rntfs_file_read(ctx,parser,ino,info.sequence,(EN_SLOT+i*4096)as u64,b.as_mut_ptr(),b.len(),file,4096)};
        if rc!=b.len()as i32{return Err(d::Error::Changed)}
    }Ok(())
}
const CAP:usize=420;
#[repr(C)]
struct Protected{n:usize,r:[(usize,usize);CAP]}
impl Protected{
    fn push(&mut self,r:(usize,usize))->Option<()>{if self.n>=CAP{return None}self.r[self.n]=r;self.n+=1;Some(())}
    fn check(&self,p:*const u8,n:usize,a:usize)->bool{good(p,n,a,&self.r[..self.n])}
}
#[repr(C)]
struct BindFull{work:BindWs,protect:Protected}
#[no_mangle] pub extern "C" fn rntfs_st2_bind_full_size()->usize{size_of::<BindFull>()}
fn req(b:bool,e:d::Error)->d::Result<()>{if b{Ok(())}else{Err(e)}}
// A fresh idle slot cannot be used by any other operation. Preserve that
// invariant while separating checked pointer setup, independent native
// resolution and authority publication into sequential call frames.
struct Prepared { snapshot: V2Snapshot<'static>, layout: V2Layout }
#[inline(never)]
unsafe fn preflight(ctx:*mut c_void,parser:*const c_void,input:*const Input,slot:MutBytes,bind:MutBytes,stamp:MutBytes,
    live:MutBytes,dir:MutBytes,file:MutBytes,index:MutBytes,en:MutBytes,report:*mut InitReport)->d::Result<Prepared>{
    let invalid=d::Error::Shape;
    req(!ctx.is_null()&&range(parser.cast(),super::rntfs_state_size(),align_of::<u64>()).is_some(),invalid)?;
    let sl=mrange(&slot,size_of::<Slot>(),align_of::<Slot>()).ok_or(invalid)?;
    let bw=mrange(&bind,size_of::<BindFull>(),align_of::<BindFull>()).ok_or(invalid)?;
    let st=mrange(&stamp,size_of::<StampWork>(),align_of::<StampWork>()).ok_or(invalid)?;
    let lv=range(live.p,live.n,1).ok_or(invalid)?;
    let dr=mrange(&dir,4096,1).ok_or(invalid)?;let fr=mrange(&file,4096,1).ok_or(invalid)?;
    let ix=mrange(&index,super::rntfs_index_workspace_size(),align_of::<u64>()).ok_or(invalid)?;
    let er=mrange(&en,EN_LEN,1).ok_or(invalid)?;
    let re=range(report.cast(),size_of::<InitReport>(),align_of::<InitReport>()).ok_or(invalid)?;
    let mutables=[sl,bw,st,lv,dr,fr,ix,er,re];
    for(i,&m)in mutables.iter().enumerate(){req(!mutables[..i].iter().any(|&r|overlaps(m,r)),invalid)?;}
    unsafe{prepare(parser,input,bind,&mutables,&[sl,bw,lv],Some(live.n),Some(slot.p.cast::<Slot>()))}
}

#[inline(never)]
unsafe fn prepare(parser:*const c_void,input:*const Input,bind:MutBytes,mutables:&[(usize,usize)],
    retained:&[(usize,usize)],live_len:Option<usize>,slot:Option<*const Slot>)->d::Result<Prepared>{
    let invalid=d::Error::Shape;
    req(good(input.cast(),size_of::<Input>(),align_of::<Input>(),mutables)&&
        good(parser.cast(),super::rntfs_state_size(),align_of::<u64>(),mutables),invalid)?;
    req(unsafe{super::rntfs_requires_ro(parser)}==0,invalid)?;
    let i=unsafe{&*input};
    // Only the old owner hand-off has a slot. The report-only operation
    // neither constructs nor makes an owner address available.
    if let Some(p)=slot {req(unsafe{ptr::addr_of!((*p).magic).read()}==0,d::Error::State)?;}
    req(i.count>0&&i.count<=V2_NGROUP&&i.wire.n==i.count*4096&&live_len.is_none_or(|n|n==i.wire.n)&&
        i.raw.n<=MAX_INPUT&&good(i.raw.p,i.raw.n,1,mutables)&&
        good(i.wire.p,i.wire.n,1,mutables)&&good(i.lcns.cast(),i.count*8,align_of::<u64>(),mutables),invalid)?;
    let bp=bind.p.cast::<BindFull>();let pro=unsafe{&mut *ptr::addr_of_mut!((*bp).protect)};
    // Protected is integers only and allocation is zeroed.
    pro.n=0;
    for &r in retained {pro.push(r).ok_or(invalid)?;}
    for r in [range(input.cast(),size_of::<Input>(),align_of::<Input>()).ok_or(invalid)?,
        range(i.raw.p,i.raw.n,1).ok_or(invalid)?,range(i.wire.p,i.wire.n,1).ok_or(invalid)?,
        range(i.lcns.cast(),i.count*8,align_of::<u64>()).ok_or(invalid)?,range(parser.cast(),super::rntfs_state_size(),align_of::<u64>()).ok_or(invalid)?] {pro.push(r).ok_or(invalid)?;}
    for b in i.fields{
        req(b.n<=MAX_INPUT&&good(b.p,b.n,1,mutables),invalid)?;
        pro.push(range(b.p,b.n,1).ok_or(invalid)?).ok_or(invalid)?;
    }
    for (j,b) in i.index.iter().enumerate(){
        req(b.n>0&&b.n<=128&&good(b.p.cast(),b.n*size_of::<BlockDesc>(),align_of::<BlockDesc>(),mutables),invalid)?;
        pro.push(range(b.p.cast(),b.n*size_of::<BlockDesc>(),align_of::<BlockDesc>()).ok_or(invalid)?).ok_or(invalid)?;
        let entries=unsafe{slice::from_raw_parts(b.p,b.n)};
        for(k,&x) in entries.iter().enumerate(){
            req(x.data.n==4096&&good(x.data.p,x.data.n,1,mutables),invalid)?;
            pro.push(range(x.data.p,x.data.n,1).ok_or(invalid)?).ok_or(invalid)?;
            let bytes=unsafe{raw(x.data)}.try_into().map_err(|_|invalid)?;
            unsafe{ptr::addr_of_mut!((*bp).work.nodes[j][k]).write(MaybeUninit::new(Block{lcn:x.lcn,bytes}));}
        }
    }
    let bytes=unsafe{raw(i.raw)};req(hash(bytes)==i.pin_seed,d::Error::Identity)?;
    let l=layout(&i.ids).ok_or(invalid)?;
    let fields=i.fields.map(|b|unsafe{raw(b)});
    let nodes=|j:usize|unsafe{slice::from_raw_parts(ptr::addr_of!((*bp).work.nodes[j]).cast::<Block<'static>>(),i.index[j].n)};
    let snapshot=V2Snapshot{base:Snapshot{boot:fields[0].try_into().map_err(|_|invalid)?,mft:fields[1],mft_bitmap:fields[2],
        volume_bitmap:fields[3],mirror:fields[4].try_into().map_err(|_|invalid)?,upcase:fields[5],logfile:fields[6],control:fields[7],index:nodes(0)},
        parent_index:[nodes(1),nodes(2)],wire:V2Wire{lcns:unsafe{slice::from_raw_parts(i.lcns,i.count)},bytes:unsafe{raw(i.wire)}}};
    // Re-emit every pointer-backed descriptor against the separately
    // pinned canonical seed BEFORE using the layout for native lookup.
    let mut pinned=ShaMatch{bytes,at:0};v2_seed_chunks(snapshot,l,|x|pinned.update(x))?;
    req(pinned.finish()?==i.pin_seed&&fields[5].len()==131072,invalid)?;
    Ok(Prepared{snapshot,layout:l})
}
#[inline(never)]
unsafe fn native_control(ctx:*mut c_void,parser:*const c_void,state:&Prepared,dir:&MutBytes,file:&MutBytes,
    index:&MutBytes,en:&MutBytes,pin:[u8;32])->d::Result<()> {
    let native=unsafe{slice::from_raw_parts_mut(en.p,en.n)};
    unsafe{lookup_control(ctx,parser,state.layout,state.snapshot.base.upcase,dir.p,file.p,index.p,index.n,native)}?;
    req(hash(native)==pin,d::Error::Identity)
}
#[inline(never)]
unsafe fn validate_authority(input:*const Input,bind:MutBytes,en:MutBytes,state:&Prepared)->d::Result<V2Validated<'static>>{
    let i=unsafe{&*input};let bp=bind.p.cast::<BindFull>();
    let snapshot=state.snapshot;let l=state.layout;
    let bytes=unsafe{raw(i.raw)};let native=unsafe{slice::from_raw_parts(en.p,en.n)};
    // Initialize off-stack scratch fields. No array-bearing BindFull local.
    let w=unsafe{ptr::addr_of_mut!((*bp).work)};
    unsafe{
        for j in 0..V2_NSPAN{ptr::addr_of_mut!((*w).spans[j]).write(Span::EMPTY);}
        ptr::addr_of_mut!((*w).authority).write(Workspace::EMPTY);
        // All Origin fields are integers. This storage is retained and
        // protected by BindFull until the unique owner is released.
        ptr::write_bytes(ptr::addr_of_mut!((*w).origins).cast::<Origin>(),0,3);
    }
    unsafe{validate_enrolled(snapshot,l,i.pin_seed,ShaMatch{bytes,at:0},native,i.pin_en,ShaMatch{bytes:native,at:0},
        &mut (*w).spans,&mut (*w).scratch,&mut (*w).seen,&mut (*w).authority,&mut (*w).origins)}
}

#[inline(never)]
unsafe fn finish_init(ctx:*mut c_void,parser:*const c_void,input:*const Input,slot:MutBytes,bind:MutBytes,stamp:MutBytes,
    live:MutBytes,en:MutBytes,report:*mut InitReport,state:&Prepared)->d::Result<()> {
    // All pointers below were checked by preflight under the caller's single
    // serialized init. Prepared is private and cannot be supplied by C.
    let i=unsafe{&*input};let bp=bind.p.cast::<BindFull>();let slotp=slot.p.cast::<Slot>();
    let pro=unsafe{ptr::addr_of!((*bp).protect)};
    let snapshot=state.snapshot;
    let validated=unsafe{validate_authority(input,bind,en,state)}?;
    let facts=validated.coords();
    unsafe{report.write(InitReport{validated:1,groups:i.count as u64,allocated:0,target:facts.map(|c|c.target),parent:facts.map(|c|c.parent),leaf:facts.map(|c|c.leaf)});}
    let r=validated.admit()?;let coords=r.coords();let allocated=r.allocated();
    // Only after verified actual native control and complete native owner
    // and physical-plan admission, capture actual initial current bytes.
    let cur=unsafe{slice::from_raw_parts_mut(live.p,live.n)};
    for(j,&lcn) in snapshot.wire.lcns.iter().enumerate(){
        if unsafe{rntfs_direct_locked_read(ctx,lcn*4096,cur[j*4096..].as_mut_ptr(),4096)}!=0{return Err(d::Error::Changed)}
    }
    let stamp_ptr=stamp.p.cast::<StampWork>();unsafe{stamp_ptr.write(StampWork::EMPTY);}
    unsafe{V2Owner::bind_at(ptr::addr_of_mut!((*slotp).value).cast::<V2Owner<'static,'static>>(),r,cur,&mut *stamp_ptr)}?;
    unsafe{
        ptr::addr_of_mut!((*slotp).live).write(live.p);ptr::addr_of_mut!((*slotp).n).write(live.n);
        ptr::addr_of_mut!((*slotp).borrow).write(0);ptr::addr_of_mut!((*slotp).token).write(0);
        ptr::addr_of_mut!((*slotp).protect).write(pro);ptr::addr_of_mut!((*slotp).parser).write(parser);
        ptr::addr_of_mut!((*slotp).magic).write(ACTIVE);
        report.write(InitReport{validated:1,groups:i.count as u64,allocated,target:coords.map(|c|c.target),parent:coords.map(|c|c.parent),leaf:coords.map(|c|c.leaf)});
    }Ok(())
}
#[cfg(not(st2_snapshot))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_st2_init(ctx:*mut c_void,parser:*const c_void,input:*const Input,slot:MutBytes,bind:MutBytes,stamp:MutBytes,
    live:MutBytes,dir:MutBytes,file:MutBytes,index:MutBytes,en:MutBytes,report:*mut InitReport)->i32{
    let state=match unsafe{preflight(ctx,parser,input,slot,bind,stamp,live,dir,file,index,en,report)}{
        Ok(v)=>v,Err(e)=>return err(e)
    };
    if let Err(e)=unsafe{native_control(ctx,parser,&state,&dir,&file,&index,&en,(*input).pin_en)}{return err(e)}
    match unsafe{finish_init(ctx,parser,input,slot,bind,stamp,live,en,report,&state)}{Ok(())=>0,Err(e)=>err(e)}
}
/// Report-only operation. No slot, owner, stamp, live transfer, token or
/// writable callback. Does not publish partial results; C consumes the
/// report only after return 0. C owns all ranges and keeps the read-only
/// mount and its exclusive serialization live throughout the call.
#[no_mangle]
pub unsafe extern "C" fn rntfs_st2_verify_ro(ctx:*mut c_void,parser:*const c_void,input:*const Input,
    bind:MutBytes,dir:MutBytes,file:MutBytes,index:MutBytes,en:MutBytes,report:*mut InitReport)->i32{
    let state=match unsafe{prepare_ro(ctx,parser,input,bind,dir,file,index,en,report)}{
        Ok(v)=>v,Err(e)=>return err(e)
    };
    if let Err(e)=unsafe{native_control(ctx,parser,&state,&dir,&file,&index,&en,(*input).pin_en)}{return err(e)}
    match unsafe{finish_ro(ctx,input,bind,en,report,&state)}{Ok(())=>0,Err(e)=>err(e)}
}
#[inline(never)]
unsafe fn prepare_ro(ctx:*mut c_void,parser:*const c_void,input:*const Input,
    bind:MutBytes,dir:MutBytes,file:MutBytes,index:MutBytes,en:MutBytes,report:*mut InitReport)->d::Result<Prepared>{
    let invalid=d::Error::Shape;
    req(!ctx.is_null()&&unsafe{rntfs_st2_ro_context(ctx)}==1,invalid)?;
    let bw=mrange(&bind,size_of::<BindFull>(),align_of::<BindFull>()).ok_or(invalid)?;
    let dr=mrange(&dir,4096,1).ok_or(invalid)?;let fr=mrange(&file,4096,1).ok_or(invalid)?;
    let ix=mrange(&index,super::rntfs_index_workspace_size(),align_of::<u64>()).ok_or(invalid)?;
    let er=mrange(&en,EN_LEN,1).ok_or(invalid)?;
    let re=range(report.cast(),size_of::<InitReport>(),align_of::<InitReport>()).ok_or(invalid)?;
    let mutables=[bw,dr,fr,ix,er,re];
    for(i,&m)in mutables.iter().enumerate(){req(!mutables[..i].iter().any(|&r|overlaps(m,r)),invalid)?;}
    unsafe{prepare(parser,input,bind,&mutables,&[bw],None,None)}
}
#[inline(never)]
unsafe fn finish_ro(ctx:*mut c_void,input:*const Input,bind:MutBytes,en:MutBytes,
    report:*mut InitReport,state:&Prepared)->d::Result<()>{
    let validated=unsafe{validate_authority(input,bind,en,state)}?;
    let coords=validated.coords();
    // Check exactly the same physical role exclusions, but extract only
    // the scalar count. Never call admit() or construct an owner.
    let allocated=validated.checked_count()?;
    for(&lcn,expected)in state.snapshot.wire.lcns.iter().zip(state.snapshot.wire.bytes.chunks_exact(4096)){
        req(unsafe{rntfs_st2_ro_compare(ctx,lcn*4096,expected.as_ptr(),4096)}==1,d::Error::Changed)?;
    }
    req(unsafe{rntfs_st2_ro_context(ctx)}==1,d::Error::Changed)?;
    unsafe{report.write(InitReport{validated:1,groups:state.snapshot.wire.lcns.len() as u64,allocated,
        target:coords.map(|c|c.target),parent:coords.map(|c|c.parent),leaf:coords.map(|c|c.leaf)});}
    Ok(())
}
unsafe fn slot_ptr(p:*mut c_void,n:usize)->d::Result<*mut Slot>{
    req(n==size_of::<Slot>()&&range(p.cast(),n,align_of::<Slot>()).is_some(),d::Error::Shape)?;
    let s=p.cast::<Slot>();req(unsafe{ptr::addr_of!((*s).magic).read()}==ACTIVE,d::Error::State)?;Ok(s)
}
unsafe fn get<'a>(p:*mut c_void,n:usize)->d::Result<&'a mut Slot>{
    let s=unsafe{slot_ptr(p,n)}?;
    // Do not create a mutable reference to the owner while C may hold any
    // raw const pair/expected view, even on a refusal path.
    req(unsafe{ptr::addr_of!((*s).borrow).read()}==0,d::Error::State)?;
    Ok(unsafe{&mut *s})
}
fn protected(s:&Slot,p:*const u8,n:usize,a:usize)->d::Result<()>{
    req(unsafe{&*s.protect}.check(p,n,a),d::Error::Shape)
}
#[cfg(not(st2_snapshot))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_st2_origin(p:*mut c_void,n:usize,t:usize,out:*mut Origin)->i32{
    let f=(||->d::Result<()>{let s=unsafe{get(p,n)}?;
        req(s.borrow==0,d::Error::State)?;protected(s,out.cast(),size_of::<Origin>(),align_of::<Origin>())?;
        let o=unsafe{s.value.assume_init_ref()}.origin(t)?;
        unsafe{out.write(*o)};Ok(())})();
    f.map(|_|0).unwrap_or_else(err)
}
#[cfg(not(st2_snapshot))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_st2_map(p:*mut c_void,n:usize,t:usize,parser:*const c_void,cached:*const c_void,cache_len:usize,
    ino:u64,seq:u16,off:u64,physical:*mut u64,remaining:*mut u64)->i32{
    let f=(||->d::Result<()>{let s=unsafe{get(p,n)}?;
        req(s.borrow==0&&off%4096==0&&parser==s.parser&&cache_len==super::rntfs_lab_file_state_size()&&
            range(cached.cast(),cache_len,8).is_some(),d::Error::State)?;
        protected(s,physical.cast(),8,8)?;protected(s,remaining.cast(),8,8)?;
        let a=range(physical.cast(),8,8).unwrap();let b=range(remaining.cast(),8,8).unwrap();let c=range(cached.cast(),cache_len,8).unwrap();
        req(!overlaps(a,b)&&!overlaps(a,c)&&!overlaps(b,c),d::Error::Shape)?;
        let o=unsafe{s.value.assume_init_ref()}.origin(t)?;
        req(ino==u64::from(o.id)&&seq==o.seq,d::Error::Identity)?;
        let (l,r)=o.piece(off/4096)?;let mut disk=0;let mut left=0;
        let rc=unsafe{super::rntfs_lab_cached_alloc_piece(parser,cached,off,o.bytes,&mut disk,&mut left)};
        req(rc==1&&disk==l*4096&&left==r*4096,d::Error::Changed)?;
        unsafe{physical.write(disk);remaining.write(left);}Ok(())})();
    f.map(|_|0).unwrap_or_else(err)
}
fn action(phase:u32,target:usize,rank:u64,ticks:u64)->d::Result<V2Action>{
    match phase{
        0 if target==2&&rank==0&&ticks==0=>Ok(V2Action::SetDirty),
        1 if target<2&&rank>0&&ticks>0=>Ok(V2Action::Times{target,rank,times:d::Times{mtime:ticks,ctime:ticks}}),
        2 if target==2&&rank==0&&ticks==0=>Ok(V2Action::ClearDirty),
        _=>Err(d::Error::Shape)
    }
}
#[cfg(not(st2_snapshot))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_st2_offer(p:*mut c_void,n:usize,target:usize,rank:u64,ticks:u64)->i32{
    let f=(||->d::Result<()>{let s=unsafe{get(p,n)}?;
        req(s.borrow==0&&s.token==0,d::Error::State)?;
        unsafe{s.value.assume_init_mut()}.offer(target,rank,d::Times{mtime:ticks,ctime:ticks})})();
    f.map(|_|0).unwrap_or_else(err)
}
#[cfg(not(st2_snapshot))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_st2_prepare(p:*mut c_void,n:usize,phase:u32,target:usize,rank:u64,ticks:u64,
    observed:Bytes,stamp:MutBytes,shadow:MutBytes,token:*mut u64)->i32{
    let f=(||->d::Result<()>{let s=unsafe{get(p,n)}?;
        req(s.borrow==0&&s.token==0&&observed.n==s.n&&stamp.n==size_of::<StampWork>()&&shadow.n==size_of::<CandidateSlots>(),d::Error::State)?;
        let mut r=[(observed.p,observed.n,1),(stamp.p.cast_const(),stamp.n,align_of::<StampWork>()),
            (shadow.p.cast_const(),shadow.n,align_of::<CandidateSlots>()),(token.cast::<u8>().cast_const(),8,8)];
        let mut ranges=[(0usize,0usize);4];
        for(i,(ptr,n,a))in r.iter_mut().enumerate(){protected(s,*ptr,*n,*a)?;
            ranges[i]=range(*ptr,*n,*a).ok_or(d::Error::Shape)?;
            req(!ranges[..i].iter().any(|&v|overlaps(v,ranges[i])),d::Error::Shape)?;}
        let st=stamp.p.cast::<StampWork>();let sh=shadow.p.cast::<CandidateSlots>();
        unsafe{st.write(StampWork::EMPTY);sh.write(CandidateSlots::EMPTY);}
        let t=unsafe{s.value.assume_init_mut()}.prepare(action(phase,target,rank,ticks)?,unsafe{raw(observed)},unsafe{&mut*st},unsafe{&mut*sh})?;
        s.token=t;unsafe{token.write(t)};Ok(())})();
    f.map(|_|0).unwrap_or_else(err)
}
#[cfg(not(st2_snapshot))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_st2_borrow(p:*mut c_void,n:usize,token:u64,out:*mut View)->i32{
    let f=(||->d::Result<()>{let s=unsafe{get(p,n)}?;
        req(token!=0&&s.token==token&&s.borrow==0,d::Error::State)?;
        protected(s,out.cast(),size_of::<View>(),align_of::<View>())?;
        let (pair,before,t)=unsafe{s.value.assume_init_ref()}.pending()?;
        req(t==token,d::Error::State)?;
        unsafe{out.write(View{pair:pair.as_ptr(),before:before.map(|b|b.as_ptr()),token});}
        s.borrow=token;Ok(())})();
    f.map(|_|0).unwrap_or_else(err)
}
/// No published-ACK ABI. Abandon a const view under the same serializer.
#[cfg(not(st2_snapshot))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_st2_abandon(p:*mut c_void,n:usize,token:u64)->i32{
    let f=(||->d::Result<()>{let q=unsafe{slot_ptr(p,n)}?;
        let t=unsafe{ptr::addr_of!((*q).token).read()};let b=unsafe{ptr::addr_of!((*q).borrow).read()};
        req(token!=0&&t==token&&(b==0||b==token),d::Error::State)?;
        // C must first destroy every borrowed raw pointer under the lock.
        unsafe{ptr::addr_of_mut!((*q).borrow).write(0);}
        let s=unsafe{get(p,n)}?;s.token=0;unsafe{s.value.assume_init_mut()}.poison();Ok(())})();
    f.map(|_|0).unwrap_or_else(err)
}
#[cfg(not(st2_snapshot))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_st2_release(p:*mut c_void,n:usize)->*mut u8{
    let Ok(s)=(unsafe{get(p,n)})else{return ptr::null_mut()};
    if s.borrow!=0||s.token!=0{return ptr::null_mut()}
    unsafe{s.value.assume_init_mut()}.poison();
    let live=s.live;unsafe{s.value.assume_init_drop()};
    s.live=ptr::null_mut();s.n=0;s.protect=ptr::null();s.parser=ptr::null();s.magic=RELEASED;
    live
}
// Exists only in the explicitly compiled host proof, never the staged
// kernel ABI. Model observation is not an actual checked device receipt.
#[cfg(st2_host)]
pub unsafe fn publish_host(p:*mut c_void,n:usize,phase:u32,target:usize,rank:u64,ticks:u64,token:u64,observed:Bytes)->i32{
    let f=(||->d::Result<()>{let q=unsafe{slot_ptr(p,n)}?;
        req(unsafe{ptr::addr_of!((*q).token).read()==token&&ptr::addr_of!((*q).borrow).read()==token}&&token!=0,d::Error::State)?;
        // The host consumer explicitly drops all borrow views first.
        unsafe{ptr::addr_of_mut!((*q).borrow).write(0);}
        let s=unsafe{get(p,n)}?;req(observed.n==s.n,d::Error::State)?;
        protected(s,observed.p,observed.n,1)?;s.token=0;
        unsafe{s.value.assume_init_mut()}.publish_model(action(phase,target,rank,ticks)?,token,unsafe{raw(observed)})
    })();f.map(|_|0).unwrap_or_else(err)
}

#[cfg(not(st2_snapshot))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_st2_workspace_ok(p:*mut c_void,n:usize,buf:*const u8,len:usize,alignment:usize)->i32{
    let f=(||->d::Result<()>{let s=unsafe{get(p,n)}?;req(alignment.is_power_of_two(),d::Error::Shape)?;protected(s,buf,len,alignment)})();
    f.map(|_|0).unwrap_or_else(err)
}
