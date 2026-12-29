// SPDX-License-Identifier: GPL-2.0-only
// Pure host proof trace; generated fixture bytes only. No mount/storage IO.
use std::{io::{self,Read,Write},process::{Child,Command,Stdio}};
use standard_direct_native::{self as d,authority::{self as a,Layout,Snapshot,Span,Summary,TrustedSha256},parent::{self as p,Block,Binding,CandidateSlots},Times,Error,GROUP};

fn take<'a>(src:&mut &'a[u8],n:usize)->&'a[u8]{let(a,b)=src.split_at(n);*src=b;a}
fn q(src:&mut &[u8])->u64{u64::from_le_bytes(take(src,8).try_into().unwrap())}
fn field<'a>(src:&mut &'a[u8],tag:u64)->&'a[u8]{assert_eq!(q(src),tag);let n=usize::try_from(q(src)).unwrap();take(src,n)}
fn group(m:&[u8],id:u32)->&[u8;GROUP]{let off=id as usize/4*GROUP;m[off..off+GROUP].try_into().unwrap()}

struct Sha{child:Child}
impl Sha{
    fn new()->Self{Self{child:Command::new("sha256sum").stdin(Stdio::piped()).stdout(Stdio::piped()).spawn().unwrap()}}
}
impl TrustedSha256 for Sha{
    fn update(&mut self,chunk:&[u8])->d::Result<()>{
        self.child.stdin.as_mut().ok_or(Error::Shape)?.write_all(chunk).map_err(|_|Error::Shape)
    }
    fn finish(mut self)->d::Result<[u8;32]>{
        drop(self.child.stdin.take());
        let x=self.child.wait_with_output().map_err(|_|Error::Shape)?;
        if !x.status.success(){return Err(Error::Shape)}
        let s=std::str::from_utf8(&x.stdout).map_err(|_|Error::Shape)?;
        let first=s.split_whitespace().next().ok_or(Error::Shape)?;if first.len()!=64{return Err(Error::Shape)}
        let mut r=[0;32];for(i,y)in r.iter_mut().enumerate(){*y=u8::from_str_radix(&first[i*2..i*2+2],16).map_err(|_|Error::Shape)?;}
        Ok(r)
    }
}
fn parent_snapshot(s:Snapshot<'_>,b:Binding)->p::Snapshot<'_>{
    p::Snapshot{target:group(s.mft,b.file),parent:group(s.mft,b.parent),pages:s.index,upcase:s.upcase}
}
fn pages<'a>(base:&[Block<'a>],c:&'a CandidateSlots)->Vec<Block<'a>>{
    base.iter().enumerate().map(|(i,b)| match c.selected{
        Some((vcn,lcn))if vcn==i=>{assert_eq!(lcn,b.lcn);Block{lcn:b.lcn,bytes:&c.index}},
        _=>*b,
    }).collect()
}
fn replace(mft:&mut[u8],id:u32,image:&[u8;GROUP]){
    let at=(id as usize/4)*GROUP;mft[at..at+GROUP].copy_from_slice(image);
}
fn write(out:&mut impl Write,s:Snapshot<'_>){
    out.write_all(s.mft).unwrap();out.write_all(s.mirror).unwrap();
    for b in s.index{out.write_all(b.bytes).unwrap();}
}
fn summary(name:&str,x:Summary,spans:&[Span]){
    eprintln!("STATE {name} {} {} {} {} {} {} {} {} {} {} {}",
        x.records,x.allocated_records,x.nonresident_streams,x.physical_runs,x.sparse_runs,
        x.protected_spans,x.protected_clusters,x.alias_comparisons,x.parent.keys,x.parent.pages,
        u8::from(x.parent.initial_exact));
    for r in &spans[..x.protected_spans]{
        eprintln!("SPAN {name} {} {} {} {} {} {} {}",r.owner,r.sequence,r.kind,
            r.name as u8,r.vcn,r.lcn,r.clusters);
    }
}
fn main(){
    let mut buffer=Vec::new();io::stdin().read_to_end(&mut buffer).unwrap();let mut src=&buffer[..];
    let expected:[u8;32]=take(&mut src,32).try_into().unwrap();
    let domain=b"ROADNTFS-DIRECT-NATIVE-PIN-V1\0";assert_eq!(take(&mut src,domain.len()),domain);
    let b=Binding{file:u32::try_from(q(&mut src)).unwrap(),file_seq:u16::try_from(q(&mut src)).unwrap(),
        parent:u32::try_from(q(&mut src)).unwrap(),parent_seq:u16::try_from(q(&mut src)).unwrap(),
        volume_clusters:q(&mut src)};
    let l=Layout{binding:b,reserve:u32::try_from(q(&mut src)).unwrap(),reserve_seq:u16::try_from(q(&mut src)).unwrap(),
        control:u32::try_from(q(&mut src)).unwrap(),control_seq:u16::try_from(q(&mut src)).unwrap()};
    let boot=field(&mut src,1).try_into().unwrap();let mft=field(&mut src,2);
    let mft_bitmap=field(&mut src,3);let volume_bitmap=field(&mut src,4);
    let mirror=field(&mut src,5).try_into().unwrap();let upcase=field(&mut src,6);
    let logfile=field(&mut src,7);let control=field(&mut src,8);
    assert_eq!(q(&mut src),9);let n=usize::try_from(q(&mut src)).unwrap();assert!(n<=128);
    let mut blocks=Vec::new();
    for _ in 0..n{let lcn=q(&mut src);let bytes=field(&mut src,10).try_into().unwrap();blocks.push(Block{lcn,bytes});}
    assert!(src.is_empty());
    let seed=Snapshot{boot,mft,mft_bitmap,volume_bitmap,mirror,index:&blocks,upcase,logfile,control};
    let mut wrong=expected;wrong[0]^=1;
    assert!(a::bind_seed(seed,l,wrong,Sha::new()).is_err());
    let pin=a::bind_seed(seed,l,expected,Sha::new()).unwrap();
    let mut spans=vec![Span::EMPTY;a::MAX_SPANS];let mut scratch=Box::new([0;1024]);let mut workspace=Box::new(a::Workspace::EMPTY);
    assert!(a::audit(&pin,seed,false,&mut spans[..1],&mut scratch,&mut workspace).is_err());
    let first=a::audit(&pin,seed,false,&mut spans,&mut scratch,&mut workspace).unwrap();summary("initial",first,&spans);
    let seed_p=parent_snapshot(seed,b);
    let t1=Times{mtime:135000000000000001,ctime:135000000000000002};
    let t2=Times{mtime:135000000000000003,ctime:135000000000000004};
    let mut pw=Box::new(p::Workspace::EMPTY);
    let mut gw=Box::new(d::GuardWorkspace::EMPTY);
    let mut c1=Box::new(CandidateSlots::EMPTY);
    p::next_in(seed_p,seed_p,b,t1,&mut pw,&mut c1).unwrap();
    let mut g1=Box::new([0;GROUP]);
    d::next_guard_in(group(mft,3),group(mft,3),seed.mirror,false,&mut gw,&mut g1).unwrap();
    let mut m1=mft.to_vec();replace(&mut m1,b.file,&c1.target);replace(&mut m1,b.parent,&c1.parent);replace(&mut m1,3,&g1);
    let i1=pages(&blocks,&c1);
    let s1=Snapshot{mft:&m1,mirror:&g1,index:&i1,..seed};
    let x1=a::audit(&pin,s1,true,&mut spans,&mut scratch,&mut workspace).unwrap();
    assert_eq!(x1.parent.times,t1);assert!(!x1.parent.initial_exact);summary("dirty",x1,&spans);
    let mut c2=Box::new(CandidateSlots::EMPTY);
    p::next_in(seed_p,parent_snapshot(s1,b),b,t2,&mut pw,&mut c2).unwrap();
    let mut g2=Box::new([0;GROUP]);
    d::next_guard_in(group(mft,3),group(&m1,3),s1.mirror,true,&mut gw,&mut g2).unwrap();
    let mut m2=m1.clone();replace(&mut m2,b.file,&c2.target);replace(&mut m2,b.parent,&c2.parent);replace(&mut m2,3,&g2);
    let i2=pages(&i1,&c2);
    let s2=Snapshot{mft:&m2,mirror:&g2,index:&i2,..seed};
    let x2=a::audit(&pin,s2,false,&mut spans,&mut scratch,&mut workspace).unwrap();
    assert_eq!(x2.parent.times,t2);assert!(!x2.parent.initial_exact);summary("clean",x2,&spans);
    let mut irrelevant=seed.upcase.to_vec();irrelevant[17]^=1;
    assert!(a::audit(&pin,Snapshot{upcase:&irrelevant,..seed},false,&mut spans,&mut scratch,&mut workspace).is_err());
    eprintln!("WORKSPACE sizes {} {} {} {} {}",
        core::mem::size_of::<a::Workspace>(),core::mem::size_of::<Span>()*a::MAX_SPANS,
        core::mem::size_of::<p::Workspace>(),core::mem::size_of::<d::GuardWorkspace>(),
        core::mem::size_of::<CandidateSlots>());
    let mut out=io::stdout().lock();write(&mut out,s1);write(&mut out,s2);
}
