// SPDX-License-Identifier: GPL-2.0-only
// Standalone pure candidate trace. Stdin/stdout are only in-memory bytes.
use std::io::{self,Read,Write};
use standard_direct_native::{self as d,parent::{self as p,Binding,Block,Candidate,Snapshot,Location},Times,GROUP};
fn take<'a>(src:&mut &'a[u8],n:usize)->&'a[u8]{let(a,b)=src.split_at(n);*src=b;a}
fn q(src:&mut &[u8])->u64{u64::from_le_bytes(take(src,8).try_into().unwrap())}
fn pages<'a>(base:&[Block<'a>],c:&'a Candidate)->Vec<Block<'a>>{
    base.iter().enumerate().map(|(i,b)| match &c.index{
        Some(d)if d.vcn==i=>{assert_eq!(d.lcn,b.lcn);Block{lcn:b.lcn,bytes:&d.bytes}},
        _=>*b,
    }).collect()
}
fn write(out:&mut impl Write,s:Snapshot<'_>){
    out.write_all(s.target).unwrap();out.write_all(s.parent).unwrap();
    for b in s.pages{out.write_all(b.bytes).unwrap();}
}
fn main(){
    let mut buffer=Vec::new();io::stdin().read_to_end(&mut buffer).unwrap();let mut src=&buffer[..];
    let b=Binding{file:u32::try_from(q(&mut src)).unwrap(),file_seq:u16::try_from(q(&mut src)).unwrap(),
        parent:u32::try_from(q(&mut src)).unwrap(),parent_seq:u16::try_from(q(&mut src)).unwrap(),
        volume_clusters:q(&mut src)};
    let n=usize::try_from(q(&mut src)).unwrap();assert!(n<=128);
    let target=take(&mut src,GROUP).try_into().unwrap();let parent=take(&mut src,GROUP).try_into().unwrap();
    let upcase=take(&mut src,131072);
    let mut blocks=Vec::new();
    for _ in 0..n{let lcn=q(&mut src);let bytes=take(&mut src,GROUP).try_into().unwrap();blocks.push(Block{lcn,bytes});}
    assert!(src.is_empty());
    let seed=Snapshot{target,parent,pages:&blocks,upcase};
    let first=p::admit(seed,seed,b).unwrap();assert!(first.initial_exact);
    let t1=Times{mtime:135000000000000001,ctime:135000000000000002};
    let t2=Times{mtime:135000000000000003,ctime:135000000000000004};
    let c1=p::next(seed,seed,b,t1).unwrap();
    let v1=pages(&blocks,&c1);let s1=Snapshot{target:&c1.target,parent:&c1.parent,pages:&v1,upcase};
    let r1=p::admit(seed,s1,b).unwrap();assert!(!r1.initial_exact&&r1.times==t1);
    let c2=p::next(seed,s1,b,t2).unwrap();
    let v2=pages(&v1,&c2);let s2=Snapshot{target:&c2.target,parent:&c2.parent,pages:&v2,upcase};
    let r2=p::admit(seed,s2,b).unwrap();assert!(!r2.initial_exact&&r2.times==t2);
    assert_eq!((r1.location,r1.keys,r1.pages,r1.depth),(first.location,first.keys,first.pages,first.depth));
    assert_eq!((r2.location,r2.keys,r2.pages,r2.depth),(first.location,first.keys,first.pages,first.depth));
    // Static malformed caller declarations, not storage failure tests.
    let bad_id=Binding{file_seq:b.file_seq+1,..b};
    assert!(p::admit(seed,seed,bad_id).is_err());
    if !blocks.is_empty(){
        let mut bad_pages=blocks.clone();bad_pages[0].lcn+=1;
        assert!(p::admit(Snapshot{pages:&bad_pages,..seed},seed,b).is_err());
        assert!(p::admit(seed,Snapshot{pages:&blocks[..blocks.len()-1],..seed},b).is_err());
        let selected=match first.location{Location::External{vcn,..}=>Some(vcn),_=>None};
        if let Some(i)=selected{
            let mut opaque=*blocks[i].bytes;opaque[GROUP-100]^=1;
            let mut incompatible=blocks.clone();
            incompatible[i]=Block{lcn:blocks[i].lcn,bytes:&opaque};
            assert!(p::admit(seed,Snapshot{pages:&incompatible,..seed},b).is_err());
        }
    }
    let loc=match first.location{
        Location::Resident{offset_in_file}=>format!("resident,{offset_in_file}"),
        Location::External{vcn,lcn,offset_in_indx}=>format!("external,{vcn},{lcn},{offset_in_indx}"),
    };
    eprintln!("{} keys={} pages={} depth={} re_admissions=2",loc,first.keys,first.pages,first.depth);
    let mut out=io::stdout().lock();write(&mut out,s1);write(&mut out,s2);
    // Keep an explicit independent link to #80: the original check
    // refuses the additional duplicate mutation by construction.
    assert!(d::check_si(seed.target,s2.target,b.file,b.file_seq).is_err());
}
