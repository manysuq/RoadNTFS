// SPDX-License-Identifier: GPL-2.0-only
// Appended only to host build of the actual staged parser.
mod st2_host_main {
use super::*;
use super::v2_enrolled_ffi as e;
use super::direct_native::authority::{self as a,Origin};
use std::{fs,env,process::{Command,Stdio},io::Write,sync::atomic::{AtomicUsize,Ordering}};
static WRITES:AtomicUsize=AtomicUsize::new(0);
static RW_CAPTURES:AtomicUsize=AtomicUsize::new(0);
static RO_COMPARES:AtomicUsize=AtomicUsize::new(0);
static RO_ALLOWED:AtomicUsize=AtomicUsize::new(1);
// Host model only: context permission is explicitly controlled for the
// test. C on the kernel side checks the physical read-only mount/device.
#[no_mangle] extern "C" fn rntfs_st2_ro_context(ctx:*mut c_void)->i32{
    i32::from(!ctx.is_null()&&RO_ALLOWED.load(Ordering::SeqCst)==1)
}
#[no_mangle] unsafe extern "C" fn rntfs_st2_ro_compare(ctx:*mut c_void,off:u64,p:*const u8,n:usize)->i32{
    if rntfs_st2_ro_context(ctx)!=1||n!=4096{return -117}
    RO_COMPARES.fetch_add(1,Ordering::SeqCst);
    unsafe{rntfs_direct_observed_equal(ctx,off,p,n)}
}

