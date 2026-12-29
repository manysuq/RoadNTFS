// SPDX-License-Identifier: GPL-2.0-only
// Only standalone in-memory structures and static parser checks; no device,
// filesystem image mutation, replay, interruption or durability tests.
use native_lfs_wire::{self as wire,Geometry,Location,Magic,Restart,Checkpoint,RecordPage,PagePlace,
    RecordHeader,PAGE,DATA_OFF};
use native_lfs_lifecycle::*;

fn fixture(conflicting_declaration:bool)->Vec<Slot>{
    let g=Geometry::new(64*PAGE as u64).unwrap();
    let l=|off|g.encode(Location{seq:2,page:10,offset:off}).unwrap();
    let a=l(64);let old=l(152);let newest=l(312);
    let cp_old=Checkpoint{start:a,table_lsns:[0;4],table_lengths:[0;4],
        usn_restart_offset:0,last_lsn:0,cluster_bytes:4096,reserved:0,usn_reference:0,
        usn_base:0,oldest:a};
    let cp_new=Checkpoint{start:old,oldest:old,..cp_old};
    let mut prefix=[0u8;PAGE];
    let h=RecordHeader{lsn:a,prev:0,undo_next:0,client_len:40,client_sequence:0,
        client_index:0,record_type:1,transaction:24,flags:0};
    h.encode(&mut prefix[64..],g).unwrap();
    let old_header=RecordHeader{lsn:old,client_len:112,record_type:2,transaction:0,..h};
    old_header.encode(&mut prefix[152..],g).unwrap();
    cp_old.encode(&mut prefix[200..312],g,old).unwrap();
    let mut earlier=prefix;
    // Two separately declared, structurally encoded copies can disagree.
    // This is a static parser-input case, NOT a cut or IO failure simulation.
    if conflicting_declaration{earlier[112]=9;}
    let mut later=prefix;
    let new_header=RecordHeader{lsn:newest,..old_header};
    new_header.encode(&mut later[312..],g).unwrap();
    cp_new.encode(&mut later[360..472],g,newest).unwrap();
    let t2=RecordPage{place:PagePlace::Tail{physical:2,destination:10},
        last_or_destination:10*PAGE as u64,flags:1,count:1,position:1,next_offset:472,last_end_lsn:newest};
    let t3=RecordPage{place:PagePlace::Tail{physical:3,destination:10},
        next_offset:312,last_end_lsn:old,..t2};
    t2.encode(&mut later,g).unwrap();t3.encode(&mut earlier,g).unwrap();
    let mut contents=Vec::new();
    for i in 0..g.pages(){
        let raw=match i{
            0|1=>{
                let mut b=[0u8;PAGE];
                let (current,oldest)=if i==0{(newest,old)}else{(old,a)};
                let r=Restart{chkdsk_lsn:0,current,free:u16::MAX,in_use:0,flags:0,
                    seq_bits:g.seq_bits(),log_bytes:g.bytes(),last_client_len:112,revision:1,
                    client_oldest:oldest,client_restart:current,client_sequence:0};
                r.encode(&mut b,g).unwrap();wire::protect(&b,Magic::Restart,17).unwrap()
            }
            2=>wire::protect(&later,Magic::Record,19).unwrap(),
            3=>wire::protect(&earlier,Magic::Record,21).unwrap(),
            _=>[255u8;PAGE],
        };
        contents.push(Slot::decode(g,i,&raw).unwrap());
    }
    contents
}

