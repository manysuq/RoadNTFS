// SPDX-License-Identifier: GPL-2.0-only
// Hypothetical arithmetic only; no media, replay, durability or failures.
use native_lfs_fresh_budget::{estimate,Error,OpaqueLengths};
use native_lfs_placement::{EndPolicy,Error as PlacementError,PayloadSpec,Retention,Root};
use native_lfs_wire::{Geometry,Location,Restart,Checkpoint,PAGE,DATA_OFF};

fn g()->Geometry{Geometry::new(64*PAGE as u64).unwrap()}
fn loc(seq:u64,page:usize,offset:usize)->Location{Location{seq,page,offset}}
fn lsn(seq:u64,page:usize,offset:usize)->u64{g().encode(loc(seq,page,offset)).unwrap()}
fn root(oldest:u64,current:u64,start:u64)->Root{
    let g=g();
    Root{restart:Restart{chkdsk_lsn:0,current,free:u16::MAX,in_use:0,flags:0,
        seq_bits:g.seq_bits(),log_bytes:g.bytes(),last_client_len:112,revision:1,
        client_oldest:oldest,client_restart:current,client_sequence:0},
        checkpoint:Checkpoint{start,oldest,table_lsns:[0;4],table_lengths:[0;4],
            usn_restart_offset:0,last_lsn:0,cluster_bytes:4096,reserved:0,usn_reference:0,usn_base:0},
        checkpoint_lsn:current}
}
fn retained(frontier:usize,head:usize)->Retention{
    let old=lsn(2,frontier,64);
    Retention::from_both_active_roots(g(),
        [root(old,lsn(2,head-1,64),old),
         root(lsn(2,head-1,64),lsn(2,head,64),lsn(2,head-1,64))],&[]).unwrap()
}
// Illustrative opaque sizes only, not a byte-valid NTFS transaction.
const SIZES:OpaqueLengths<'static>=OpaqueLengths{
    intent:&[104,120],decision:&[40],contingency:&[80,40],checkpoint:&[112]};

#[test]
fn reserves_all_phases_without_publishing_or_advancing_root(){
    let r=retained(4,59);
    let b=estimate(r,SIZES).unwrap();
    assert_eq!(b.first_lsn,lsn(2,60,DATA_OFF));
    assert_eq!((b.ordinary_pages,b.reserved_pages,b.spare_after_reservation),(3,4,0));
    assert_eq!(b.ordinary_end_lsn,lsn(2,63,64));
    assert_eq!(b.reservation_end_lsn,lsn(3,4,64));
    assert_eq!(r.oldest(),lsn(2,4,64));
    assert_eq!(r.latest_current(),lsn(2,59,64));
}
#[test]
fn reject_when_nominal_three_pages_fit_but_escrow_does_not(){
    let r=retained(4,60);
    let start=r.start(EndPolicy::Seal).unwrap();
    assert_eq!(start.remaining_pages(),Ok(3));
    let ordinary=start.reserve_batch(&[
        PayloadSpec{client_bytes:104,policy:EndPolicy::Pack},
        PayloadSpec{client_bytes:120,policy:EndPolicy::Seal},
        PayloadSpec{client_bytes:40,policy:EndPolicy::Seal},
        PayloadSpec{client_bytes:112,policy:EndPolicy::Seal}
    ]).unwrap();
    assert_eq!(ordinary.remaining_next,0);
    assert_eq!(estimate(r,SIZES),Err(Error::Placement(PlacementError::Full)));
}
#[test]
fn a_wrap_reserves_only_unheld_circular_pages(){
    let r=retained(8,63);
    let b=estimate(r,SIZES).unwrap();
    assert_eq!(b.first_lsn,lsn(3,4,64));
    assert_eq!(b.reservation_end_lsn,lsn(3,8,64));
    assert_eq!(b.spare_after_reservation,0);
}
#[test]
fn additional_unresolved_record_can_deny_capacity(){
    let r=Retention::from_both_active_roots(g(),[
        root(lsn(2,8,64),lsn(2,62,64),lsn(2,8,64)),
        root(lsn(2,62,64),lsn(2,63,64),lsn(2,62,64))
    ],&[lsn(2,7,64)]).unwrap();
    assert_eq!(estimate(r,SIZES),Err(Error::Placement(PlacementError::Full)));
}
#[test]
fn require_each_named_phase_and_bound_to_one_page(){
    let r=retained(4,11);
    for s in [OpaqueLengths{intent:&[],..SIZES},OpaqueLengths{decision:&[],..SIZES},
              OpaqueLengths{contingency:&[],..SIZES},OpaqueLengths{checkpoint:&[],..SIZES}]{
        assert_eq!(estimate(r,s),Err(Error::EmptyPhase));
    }
    assert!(matches!(estimate(r,OpaqueLengths{intent:&[0],..SIZES}),Err(Error::Placement(_))));
    assert!(estimate(r,OpaqueLengths{intent:&[3984],..SIZES}).is_ok());
    assert_eq!(estimate(r,OpaqueLengths{intent:&[3985],..SIZES}),Err(Error::CrossesPage));
    assert_eq!(estimate(r,OpaqueLengths{intent:&[3984,8],..SIZES}),Err(Error::CrossesPage));
    assert!(estimate(r,OpaqueLengths{intent:&[1968,1968],..SIZES}).is_ok());
    assert_eq!(estimate(r,OpaqueLengths{intent:&[1969,1968],..SIZES}),Err(Error::CrossesPage));
}
#[test]
fn independent_small_ring_count_oracle(){
    let mut cases=0;
    for oldest in 4..=58 {
        for head in (oldest+2)..=63 {
            // 60 circular pages, retained inclusive through head.
            let expected=60-(head-oldest+1);
            let r=retained(oldest,head);
            let ans=estimate(r,SIZES);
            if expected>=4 {
                let b=ans.unwrap();
                assert_eq!(b.spare_after_reservation,expected-4);
                let mut slots=Vec::new();
                let mut p=head+1;
                for _ in 0..4 {
                    if p==64{p=4}
                    assert!(p<oldest||p>head);
                    assert!(!slots.contains(&p));
                    slots.push(p);p+=1;
                }
            }else{
                assert_eq!(ans,Err(Error::Placement(PlacementError::Full)));
            }
            cases+=1;
        }
    }
    assert_eq!(cases,1705);
}