#[no_mangle] unsafe extern "C" fn rntfs_read_disk(ctx:*mut c_void,off:u64,p:*mut u8,n:usize)->i32{
    let image=unsafe{&*ctx.cast::<Vec<u8>>()};let Some(b)=image.get(off as usize..(off as usize).saturating_add(n))else{return -5};
    unsafe{slice::from_raw_parts_mut(p,n)}.copy_from_slice(b);0
}
#[no_mangle] unsafe extern "C" fn rntfs_read_disk_bulk(ctx:*mut c_void,off:u64,p:*mut u8,n:usize)->i32{unsafe{rntfs_read_disk(ctx,off,p,n)}}
#[no_mangle] unsafe extern "C" fn rntfs_read_disk_window(ctx:*mut c_void,off:u64,p:*mut u8,n:usize,_w:usize)->i32{unsafe{rntfs_read_disk(ctx,off,p,n)}}
#[no_mangle] unsafe extern "C" fn rntfs_read_disk_blocks(ctx:*mut c_void,plan:*const u64,n:usize,p:*mut u8)->i32{
    for(i,&off)in unsafe{slice::from_raw_parts(plan,n)}.iter().enumerate(){if unsafe{rntfs_read_disk(ctx,off,p.add(i*4096),4096)}!=0{return -5}}0
}
fn denied()->i32{WRITES.fetch_add(1,Ordering::SeqCst);-95}
#[no_mangle] extern "C" fn rntfs_write_disk_blocks(_: *mut c_void,_:*const u64,_:usize,_:*const u8)->i32{denied()}
#[no_mangle] extern "C" fn rntfs_write_disk_run(_: *mut c_void,_:u64,_:*const u8,_:usize)->i32{denied()}
#[no_mangle] extern "C" fn rntfs_write_disk_raw(_: *mut c_void,_:u64,_:*const u8,_:usize)->i32{denied()}
#[no_mangle] extern "C" fn rntfs_flush_disk(_: *mut c_void)->i32{denied()}
#[no_mangle] extern "C" fn rntfs_readahead_disk(_: *mut c_void,_:u64,_:usize){}
struct Listing{limit:usize,rows:Vec<(u64,String)>}
#[no_mangle] unsafe extern "C" fn rntfs_emit_index(cb:*mut c_void,ino:u64,p:*const u8,n:usize,_kind:u8)->i32{
    let l=unsafe{&mut *cb.cast::<Listing>()};
    if l.rows.len()==l.limit{return 0}
    let name=std::str::from_utf8(unsafe{slice::from_raw_parts(p,n)}).unwrap();
    l.rows.push((ino,name.to_owned()));1
}
#[no_mangle] unsafe extern "C" fn rntfs_direct_locked_read(ctx:*mut c_void,off:u64,p:*mut u8,n:usize)->i32{RW_CAPTURES.fetch_add(1,Ordering::SeqCst);unsafe{rntfs_read_disk(ctx,off,p,n)}}
#[no_mangle] unsafe extern "C" fn rntfs_direct_sha(p:*const u8,n:usize,out:*mut u8){
    let mut child=Command::new("/usr/bin/sha256sum").stdin(Stdio::piped()).stdout(Stdio::piped()).spawn().unwrap();
    child.stdin.take().unwrap().write_all(unsafe{slice::from_raw_parts(p,n)}).unwrap();
    let x=child.wait_with_output().unwrap();assert!(x.status.success());
    unsafe{slice::from_raw_parts_mut(out,32)}.copy_from_slice(&hex(std::str::from_utf8(&x.stdout).unwrap().split_whitespace().next().unwrap()));
}
#[no_mangle] unsafe extern "C" fn rntfs_direct_observed_equal(ctx:*mut c_void,off:u64,expect:*const u8,n:usize)->i32{
    let img=unsafe{&*ctx.cast::<Vec<u8>>()};let Some(x)=img.get(off as usize..(off as usize).saturating_add(n))else{return -5};
    i32::from(x==unsafe{slice::from_raw_parts(expect,n)})
}
#[no_mangle] unsafe extern "C" fn rntfs_compare_native_block(ctx:*mut c_void,off:u64,p:*const u8,n:usize)->i32{unsafe{rntfs_direct_observed_equal(ctx,off,p,n)}}
#[no_mangle] unsafe extern "C" fn rntfs_compare_native_span(ctx:*mut c_void,off:u64,p:*const u8,n:usize)->i32{unsafe{rntfs_direct_observed_equal(ctx,off,p,n)}}
#[no_mangle] extern "C" fn rntfs_grouped_census(_: *mut c_void)->i32{-95}
#[no_mangle] unsafe extern "C" fn rntfs_standard_empty_log_span(ctx:*mut c_void,off:u64,pages:usize)->i32{
    let img=unsafe{&*ctx.cast::<Vec<u8>>()};i32::from(img.get(off as usize..off as usize+pages*4096).is_some_and(|b|b.iter().all(|&x|x==255)))
}
fn hex(s:&str)->[u8;32]{let mut b=[0;32];assert_eq!(s.len(),64);for(i,x)in b.iter_mut().enumerate(){*x=u8::from_str_radix(&s[i*2..i*2+2],16).unwrap();}b}
fn b(x:&[u8])->e::Bytes{e::Bytes{p:x.as_ptr(),n:x.len()}}
struct Mem{v:Vec<u64>,n:usize}
impl Mem{fn new(n:usize)->Self{Self{v:vec![0;(n+7)/8],n}}
    fn p(&mut self)->*mut c_void{self.v.as_mut_ptr().cast()}
    fn as_bytes(&self)->&[u8]{unsafe{slice::from_raw_parts(self.v.as_ptr().cast(),self.n)}}
    fn m(&mut self)->e::MutBytes{e::MutBytes{p:self.p().cast(),n:self.n}}
}
struct Cur<'a>{x:&'a[u8],i:usize}
impl<'a> Cur<'a>{
    fn take(&mut self,n:usize)->&'a[u8]{let a=self.i;self.i+=n;&self.x[a..self.i]}
    fn q(&mut self)->u64{u64::from_le_bytes(self.take(8).try_into().unwrap())}
    fn field(&mut self,i:u64)->&'a[u8]{assert_eq!(self.q(),i);let n=self.q()as usize;self.take(n)}
    fn indexes(&mut self,i:u64)->Vec<e::BlockDesc>{assert_eq!(self.q(),i);let n=self.q();(0..n).map(|_|e::BlockDesc{lcn:self.q(),data:b(self.field(i+1))}).collect()}
}
struct Data<'a>{ids:[u64;18],raw:&'a[u8],field:[e::Bytes;8],index:[Vec<e::BlockDesc>;3],lcns:Vec<u64>,wire:Vec<u8>}
impl<'a> Data<'a>{
    fn parse(raw:&'a[u8])->Self{
        let mut c=Cur{x:raw,i:0};assert_eq!(c.take(a::V2_DOMAIN.len()),a::V2_DOMAIN);
        let ids=core::array::from_fn(|_|c.q());let field=core::array::from_fn(|i|b(c.field(i as u64+1)));
        let index=[c.indexes(9),c.indexes(11),c.indexes(13)];
        assert_eq!(c.q(),15);let n=c.q();let mut lcns=vec![];let mut wire=vec![];
        for _ in 0..n{lcns.push(c.q());let x=c.field(16);assert_eq!(x.len(),4096);wire.extend_from_slice(x);}
        assert_eq!(c.i,raw.len());Self{ids,raw,field,index,lcns,wire}
    }
    fn input(&self,s:[u8;32],en:[u8;32])->e::Input{
        e::Input{ids:self.ids,raw:b(self.raw),fields:self.field,
            index:core::array::from_fn(|i|e::Blocks{p:self.index[i].as_ptr(),n:self.index[i].len()}),
            lcns:self.lcns.as_ptr(),count:self.lcns.len(),wire:b(&self.wire),pin_seed:s,pin_en:en}
    }
}
const EMPTY_REPORT:e::InitReport=e::InitReport{validated:0,groups:0,allocated:0,target:[0;2],parent:[0;2],leaf:[0;2]};
fn fields(r:&e::InitReport)->(u64,u64,u64,[u64;2],[u64;2],[u64;2]){
    (r.validated,r.groups,r.allocated,r.target,r.parent,r.leaf)
}
// Independent report-only caller. No owner, live capture or stamp buffers.
struct RoLab{bind:Mem,dir:Mem,file:Mem,index:Mem,en:Mem,report:e::InitReport}
impl RoLab{
    fn new()->Self{Self{bind:Mem::new(e::rntfs_st2_bind_full_size()),dir:Mem::new(4096),
        file:Mem::new(4096),index:Mem::new(rntfs_index_workspace_size()),en:Mem::new(a::EN_LEN),
        report:EMPTY_REPORT}}
    fn verify(&mut self,ctx:*mut c_void,p:*const c_void,input:&e::Input)->i32{
        let before=RW_CAPTURES.load(Ordering::SeqCst);
        let rc=unsafe{e::rntfs_st2_verify_ro(ctx,p,input,self.bind.m(),self.dir.m(),self.file.m(),
            self.index.m(),self.en.m(),&mut self.report)};
        assert_eq!(before,RW_CAPTURES.load(Ordering::SeqCst));
        if rc!=0{assert_eq!(fields(&self.report),fields(&EMPTY_REPORT));}
        rc
    }
}
struct Lab{slot:Mem,bind:Mem,stamp:Mem,live:Mem,dir:Mem,file:Mem,index:Mem,en:Mem,shadow:Mem,report:e::InitReport}
impl Lab{
    fn new(n:usize)->Self{Self{slot:Mem::new(e::rntfs_st2_slot_size()),bind:Mem::new(e::rntfs_st2_bind_full_size()),
        stamp:Mem::new(e::rntfs_st2_stamp_size()),live:Mem::new(n),dir:Mem::new(4096),file:Mem::new(4096),
        index:Mem::new(rntfs_index_workspace_size()),en:Mem::new(a::EN_LEN),shadow:Mem::new(e::rntfs_st2_shadow_size()),
        report:e::InitReport{validated:0,groups:0,allocated:0,target:[0;2],parent:[0;2],leaf:[0;2]}}}
    fn init(&mut self,ctx:*mut c_void,p:*const c_void,input:&e::Input)->i32{
        unsafe{e::rntfs_st2_init(ctx,p,input,self.slot.m(),self.bind.m(),self.stamp.m(),self.live.m(),
            self.dir.m(),self.file.m(),self.index.m(),self.en.m(),&mut self.report)}
    }
    fn origin(&mut self,t:usize)->Origin{
        let mut o=MaybeUninit::uninit();assert_eq!(unsafe{e::rntfs_st2_origin(self.slot.p(),self.slot.n,t,o.as_mut_ptr())},0);
        unsafe{o.assume_init()}
    }
    fn release(&mut self)->*mut u8{unsafe{e::rntfs_st2_release(self.slot.p(),self.slot.n)}}
}
use core::mem::MaybeUninit;
#[repr(C)]#[derive(Debug,Default)]struct Stamp{rank:u64,ticks:u64}
extern "C"{
    fn st2_adapter_size()->usize;
    fn st2_stamps_size()->usize;
    fn st2_adapter_init(a:*mut c_void,owner:*mut c_void,n:usize,parser:*const c_void,m0:*mut c_void,m1:*mut c_void)->i32;
    fn st2_pin(a:*mut c_void,t:usize,pin:*const c_void,cached:*const c_void,len:usize,ino:u64,seq:u16,size:u64)->i32;
    fn st2_mark(a:*mut c_void,t:usize,pin:*const c_void,ticks:u64,first:u32,count:u32)->i32;
    fn st2_plan(a:*mut c_void,t:usize,pin:*const c_void,pages:*const u32,n:usize,physical:*mut u64,batch:*mut Stamp)->i32;
    fn st2_retire_model(a:*mut c_void,t:usize,pages:*const u32,n:usize,rank:u64)->i32;
    fn rntfs_native_origin_size()->usize;
    fn rntfs_native_origin_derive(state:*const c_void,target:u64,ts:u16,reserve:u64,rs:u16,plan:*const u64,n:usize,base:*const u8,tmp:*mut u8,out:*mut c_void)->i32;
}
fn cache(ctx:*mut c_void,parser:*const c_void,origin:&Origin)->Mem{
    let mut m=Mem::new(rntfs_lab_file_state_size());let mut scratch=[0u8;4096];let mut resident=[0u8;4096];
    assert_eq!(unsafe{rntfs_cache_file(ctx,parser,u64::from(origin.id),origin.seq,scratch.as_mut_ptr(),m.p(),m.n,resident.as_mut_ptr())},0);
    m
}
fn native_origin_check(p:*const c_void,d:&Data<'_>,o:&[Origin;3]){
    for t in 0..2{
        let mut plan=[o[t].group,o[2].group];plan.sort_unstable();let mut base=vec![];
        for l in plan{let j=d.lcns.binary_search(&l).unwrap();base.extend_from_slice(&d.wire[j*4096..(j+1)*4096]);}
        let plan=plan.map(|l|l*4096);let mut m=Mem::new(unsafe{rntfs_native_origin_size()});let mut tmp=[0u8;4096];
        assert_eq!(unsafe{rntfs_native_origin_derive(p,u64::from(o[t].id),o[t].seq,u64::from(o[2].id),o[2].seq,plan.as_ptr(),2,base.as_ptr(),tmp.as_mut_ptr(),m.p())},0);
        for(i,x)in [&o[t],&o[2]].into_iter().enumerate(){
            assert_eq!(m.v[i],x.bytes);assert_eq!(m.v[2+i],x.bytes/4096);assert_eq!(m.v[4+i],x.count as u64);
            for j in 0..x.count{let at=6+(i*32+j)*3;let r=x.runs[j];assert_eq!(&m.v[at..at+3],&[r.vcn,r.lcn,r.pages]);}
        }
    }
}
fn epoch(l:&mut Lab,phase:u32,target:usize,rank:u64,ticks:u64,observed:&[u8],expected:&[u8])->Vec<u8>{
    if phase==1{assert_eq!(unsafe{e::rntfs_st2_offer(l.slot.p(),l.slot.n,target,rank,ticks)},0);}
    let mut token=0;
    assert_eq!(unsafe{e::rntfs_st2_prepare(l.slot.p(),l.slot.n,phase,target,rank,ticks,b(observed),l.stamp.m(),l.shadow.m(),&mut token)},0);
    let mut view=MaybeUninit::uninit();
    assert_eq!(unsafe{e::rntfs_st2_borrow(l.slot.p(),l.slot.n,token,view.as_mut_ptr())},0);
    let view=unsafe{view.assume_init()};assert_eq!(view.token,token);
    let mut out=MaybeUninit::<e::View>::uninit();
    assert!(l.release().is_null());
    assert_ne!(unsafe{e::rntfs_st2_borrow(l.slot.p(),l.slot.n,token,out.as_mut_ptr())},0);
    let mut next=observed.to_vec();
    for(i,x)in unsafe{slice::from_raw_parts(view.pair,2)}.iter().enumerate(){
        let off=x.offset as usize;
        assert_eq!(&observed[off..off+4096],unsafe{slice::from_raw_parts(view.before[i],4096)});
        next[off..off+4096].copy_from_slice(&x.after);
    }
    assert_eq!(next,expected);
    drop(view); // no retained const pointer across host publication
    assert_eq!(unsafe{e::publish_host(l.slot.p(),l.slot.n,phase,target,rank,ticks,token,b(&next))},0);
    next
}
fn native_wide(ctx:*mut c_void,image_len:usize,reference:&str){
    let mut parser=Mem::new(rntfs_state_size());let pp=parser.p();
    let mut dir=Mem::new(4096);let mut file=Mem::new(4096);let mut index=Mem::new(rntfs_index_workspace_size());
    assert_eq!(unsafe{rntfs_open(ctx,pp,image_len as u64,dir.p().cast(),4096)},0);
    let mut info=MaybeUninit::<FileInfo>::uninit();
    assert_eq!(unsafe{rntfs_info(ctx,pp,10,dir.p().cast(),4096,info.as_mut_ptr())},0);
    let up=unsafe{info.assume_init()};assert_eq!(up.size,131072);
    let mut table=vec![0u8;131072];
    for (i,p) in table.chunks_mut(4096).enumerate(){
        assert_eq!(unsafe{rntfs_file_read(ctx,pp,10,up.sequence,(i*4096) as u64,p.as_mut_ptr(),p.len(),file.p().cast(),4096)},p.len() as i32);
    }
    let mut root=MaybeUninit::<FileInfo>::uninit();
    assert_eq!(unsafe{rntfs_info(ctx,pp,5,dir.p().cast(),4096,root.as_mut_ptr())},0);
    let root=unsafe{root.assume_init()};let name=b"cohort-A";let mut parent=0;
    let mut parent_info=MaybeUninit::<FileInfo>::uninit();
    assert_eq!(unsafe{rntfs_index_lookup(ctx,pp,5,root.sequence,table.as_ptr(),name.as_ptr(),name.len(),
        dir.p().cast(),file.p().cast(),index.p().cast(),index.n,&mut parent,parent_info.as_mut_ptr())},1);
    let parent_info=unsafe{parent_info.assume_init()};
    let want:Vec<(u64,String)>=fs::read_to_string(reference).unwrap().lines().map(|line|{
        let (ino,name)=line.split_once('\t').unwrap();(ino.parse().unwrap(),name.to_owned())
    }).collect();
    assert!(want.len()>180);
    let mut all=Listing{limit:usize::MAX,rows:vec![]};
    assert_eq!(unsafe{rntfs_index_iterate(ctx,pp,parent,parent_info.sequence,0,dir.p().cast(),index.p().cast(),index.n,
        (&mut all as *mut Listing).cast())},0);
    assert_eq!(all.rows,want);
    // Stop/resume at a non-tree boundary and compare the entire ordering.
    let mut resumed=Vec::new();
    for skip in (0..want.len()).step_by(17){
        let mut batch=Listing{limit:17,rows:vec![]};
        assert_eq!(unsafe{rntfs_index_iterate(ctx,pp,parent,parent_info.sequence,skip as u64,dir.p().cast(),index.p().cast(),index.n,
            (&mut batch as *mut Listing).cast())},0);
        resumed.extend(batch.rows);
    }
    assert_eq!(resumed,want);
    for (id,name) in &want{
        let mut ino=0;let mut f=MaybeUninit::<FileInfo>::uninit();
        assert_eq!(unsafe{rntfs_index_lookup(ctx,pp,parent,parent_info.sequence,table.as_ptr(),name.as_ptr(),name.len(),
            dir.p().cast(),file.p().cast(),index.p().cast(),index.n,&mut ino,f.as_mut_ptr())},1);
        assert_eq!(ino,*id);
    }
    assert_eq!(WRITES.load(Ordering::SeqCst),0);
    println!("{{\"native_wide_directory_entries\":{},\"ordered_resumes_match\":true,\"native_lookup_matches\":true,\"write_callbacks\":0}}",want.len());
}
pub fn run(){
    let args:Vec<_>=env::args().collect();let image=fs::read(&args[1]).unwrap();let ctx=(&image as *const Vec<u8>).cast_mut().cast();
    if args[5]=="wide-readonly"{native_wide(ctx,image.len(),&args[6]);return;}
    let raw=fs::read(&args[2]).unwrap();let data=Data::parse(&raw);
    let input=data.input(hex(&args[3]),hex(&args[4]));let mut parser=Mem::new(rntfs_state_size());let mut scratch=[0u8;4096];let pp=parser.p();
    assert_eq!(unsafe{rntfs_open(ctx,pp,image.len()as u64,scratch.as_mut_ptr(),4096)},0);
    RO_ALLOWED.store(0,Ordering::SeqCst);
    let mut denied=RoLab::new();
    assert_eq!(denied.verify(ctx,pp,&input),-117);
    assert_eq!(RO_COMPARES.load(Ordering::SeqCst),0);
    RO_ALLOWED.store(1,Ordering::SeqCst);
    let mut ro=RoLab::new();let ro_rc=ro.verify(ctx,pp,&input);
    let ro_groups=RO_COMPARES.load(Ordering::SeqCst);
    let mut lab=Lab::new(data.wire.len());let rc=lab.init(ctx,pp,&input);
    assert_eq!(ro_rc,rc);
    if rc!=0{assert_eq!(ro_groups,0);}
    else{
        assert_eq!(ro_groups,data.lcns.len());assert_eq!(fields(&ro.report),fields(&lab.report));
        drop(ro); // scratch and all of its descriptors are now dead
    }

    if args[5]=="interleaved"{
        assert_eq!(rc,-129);assert_eq!(lab.report.validated,1);assert_eq!(lab.report.target[0],lab.report.parent[1]);assert!(lab.release().is_null());
        println!("{{\"full_enrolled_facts_passed\":true,\"collision_lcn\":{},\"refused\":true,\"write_callbacks\":{}}}",lab.report.target[0],WRITES.load(Ordering::SeqCst));return
    }
    if args[5]=="bad-control"||args[5]=="bad-enrollment"{
        assert_eq!(rc,if args[5]=="bad-control"{-117}else{-129});assert_eq!(lab.report.validated,0);assert!(lab.release().is_null());
        println!("{{\"separately_pinned_noncanonical_refused\":true,\"write_callbacks\":0}}");return
    }
    assert_eq!(rc,0);assert_eq!(lab.report.validated,1);
    // Wrong external pins and overlapping seed/private live allocations.
    let mut badpins=0;
    for which in 0..2{
        let mut bad=data.input(hex(&args[3]),hex(&args[4]));
        if which==0{bad.pin_seed[0]^=1;}else{bad.pin_en[0]^=1;}
        let mut ro_deny=RoLab::new();assert_eq!(ro_deny.verify(ctx,pp,&bad),-129);
        let mut deny=Lab::new(data.wire.len());assert_eq!(deny.init(ctx,pp,&bad),-129);assert!(deny.release().is_null());badpins+=1;
    }
    let mut deny=Lab::new(data.wire.len());
    let alias=e::MutBytes{p:input.wire.p.cast_mut(),n:input.wire.n};
    assert_ne!(unsafe{e::rntfs_st2_init(ctx,pp,&input,deny.slot.m(),deny.bind.m(),deny.stamp.m(),alias,deny.dir.m(),deny.file.m(),deny.index.m(),deny.en.m(),&mut deny.report)},0);
    assert!(deny.release().is_null());
    let ctl=unsafe{slice::from_raw_parts(data.field[7].p,data.field[7].n)};
    let at=u64::from_le_bytes(ctl[a::EN_SLOT+40..a::EN_SLOT+48].try_into().unwrap())as usize;
    let mut bad=image.clone();bad[at+37*4096+99]^=1;let badctx=(&bad as *const Vec<u8>).cast_mut().cast();
    let mut badparser=Mem::new(rntfs_state_size());let bp=badparser.p();
    assert_eq!(unsafe{rntfs_open(badctx,bp,bad.len()as u64,scratch.as_mut_ptr(),4096)},0);
    let mut ro_deny=RoLab::new();assert_eq!(ro_deny.verify(badctx,bp,&input),-117);
    let mut deny=Lab::new(data.wire.len());assert_eq!(deny.init(badctx,bp,&input),-117);assert_eq!(deny.report.validated,1);assert!(deny.release().is_null());
    drop(bad);
    let origins=[lab.origin(0),lab.origin(1),lab.origin(2)];native_origin_check(pp,&data,&origins);
    let mut caches=[cache(ctx,pp,&origins[0]),cache(ctx,pp,&origins[1]),cache(ctx,pp,&origins[2])];
    let mut adapter=Mem::new(unsafe{st2_adapter_size()});let mut stamps=[Mem::new(unsafe{st2_stamps_size()}),Mem::new(unsafe{st2_stamps_size()})];
    let ap=adapter.p();let p0=stamps[0].p();let p1=stamps[1].p();
    assert_eq!(unsafe{st2_adapter_init(ap,lab.slot.p(),lab.slot.n,pp,p0,p1)},0);
    let pins=[111u64,222];let pin=[(&pins[0]as*const u64).cast(),(&pins[1]as*const u64).cast()];
    for t in 0..2{let o=origins[t];assert_eq!(unsafe{st2_pin(ap,t,pin[t],caches[t].p(),caches[t].n,u64::from(o.id),o.seq,o.bytes)},0);}
    let mut invalid=Mem::new(unsafe{st2_adapter_size()});let mut m0=Mem::new(unsafe{st2_stamps_size()});let mut m1=Mem::new(unsafe{st2_stamps_size()});
    let ip=invalid.p();let p0=m0.p();let p1=m1.p();
    assert_ne!(unsafe{st2_adapter_init(ip,lab.slot.p(),lab.slot.n,pp,p0,p0)},0);
    assert_eq!(unsafe{st2_adapter_init(ip,lab.slot.p(),lab.slot.n,pp,p0,p1)},0);
    assert_ne!(unsafe{st2_pin(ip,0,pin[0],caches[1].p(),caches[1].n,u64::from(origins[0].id),origins[0].seq,origins[0].bytes)},0);
    assert_ne!(unsafe{st2_mark(ip,0,pin[0],1,0,1)},0);
    for page in 0..2048u64{let mut p=0;let mut r=0;let o=origins[2];assert_eq!(unsafe{e::rntfs_st2_map(lab.slot.p(),lab.slot.n,2,pp,caches[2].p(),caches[2].n,u64::from(o.id),o.seq,4096*page,&mut p,&mut r)},0);}
    let want=fs::read(&args[6]).unwrap();let n=data.wire.len();assert_eq!(want.len(),7*n);
    let initial:Vec<u8>=data.lcns.iter().flat_map(|&l|image[l as usize*4096..(l as usize+1)*4096].iter().copied()).collect();
    assert_eq!(initial,data.wire);
    let mut tok=0;
    assert_ne!(unsafe{e::rntfs_st2_prepare(lab.slot.p(),lab.slot.n,0,2,0,0,b(&data.wire),lab.stamp.m(),lab.shadow.m(),&mut tok)},0);
    let mut cancel=Lab::new(n);assert_eq!(cancel.init(ctx,pp,&input),0);
    assert_eq!(unsafe{e::rntfs_st2_prepare(cancel.slot.p(),cancel.slot.n,0,2,0,0,b(&initial),cancel.stamp.m(),cancel.shadow.m(),&mut tok)},0);
    assert!(cancel.release().is_null());let mut view=MaybeUninit::uninit();
    assert_eq!(unsafe{e::rntfs_st2_borrow(cancel.slot.p(),cancel.slot.n,tok,view.as_mut_ptr())},0);
    let view=unsafe{view.assume_init()};assert_eq!(view.token,tok);assert!(cancel.release().is_null());drop(view);
    assert_ne!(unsafe{e::rntfs_st2_abandon(cancel.slot.p(),cancel.slot.n,tok+1)},0);
    assert_eq!(unsafe{e::rntfs_st2_abandon(cancel.slot.p(),cancel.slot.n,tok)},0);
    assert_eq!(cancel.release(),cancel.live.p().cast::<u8>());assert_eq!(cancel.live.as_bytes(),initial);assert!(cancel.release().is_null());
    let mut observed=epoch(&mut lab,0,2,0,0,&initial,&want[..n]);
    let ticks=|i:u64|135000000000000000+i;
    assert_eq!(unsafe{st2_mark(ap,0,pin[0],ticks(1),0,2)},0);
    assert_eq!(unsafe{st2_mark(ap,1,pin[1],ticks(3),0,1)},0);
    for(i,(t,page,mark))in [(0,0,None),(1,0,None),(0,2,Some(5)),(0,1,None),(1,1,Some(7))].into_iter().enumerate(){
        if let Some(i)=mark{assert_eq!(unsafe{st2_mark(ap,t,pin[t],ticks(i),page,1)},0);}
        let mut phys=0;let mut selected=Stamp::default();
        assert_eq!(unsafe{st2_plan(ap,t,pin[t],&page,1,&mut phys,&mut selected)},0);
        assert_eq!(phys,origins[t].piece(u64::from(page)).unwrap().0*4096);
        observed=epoch(&mut lab,1,t,selected.rank,selected.ticks,&observed,&want[(i+1)*n..(i+2)*n]);
        assert_eq!(unsafe{st2_retire_model(ap,t,&page,1,selected.rank)},0);
    }
    observed=epoch(&mut lab,2,2,0,0,&observed,&want[6*n..7*n]);
    let returned=lab.release();assert_eq!(returned,lab.live.p().cast::<u8>());assert!(lab.release().is_null());assert_eq!(lab.live.as_bytes(),observed);
    assert_eq!(WRITES.load(Ordering::SeqCst),0);
    println!("{{\"native_seed_groups\":{},\"allocated_clusters\":{},\"actual_parser_origin_pairs\":2,\"actual_cached_map_pages\":10240,\"native_successors_compared\":7,\"private_const_lifecycle\":true,\"bad_external_pins\":{},\"read_only_report_equal\":true,\"read_only_groups_compared\":{},\"read_only_owner_or_rw_callback\":false,\"alias_current_adapter_and_cancel_refusals\":true,\"write_callbacks\":0}}",lab.report.groups,lab.report.allocated,badpins,ro_groups);
}
}
fn main(){st2_host_main::run()}