#[test]
fn both_root_forward_intervals_and_shared_tail(){
    let g=Geometry::new(64*PAGE as u64).unwrap();let slots=fixture(false);
    let mut scratch=[0u8;MAX_RECORD];
    let m=Manifest::inspect(Catalogue::new(g,&slots).unwrap(),&mut scratch).unwrap();
    let [a,b]=m.facts();
    assert_eq!((a.records,b.records),(2,2));
    assert_eq!((a.coverage.tail2,a.coverage.tail3),(2,1));
    assert_eq!((a.coverage.unique_tail2,a.coverage.target_missing3),(1,1));
    assert_eq!((b.coverage.tail2,b.coverage.tail3),(2,2));
    assert_eq!(b.coverage.unique_tail2,0);
    assert_eq!(m.target(),10);
    assert_eq!(m.oldest(),g.encode(Location{seq:2,page:10,offset:64}).unwrap());
}
#[test]
fn exact_candidate_shape_does_not_authorize_promotion(){
    let g=Geometry::new(64*PAGE as u64).unwrap();let slots=fixture(false);
    let mut scratch=[0u8;MAX_RECORD];
    let m=Manifest::inspect(Catalogue::new(g,&slots).unwrap(),&mut scratch).unwrap();
    let candidate=m.promotion_shape(2,0x3456,&mut scratch).unwrap();
    assert_eq!((candidate.source_slot,candidate.logical_destination),(2,10));
    let native=wire::unprotect(candidate.bytes(),Magic::Record).unwrap();
    let r=RecordPage::decode(&native,10,g).unwrap();
    assert_eq!(r.place,PagePlace::Circular{physical:10});
    assert_eq!(r.last_or_destination,m.current());
    assert_eq!(r.last_end_lsn,m.current());
    assert_eq!(r.next_offset,472);
    assert_eq!(r.flags,1);
    let h=RecordHeader::decode(&native[312..],g).unwrap();
    assert_eq!(h.lsn,m.current());
    assert_eq!(RecordHeader::decode(&native[DATA_OFF..],g).unwrap().lsn,m.oldest());
    let cp=Checkpoint::decode(&native[360..472],g,m.current()).unwrap();
    assert_eq!(cp.start,g.encode(Location{seq:2,page:10,offset:152}).unwrap());
    assert!(matches!(m.promotion_shape(3,0x3456,&mut scratch),Err(Error::NoCoverage)));
    assert!(matches!(m.promotion_shape(2,0,&mut scratch),Err(Error::Wire)));
    let blockers=m.publication_blockers(Transition::Promote);
    assert_eq!(blockers& (ORDER_UNKNOWN|DURABILITY_UNKNOWN|TAIL_PROTOCOL_UNKNOWN|BOTH_ROOTS_HELD),
               ORDER_UNKNOWN|DURABILITY_UNKNOWN|TAIL_PROTOCOL_UNKNOWN|BOTH_ROOTS_HELD);
}
#[test]
fn independent_descriptions_must_agree(){
    let g=Geometry::new(64*PAGE as u64).unwrap();let slots=fixture(true);
    let c=Catalogue::new(g,&slots).unwrap();let mut b=[0u8;MAX_RECORD];
    assert!(matches!(Manifest::inspect(c,&mut b),Err(Error::Conflict)));
}
#[test]
fn full_catalogue_required_no_inferred_empty_page(){
    let g=Geometry::new(64*PAGE as u64).unwrap();let mut slots=fixture(false);
    assert!(matches!(Catalogue::new(g,&slots[..63]),Err(Error::Geometry)));
    slots.swap(2,3);
    assert!(matches!(Catalogue::new(g,&slots),Err(Error::Geometry)));
}
#[test]
fn no_gate_can_be_turned_into_permission(){
    let g=Geometry::new(64*PAGE as u64).unwrap();let slots=fixture(false);
    let mut scratch=[0u8;MAX_RECORD];
    let m=Manifest::inspect(Catalogue::new(g,&slots).unwrap(),&mut scratch).unwrap();
    for t in [Transition::OpenUninitialized,Transition::WriteTail,Transition::Promote,
              Transition::PublishRestart,Transition::Reclaim,Transition::CleanClose]{
        let b=m.publication_blockers(t);
        assert_eq!(b&(ORDER_UNKNOWN|DURABILITY_UNKNOWN),ORDER_UNKNOWN|DURABILITY_UNKNOWN);
    }
    assert_ne!(m.publication_blockers(Transition::CleanClose)&VOLUME_CLOSE_UNKNOWN,0);
    assert_ne!(m.publication_blockers(Transition::CleanClose)&TRANSACTION_PROTOCOL_UNKNOWN,0);
    assert_ne!(m.publication_blockers(Transition::Reclaim)&RETENTION_ADVANCE_UNKNOWN,0);
    assert_eq!(m.publication_blockers(Transition::CleanClose)&DIRTY_REFERENCES,0);
}

