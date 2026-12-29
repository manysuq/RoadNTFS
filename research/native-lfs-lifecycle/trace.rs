// SPDX-License-Identifier: GPL-2.0-only
// Static pinned reference audit via stdin and a separate in-memory candidate
// codec comparison, never a replay or actual publication.
use native_lfs_wire::{Geometry,PAGE};
use native_lfs_lifecycle::*;
use std::io::{self,Read};
fn main(){
    let mut raw=Vec::new();io::stdin().take(2*1024*1024+1).read_to_end(&mut raw).unwrap();
    assert_eq!(raw.len(),2*1024*1024);let g=Geometry::new(raw.len() as u64).unwrap();
    let mut slots=Vec::new();
    for i in 0..g.pages(){
        slots.push(Slot::decode(g,i,&raw[i*PAGE..(i+1)*PAGE]).unwrap());
    }
    let cat=Catalogue::new(g,&slots).unwrap();
    let mut scratch=[0u8;MAX_RECORD];
    let m=Manifest::inspect(cat,&mut scratch).unwrap();
    println!("roots {} {} {}",m.oldest(),m.current(),m.target());
    for r in m.facts(){
        let c=r.coverage;
        println!("root {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {}",
            r.physical,r.oldest,r.current,r.checkpoint_start,r.records,r.checkpoint_tables,
            r.open_entries,r.name_entries,r.dirty_entries,r.transaction_entries,
            r.historical_open_links,r.internal_client_links,r.preceding_client_links,
            c.fragments,c.circular,c.tail2,c.tail3,c.unique_tail2,c.unique_tail3,
            c.target_fragments,c.target_missing2,c.target_missing3);
    }
    assert!(matches!(m.promotion_shape(3,0x3456,&mut scratch),Err(Error::NoCoverage)));
    let q=m.promotion_shape(2,0x3456,&mut scratch).unwrap();
    print!("candidate {} {} ",q.source_slot,q.logical_destination);
    // Exact independent comparison in stdout PIPE, not an output file. The
    // Python verifier never displays or saves these bytes.
    for b in q.bytes(){print!("{:02x}",b);}
    println!();
    for (i,t) in [Transition::OpenUninitialized,Transition::WriteTail,Transition::Promote,
        Transition::PublishRestart,Transition::Reclaim,Transition::CleanClose].into_iter().enumerate(){
        println!("blocked {} {}",i,m.publication_blockers(t));
    }
}

