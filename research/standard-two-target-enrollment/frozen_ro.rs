// SPDX-License-Identifier: GPL-2.0-only
// A separate report-only process for a privately generated regular image.
// Phase I captures checked extents and computes exact input digests. Phase
// II has no file handle and no I/O fallback: the actual parser reads only
// captured bytes. It neither mounts nor hands off a kernel authority.
mod frozen_ro_main {
use super::*;
use super::v2_enrolled_ffi as e;
use super::direct_native::authority as a;
use super::st2_seed_input::{Data,MAX_INPUT,PAGE,VOLUME};
use std::{cell::Cell,fs::{self,File,Metadata,OpenOptions},io::{Read,Write},
    os::unix::{fs::{FileExt,MetadataExt,OpenOptionsExt},io::AsRawFd},
    path::Path,process::{Command,Stdio},sync::{OnceLock,atomic::{AtomicUsize,Ordering}},thread};
type R<T>=Result<T,String>;
const O_NOFOLLOW:i32=0x20000; // Linux, supported research build only
const STACK:usize=1024*1024;
static DENIED:AtomicUsize=AtomicUsize::new(0);
static HASH_MISSES:AtomicUsize=AtomicUsize::new(0);
struct Pins{raw:Vec<u8>,en:Vec<u8>,seed:[u8;32],en_pin:[u8;32],miss:[u8;32]}
static PIN_ORACLE:OnceLock<Pins>=OnceLock::new();
fn hex(s:&str)->R<[u8;32]>{
    if s.len()!=64||!s.bytes().all(|b|b.is_ascii_hexdigit()){return Err("SHA-256 pin format".into())}
    let mut x=[0;32];for(i,b)in x.iter_mut().enumerate(){*b=u8::from_str_radix(&s[i*2..i*2+2],16).map_err(|_|"pin digit")?;}Ok(x)
}
fn sha(bytes:&[u8])->R<[u8;32]>{
    let mut child=Command::new("/usr/bin/sha256sum").stdin(Stdio::piped()).stdout(Stdio::piped()).spawn().map_err(|e|e.to_string())?;
    child.stdin.take().ok_or("SHA stdin")?.write_all(bytes).map_err(|e|e.to_string())?;
    let out=child.wait_with_output().map_err(|e|e.to_string())?;
    if !out.status.success(){return Err("SHA failed".into())}
    hex(std::str::from_utf8(&out.stdout).map_err(|_|"SHA output")?.split_whitespace().next().ok_or("SHA output")?)
}
fn fixture_open(path:&Path,size:Option<u64>)->R<(File,Metadata)>{
    // Reject links and special files before open, recheck after open.
    // The test runner supplies a fresh private regular fixture, never a
    // real device. The caller must exclude concurrent external writers.
    let before=fs::symlink_metadata(path).map_err(|e|e.to_string())?;
    if !before.is_file()||before.nlink()!=1||size.is_some_and(|n|before.len()!=n){return Err("regular private fixture required".into())}
    let f=OpenOptions::new().read(true).custom_flags(O_NOFOLLOW).open(path).map_err(|e|e.to_string())?;
    let m=f.metadata().map_err(|e|e.to_string())?;
    if !same(&before,&m)||!m.is_file()||f.as_raw_fd()<0{return Err("fixture identity".into())}
    Ok((f,m))
}
fn same(a:&Metadata,b:&Metadata)->bool{
    a.dev()==b.dev()&&a.ino()==b.ino()&&a.rdev()==b.rdev()&&a.nlink()==b.nlink()&&a.len()==b.len()&&
    a.mtime()==b.mtime()&&a.mtime_nsec()==b.mtime_nsec()&&a.ctime()==b.ctime()&&a.ctime_nsec()==b.ctime_nsec()
}
#[cfg(not(st2_qemu_guest))]
fn capture_open(path:&Path)->R<(File,Metadata)>{fixture_open(path,Some(VOLUME))}
#[cfg(not(st2_qemu_guest))]
fn capture_gate(_:&File)->R<()>{Ok(())}

// This build is for the disposable QEMU initramfs only. The ordinary
// process rejects ALL block devices. A specific guest marker, virtio-blk
// geometry/identity and actual BLKROGET are required for every capture.
#[cfg(st2_qemu_guest)]
fn capture_gate(f:&File)->R<()>{
    use std::os::raw::{c_int,c_ulong};
    extern "C"{fn ioctl(fd:c_int,request:c_ulong,...)->c_int;}
    const BLKROGET:c_ulong=0x125e;
    const BLKGETSIZE64:c_ulong=0x80081272;
    const BLKSSZGET:c_ulong=0x1268;
    const BLKPBSZGET:c_ulong=0x127b;
    let (mut ro,mut logical,mut physical)=(0i32,0i32,0i32);
    let mut bytes=0u64;let fd=f.as_raw_fd();
    if unsafe{ioctl(fd,BLKROGET,&mut ro as *mut i32)}!=0||ro!=1||
       unsafe{ioctl(fd,BLKGETSIZE64,&mut bytes as *mut u64)}!=0||bytes!=VOLUME||
       unsafe{ioctl(fd,BLKSSZGET,&mut logical as *mut i32)}!=0||logical!=512||
       unsafe{ioctl(fd,BLKPBSZGET,&mut physical as *mut i32)}!=0||physical!=PAGE as i32{
        return Err("guest read-only block geometry".into())
    }
    let marker=fs::read_to_string("/proc/cmdline").map_err(|e|e.to_string())?;
    let driver=fs::read_link("/sys/block/vda/device/driver").map_err(|e|e.to_string())?;
    let sys_ro=fs::read_to_string("/sys/block/vda/ro").map_err(|e|e.to_string())?;
    if !marker.split_whitespace().any(|x|x=="roadntfs_frozen_ro=1")||
        driver.file_name().and_then(|s|s.to_str())!=Some("virtio_blk")||sys_ro.trim()!="1"{
        return Err("guest context".into())
    }
    Ok(())
}
#[cfg(st2_qemu_guest)]
fn capture_open(path:&Path)->R<(File,Metadata)>{
    use std::os::unix::fs::FileTypeExt;
    if path!=Path::new("/dev/vda"){return Err("only designated read-only guest vda".into())}
    let before=fs::symlink_metadata(path).map_err(|e|e.to_string())?;
    if !before.file_type().is_block_device(){return Err("guest block fixture required".into())}
    let f=OpenOptions::new().read(true).custom_flags(O_NOFOLLOW).open(path).map_err(|e|e.to_string())?;
    let m=f.metadata().map_err(|e|e.to_string())?;
    if !same(&before,&m)||!m.file_type().is_block_device(){return Err("guest fixture identity".into())}
    capture_gate(&f)?;Ok((f,m))
}
fn load_pins(path:&Path,seed:[u8;32],en:[u8;32])->R<Pins>{
    let (mut f,m)=fixture_open(path,None)?;
    if m.len()==0||m.len()>MAX_INPUT as u64{return Err("seed length".into())}
    let mut raw=Vec::with_capacity(m.len() as usize);
    (&mut f).take(MAX_INPUT as u64+1).read_to_end(&mut raw).map_err(|e|e.to_string())?;
    if raw.len()!=m.len() as usize||!same(&m,&f.metadata().map_err(|e|e.to_string())?)||sha(&raw)?!=seed{
        return Err("seed pin or identity".into())
    }
    let framed=Data::parse(&raw).map_err(str::to_owned)?;
    // This is the *expected* native enrollment from the separately pinned
    // seed. The actual native lookup reads the frozen observed bytes later.
    let control=unsafe{slice::from_raw_parts(framed.field[7].p,framed.field[7].n)};
    let enrollment=control.get(a::EN_SLOT..a::EN_SLOT+a::EN_LEN).ok_or("enrollment shape")?.to_vec();
    if sha(&enrollment)?!=en{return Err("enrollment pin".into())}
    let miss=(0u8..3).map(|b|[b;32]).find(|h|*h!=seed&&*h!=en).ok_or("digest refusal sentinel")?;
    Ok(Pins{raw,en:enrollment,seed,en_pin:en,miss})
}
struct Frozen{
    lcns:Vec<u64>,bytes:Vec<u8>,extent_reads:usize,
    parser_reads:Cell<usize>,compares:Cell<usize>,outside:Cell<usize>
}
impl Frozen{
    fn take(path:&Path,lcns:&[u64])->R<Self>{
        if lcns.is_empty()||lcns.len()>a::V2_NGROUP||lcns[0]!=0||
            lcns.windows(2).any(|p|p[0]>=p[1])||lcns.last().is_none_or(|&b|b>=VOLUME/PAGE as u64){
            return Err("capture plan".into())
        }
        let (f,meta)=capture_open(path)?;
        let mut bytes=vec![0;lcns.len().checked_mul(PAGE).ok_or("capture size")?];
        let mut extent_reads=0;let mut start=0;
        while start<lcns.len(){
            let mut end=start+1;
            while end<lcns.len()&&lcns[end]==lcns[end-1]+1{end+=1;}
            f.read_exact_at(&mut bytes[start*PAGE..end*PAGE],lcns[start]*PAGE as u64).map_err(|e|e.to_string())?;
            extent_reads+=1;start=end;
        }
        if !same(&meta,&f.metadata().map_err(|e|e.to_string())?)||
            !same(&meta,&fs::symlink_metadata(path).map_err(|e|e.to_string())?){
            return Err("source changed during capture".into())
        }
        capture_gate(&f)?;
        drop(f); // No fd crosses into the CPU-only verifier.
        Ok(Self{lcns:lcns.to_vec(),bytes,extent_reads,parser_reads:Cell::new(0),compares:Cell::new(0),outside:Cell::new(0)})
    }
    // A sorted UNIQUE set means first..last with exactly last-first
    // intervening indices is contiguous. A hole cannot be skipped.
    fn covered(&self,off:u64,n:usize)->Option<&[u8]>{
        let end=off.checked_add(u64::try_from(n).ok()?)?;
        if end>VOLUME{return None}
        if n==0{return Some(&[])}
        let first=off/PAGE as u64;let last=(end-1)/PAGE as u64;
        let i=self.lcns.binary_search(&first).ok()?;
        let j=i.checked_add(usize::try_from(last-first).ok()?)?;
        if self.lcns.get(j).copied()!=Some(last){return None}
        let at=i.checked_mul(PAGE)?.checked_add((off%PAGE as u64) as usize)?;
        self.bytes.get(at..at.checked_add(n)?)
    }
    fn read(&self,off:u64,n:usize)->Option<&[u8]>{
        self.parser_reads.set(self.parser_reads.get()+1);
        let x=self.covered(off,n);
        if x.is_none(){self.outside.set(self.outside.get()+1)}
        x
    }
}
unsafe fn frozen<'a>(ctx:*mut c_void)->Option<&'a Frozen>{unsafe{ctx.cast::<Frozen>().as_ref()}}
#[no_mangle] unsafe extern "C" fn rntfs_read_disk(ctx:*mut c_void,off:u64,p:*mut u8,n:usize)->i32{
    let Some(s)= (unsafe{frozen(ctx)})else{return -5};
    let Some(b)=s.read(off,n)else{return -5};
    if p.is_null(){return -5}
    unsafe{slice::from_raw_parts_mut(p,n)}.copy_from_slice(b);0
}
#[no_mangle] unsafe extern "C" fn rntfs_read_disk_bulk(ctx:*mut c_void,off:u64,p:*mut u8,n:usize)->i32{unsafe{rntfs_read_disk(ctx,off,p,n)}}
#[no_mangle] unsafe extern "C" fn rntfs_read_disk_window(ctx:*mut c_void,off:u64,p:*mut u8,n:usize,_w:usize)->i32{unsafe{rntfs_read_disk(ctx,off,p,n)}}
#[no_mangle] extern "C" fn rntfs_st2_ro_context(ctx:*mut c_void)->i32{i32::from(!ctx.is_null())}
#[no_mangle] unsafe extern "C" fn rntfs_st2_ro_compare(ctx:*mut c_void,off:u64,p:*const u8,n:usize)->i32{
    let Some(s)=(unsafe{frozen(ctx)})else{return -5};
    if n!=PAGE||p.is_null()||off%PAGE as u64!=0{return -5}
    s.compares.set(s.compares.get()+1);
    let Some(b)=s.covered(off,n)else{s.outside.set(s.outside.get()+1);return -5};
    i32::from(b==unsafe{slice::from_raw_parts(p,n)})
}
#[no_mangle] unsafe extern "C" fn rntfs_direct_sha(p:*const u8,n:usize,out:*mut u8){
    // Exact-byte memoization of only two genuinely SHA-256-hashed inputs.
    // No syscall, hash substitution or unknown input acceptance in phase II.
    let oracle=PIN_ORACLE.get().expect("pins ready before verifier");
    let digest=if !p.is_null()&&n==oracle.raw.len()&&unsafe{slice::from_raw_parts(p,n)}==oracle.raw{oracle.seed}
        else if !p.is_null()&&n==oracle.en.len()&&unsafe{slice::from_raw_parts(p,n)}==oracle.en{oracle.en_pin}
        else{HASH_MISSES.fetch_add(1,Ordering::SeqCst);oracle.miss};
    unsafe{slice::from_raw_parts_mut(out,32)}.copy_from_slice(&digest)
}
// No writer or old owner capture may read or mutate the source. These
// symbols satisfy unused general-parser code at link time and fail closed.
fn deny()->i32{DENIED.fetch_add(1,Ordering::SeqCst);-95}
#[no_mangle] extern "C" fn rntfs_direct_locked_read(_: *mut c_void,_:u64,_:*mut u8,_:usize)->i32{deny()}
#[no_mangle] extern "C" fn rntfs_write_disk_blocks(_: *mut c_void,_:*const u64,_:usize,_:*const u8)->i32{deny()}
#[no_mangle] extern "C" fn rntfs_write_disk_run(_: *mut c_void,_:u64,_:*const u8,_:usize)->i32{deny()}
#[no_mangle] extern "C" fn rntfs_write_disk_raw(_: *mut c_void,_:u64,_:*const u8,_:usize)->i32{deny()}
#[no_mangle] extern "C" fn rntfs_flush_disk(_: *mut c_void)->i32{deny()}
#[no_mangle] extern "C" fn rntfs_read_disk_blocks(_: *mut c_void,_:*const u64,_:usize,_:*mut u8)->i32{deny()}
#[no_mangle] extern "C" fn rntfs_direct_observed_equal(_: *mut c_void,_:u64,_:*const u8,_:usize)->i32{deny()}
#[no_mangle] extern "C" fn rntfs_compare_native_block(_: *mut c_void,_:u64,_:*const u8,_:usize)->i32{deny()}
#[no_mangle] extern "C" fn rntfs_compare_native_span(_: *mut c_void,_:u64,_:*const u8,_:usize)->i32{deny()}
#[no_mangle] extern "C" fn rntfs_grouped_census(_: *mut c_void)->i32{deny()}
#[no_mangle] extern "C" fn rntfs_standard_empty_log_span(_: *mut c_void,_:u64,_:usize)->i32{deny()}
#[no_mangle] extern "C" fn rntfs_readahead_disk(_: *mut c_void,_:u64,_:usize){}
#[no_mangle] extern "C" fn rntfs_emit_index(_: *mut c_void,_:u64,_:*const u8,_:usize,_:u8)->i32{deny()}
struct Mem{w:Vec<u64>,n:usize}
impl Mem{
    fn new(n:usize)->Self{Self{w:vec![0;(n+7)/8],n}}
    fn p(&mut self)->*mut c_void{self.w.as_mut_ptr().cast()}
    fn m(&mut self)->e::MutBytes{e::MutBytes{p:self.p().cast(),n:self.n}}
}
fn verify(snapshot:Frozen)->R<String>{
    let pins=PIN_ORACLE.get().ok_or("pins not prepared")?;
    let data=Data::parse(&pins.raw).map_err(str::to_owned)?;
    let input=data.input(pins.seed,pins.en_pin);
    let ctx=(&snapshot as *const Frozen).cast_mut().cast();
    let mut state=Mem::new(rntfs_state_size());let mut d=Mem::new(PAGE);let mut f=Mem::new(PAGE);
    let mut index=Mem::new(rntfs_index_workspace_size());let mut en=Mem::new(a::EN_LEN);
    let mut bind=Mem::new(e::rntfs_st2_bind_full_size());let parser=state.p();
    let mut report=e::InitReport{validated:0,groups:0,allocated:0,target:[0;2],parent:[0;2],leaf:[0;2]};
    let opened=unsafe{rntfs_open(ctx,parser,VOLUME,d.p().cast(),PAGE)};
    let rc=if opened==0{unsafe{e::rntfs_st2_verify_ro(ctx,parser,&input,bind.m(),d.m(),f.m(),index.m(),en.m(),&mut report)}}else{opened};
    let misses=snapshot.outside.get();let denied=DENIED.load(Ordering::SeqCst);let unknown_hash=HASH_MISSES.load(Ordering::SeqCst);
    if rc!=0||misses!=0||denied!=0||unknown_hash!=0||report.validated!=1||snapshot.compares.get()!=snapshot.lcns.len(){
        return Err(format!("report refused rc={rc} out_of_set={misses} forbidden_callback={denied} hash_unknown={unknown_hash}"));
    }
    Ok(format!("{{\"groups\":{},\"allocated\":{},\"target\":{:?},\"parent\":{:?},\"leaf\":{:?},\"captured_bytes\":{},\"capture_extent_reads\":{},\"frozen_parser_reads\":{},\"verified_groups\":{},\"out_of_set\":{},\"forbidden_callback\":{},\"hash_unknown\":{},\"verifier_requested_stack\":{}}}",
        report.groups,report.allocated,report.target,report.parent,report.leaf,snapshot.bytes.len(),snapshot.extent_reads,
        snapshot.parser_reads.get(),snapshot.compares.get(),misses,denied,unknown_hash,STACK))
}
pub fn run()->R<String>{
    let args:Vec<_>=std::env::args_os().collect();
    if args.len()!=5{return Err("usage: frozen-ro regular-fixture seed seed-sha256 enrollment-sha256".into())}
    let pin=hex(args[3].to_str().ok_or("seed pin")?)?;let epin=hex(args[4].to_str().ok_or("enrollment pin")?)?;
    let pins=load_pins(Path::new(&args[2]),pin,epin)?;
    let plan=Data::parse(&pins.raw).map_err(str::to_owned)?;
    let snapshot=Frozen::take(Path::new(&args[1]),&plan.lcns)?;
    drop(plan);PIN_ORACLE.set(pins).map_err(|_|"pin oracle already initialized")?;
    thread::Builder::new().name("rntfs-frozen-ro".into()).stack_size(STACK).spawn(move||verify(snapshot))
        .map_err(|e|e.to_string())?.join().map_err(|_|"verifier thread failed".to_owned())?
}
}
fn main(){
    match frozen_ro_main::run(){Ok(r)=>println!("{r}"),Err(e)=>{eprintln!("{e}");std::process::exit(1)}}
}

