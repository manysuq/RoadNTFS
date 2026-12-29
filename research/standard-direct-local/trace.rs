// SPDX-License-Identifier: GPL-2.0-only
// Pure declared native snapshots from independently generated fixtures.
// No storage modification, fault simulation, mount or raw write.
use std::io::{self,Read,Write};
use standard_direct_native::{self as d,parent::{self as p,Binding,Block,Candidate,Snapshot,Location,CandidateSlots,Workspace,SelectedLocator},Times,GROUP};
fn take<'a>(src:&mut &'a[u8],n:usize)->&'a[u8]{let(a,b)=src.split_at(n);*src=b;a}
fn q(src:&mut &[u8])->u64{u64::from_le_bytes(take(src,8).try_into().unwrap())}
fn pages<'a>(base:&[Block<'a>],c:&'a Candidate)->Vec<Block<'a>>{
    base.iter().enumerate().map(|(i,b)|match &c.index{
        Some(d)if d.vcn==i=>{assert_eq!(d.lcn,b.lcn);Block{lcn:b.lcn,bytes:&d.bytes}},
        _=>*b,
    }).collect()
}
fn write(out:&mut impl Write,s:Snapshot<'_>){
    out.write_all(s.target).unwrap();out.write_all(s.parent).unwrap();
    for b in s.pages{out.write_all(b.bytes).unwrap();}
}
fn local(seed:Snapshot<'_>,cur:Snapshot<'_>,b:Binding,loc:&SelectedLocator,t:Times)->d::Result<Candidate>{
    let mut w=Box::new(Workspace::EMPTY);let mut c=Box::new(CandidateSlots::EMPTY);
    p::next_local_in(seed,cur,b,loc,t,&mut w,&mut c)?;
    let index=c.selected.map(|(vcn,lcn)|p::IndexDelta{vcn,lcn,bytes:c.index});
    Ok(Candidate{target:c.target,parent:c.parent,index})
}
fn full_equal(a:&Candidate,b:&Candidate){
    assert_eq!(a.target,b.target);assert_eq!(a.parent,b.parent);
    let(x,y)=(a.index.as_ref().unwrap(),b.index.as_ref().unwrap());
    assert_eq!((x.vcn,x.lcn,x.bytes),(y.vcn,y.lcn,y.bytes));
}
fn word(b:&[u8],i:usize)->u16{u16::from_le_bytes(b[i..i+2].try_into().unwrap())}
fn retag(b:&mut[u8],tag:u16){
    let u=word(b,4)as usize;b[u..u+2].copy_from_slice(&tag.to_le_bytes());
    for end in (510..b.len()).step_by(512){b[end..end+2].copy_from_slice(&tag.to_le_bytes());}
}
fn main(){
    let mut buffer=Vec::new();io::stdin().read_to_end(&mut buffer).unwrap();let mut src=&buffer[..];
    let b=Binding{file:u32::try_from(q(&mut src)).unwrap(),file_seq:u16::try_from(q(&mut src)).unwrap(),
        parent:u32::try_from(q(&mut src)).unwrap(),parent_seq:u16::try_from(q(&mut src)).unwrap(),
        volume_clusters:q(&mut src)};
    let n=usize::try_from(q(&mut src)).unwrap();assert!(n<=128);
    let target=take(&mut src,GROUP).try_into().unwrap();let parent=take(&mut src,GROUP).try_into().unwrap();
    let upcase=take(&mut src,131072);let mut blocks=Vec::new();
    for _ in 0..n{let lcn=q(&mut src);let bytes=take(&mut src,GROUP).try_into().unwrap();blocks.push(Block{lcn,bytes});}
    assert!(src.is_empty());
    let seed=Snapshot{target,parent,pages:&blocks,upcase};
    let first=p::admit(seed,seed,b).unwrap();assert!(first.initial_exact);
    let loc=p::locate_in(seed,seed,b,&mut Box::new(Workspace::EMPTY)).unwrap();
    let(i,lcn,dup)=loc.location();
    assert_eq!(first.location,Location::External{vcn:i,lcn,offset_in_indx:dup});
    let t1=Times{mtime:135000000000000001,ctime:135000000000000002};
    let t2=Times{mtime:135000000000000003,ctime:135000000000000004};
    let c1=local(seed,seed,b,&loc,t1).unwrap();full_equal(&c1,&p::next(seed,seed,b,t1).unwrap());
    let v1=pages(&blocks,&c1);let s1=Snapshot{target:&c1.target,parent:&c1.parent,pages:&v1,upcase};
    let r1=p::admit(seed,s1,b).unwrap();assert!(!r1.initial_exact&&r1.times==t1);
    // Rebind after an exact canonical previous revision; same locator.
    assert_eq!(loc,p::locate_in(seed,s1,b,&mut Box::new(Workspace::EMPTY)).unwrap());
    let c2=local(seed,s1,b,&loc,t2).unwrap();full_equal(&c2,&p::next(seed,s1,b,t2).unwrap());
    let v2=pages(&v1,&c2);let s2=Snapshot{target:&c2.target,parent:&c2.parent,pages:&v2,upcase};
    let r2=p::admit(seed,s2,b).unwrap();assert!(!r2.initial_exact&&r2.times==t2);
    // Statically declared incompatible caller values. No mutable disk.
    let bad_id=Binding{file_seq:b.file_seq+1,..b};
    assert!(local(seed,s1,bad_id,&loc,t2).is_err());
    let mut bad_root=c1.parent;bad_root[GROUP-1]^=1;
    assert!(local(seed,Snapshot{parent:&bad_root,..s1},b,&loc,t2).is_err());
    let mut bad_lcn=v1.clone();bad_lcn[i].lcn+=1;
    assert!(local(seed,Snapshot{pages:&bad_lcn,..s1},b,&loc,t2).is_err());
    assert!(local(seed,Snapshot{pages:&v1[..v1.len()-1],..s1},b,&loc,t2).is_err());
    let mut bad_up=upcase.to_vec();bad_up[2*97]^=1;
    assert!(local(seed,Snapshot{upcase:&bad_up,..s1},b,&loc,t2).is_err());
    let mut other=*v1[i].bytes;other[GROUP-100]^=1;
    let mut bad_selected=v1.clone();bad_selected[i]=Block{lcn,bytes:&other};
    assert!(local(seed,Snapshot{pages:&bad_selected,..s1},b,&loc,t2).is_err());
    if let Some(j)=(0..v1.len()).find(|&j|j!=i){
        let mut other=*v1[j].bytes;other[GROUP-100]^=1;
        let mut bad=v1.clone();bad[j]=Block{lcn:v1[j].lcn,bytes:&other};
        assert!(local(seed,Snapshot{pages:&bad,..s1},b,&loc,t2).is_err());
    }
    // A valid declared previous canonical revision with eligible terminal
    // tags, not an interrupted image. Both algorithms must freshly wrap.
    let mut terminal_t=c1.target;let at=b.file as usize%4*1024;
    retag(&mut terminal_t[at..at+1024],65534);
    let mut terminal_i=*v1[i].bytes;retag(&mut terminal_i,65534);
    let mut terminal_pages=v1.clone();terminal_pages[i]=Block{lcn,bytes:&terminal_i};
    let terminal=Snapshot{target:&terminal_t,pages:&terminal_pages,..s1};
    assert!(p::admit(seed,terminal,b).is_ok());
    let wrapped=local(seed,terminal,b,&loc,t2).unwrap();
    full_equal(&wrapped,&p::next(seed,terminal,b,t2).unwrap());
    assert_eq!(word(&wrapped.target[at..at+1024],word(&wrapped.target[at..at+1024],4)as usize),1);
    let idx=&wrapped.index.as_ref().unwrap().bytes;assert_eq!(word(idx,word(idx,4)as usize),1);
    // Same exact byte stream and independent oracle protocol as #81.
    eprintln!("external,{i},{lcn},{dup} keys={} pages={} depth={} re_admissions=2",first.keys,first.pages,first.depth);
    let mut out=io::stdout().lock();write(&mut out,s1);write(&mut out,s2);
}

