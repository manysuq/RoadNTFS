// SPDX-License-Identifier: GPL-2.0-only
// Test exact same root-only actual producer in V1 stage and V2 stage.
#[path="direct_native/lib.rs"] mod native;
use native::{GROUP,Times,parent::*};
use std::{env,fs,io::{self,Write}};
fn q(raw:&[u8],pos:&mut usize)->u64{let r=u64::from_le_bytes(raw[*pos..*pos+8].try_into().unwrap());*pos+=8;r}
fn main(){
    let args:Vec<_>=env::args().collect();let raw=fs::read(&args[1]).unwrap();let mut at=0;
    let b=Binding{file:q(&raw,&mut at) as u32,file_seq:q(&raw,&mut at) as u16,
        parent:q(&raw,&mut at) as u32,parent_seq:q(&raw,&mut at) as u16,volume_clusters:q(&raw,&mut at)};
    let n=q(&raw,&mut at)as usize;
    let seed_target:&[u8;GROUP]=raw[at..at+GROUP].try_into().unwrap();at+=GROUP;
    let parent:&[u8;GROUP]=raw[at..at+GROUP].try_into().unwrap();at+=GROUP;
    let up=&raw[at..at+131072];at+=131072;
    let mut pages=Vec::new();
    for _ in 0..n{let lcn=q(&raw,&mut at);let bytes=raw[at..at+GROUP].try_into().unwrap();at+=GROUP;pages.push(Block{lcn,bytes});}
    assert_eq!(at,raw.len());
    let seed=Snapshot{target:seed_target,parent,pages:&pages,upcase:up};
    let mut w=Box::new(Workspace::EMPTY);let loc=locate_in(seed,seed,b,&mut w).unwrap();
    assert!(loc.is_bound_to(b));
    let(node,lcn,dup)=loc.location();
    let proof=IndexProof::bind(pages[node].bytes,node,dup).unwrap();
    let file=RawFileProof::bind(seed_target,seed_target,&loc,&mut w).unwrap();
    let tape=bind_index_tape(&loc,&proof,&file,pages[node].bytes,pages[node].bytes).unwrap();
    let mut tf=*seed_target;let mut leaf=*pages[node].bytes;let mut output=io::stdout().lock();
    for i in [1u64,5]{
        let t=Times{mtime:135000000000000000+i,ctime:135000000000000001+i};
        let mut current=pages.clone();current[node]=Block{lcn,bytes:&leaf};
        let snap=Snapshot{target:&tf,parent,pages:&current,upcase:up};
        let mut old=Box::new(CandidateSlots::EMPTY);next_in(seed,snap,b,t,&mut w,&mut old).unwrap();
        let mut a=[0;GROUP];let mut z=[0;GROUP];
        next_compiled_pages(&loc,&proof,&file,&tape,seed_target,&tf,pages[node].bytes,&leaf,t,&mut a,&mut z).unwrap();
        assert_eq!(old.selected,Some((node,lcn)));assert_eq!(a,old.target);assert_eq!(z,old.index);assert_eq!(old.parent,*parent);
        tf=a;leaf=z;output.write_all(&tf).unwrap();output.write_all(parent).unwrap();
        for(j,p)in pages.iter().enumerate(){output.write_all(if j==node{&leaf}else{p.bytes}).unwrap();}
    }
}
