// SPDX-License-Identifier: GPL-2.0-only
use native_si_restart_model::*;
const GOOD:Checked=Checked{completion:true,fence:true,errseq:true};
fn plan()->Plan{Plan::new(&fixture()).unwrap()}
fn phase1(p:&Plan)->(Runtime,Durable){
    let mut d=Durable::initial(p);let mut t=Runtime::new(p,&d.home,true).unwrap();
    d.log=*p.intent();t.observe(p,&d,GOOD).unwrap();(t,d)
}
fn phase2(p:&Plan)->(Runtime,Durable){
    let(mut t,mut d)=phase1(p);d.decision=Some(p.decision());t.observe(p,&d,GOOD).unwrap();(t,d)
}
#[test]
fn exact_file_bystanders_and_usa(){
    let p=plan();let a=decode_file(p.before()).unwrap();let b=decode_file(p.after()).unwrap();
    assert_eq!(&p.before()[1024..],&p.after()[1024..]);
    assert_eq!(&a[..8],&b[..8]);assert_ne!(&a[8..16],&b[8..16]);
    assert_eq!(&a[16..48],&b[16..48]);assert_eq!(&a[50..88],&b[50..88]);
    assert_eq!(&b[88..96],&NEXT_MTIME.to_le_bytes());assert_eq!(&b[96..104],&NEXT_CTIME.to_le_bytes());
    assert_eq!(&a[104..],&b[104..]);
    assert_eq!(decode_file(&mix(p.before(),p.after(),1)),Err(Error::Shape));
    assert_eq!(decode_file(&mix(p.before(),p.after(),2)),Err(Error::Shape));
    let mut bad=*p.before();bad[2000]^=1;assert!(Plan::new(&bad).is_err());
}
#[test]
fn codec_checks_and_no_mutation(){
    let p=plan();assert_eq!(&p.verify_intent(p.intent()).unwrap(),p.after());
    for i in [8,42,62,64,80,100,112,124,128,144,191,205,510,1022,4095]{
        let mut b=*p.intent();b[i]^=1;assert!(p.verify_intent(&b).is_err());
    }
    assert_eq!(&fixture(),p.before());
}
#[test]
fn checked_ack_order_and_terminal_errors(){
    let p=plan();assert!(Runtime::new(&p,p.before(),false).is_err());
    let mut early=Runtime::new(&p,p.before(),true).unwrap();
    assert!(!early.acknowledge());assert_eq!(early.phase(),Phase::Poisoned);
    let(mut t,mut d)=phase1(&p);assert!(!t.may_write_home());
    d.decision=Some(p.decision());t.observe(&p,&d,GOOD).unwrap();assert!(t.may_write_home());
    d.home=*p.after();t.observe(&p,&d,GOOD).unwrap();assert!(t.acknowledge());assert_eq!(t.phase(),Phase::Acked);
    assert!(!t.acknowledge());assert_eq!(t.phase(),Phase::Acked);
}
#[test]
fn wrong_phase_or_predecessor_cannot_authorize_home(){
    let p=plan();
    let mut d=Durable::initial(&p);let mut t=Runtime::new(&p,&d.home,true).unwrap();
    d.log=*p.intent();d.decision=Some(p.decision());
    assert!(t.observe(&p,&d,GOOD).is_err());assert!(!t.may_write_home());
    let(mut t,mut d)=phase1(&p);d.decision=Some(p.decision());d.home=*p.after();
    assert!(t.observe(&p,&d,GOOD).is_err());assert!(!t.acknowledge());
    let(mut t,mut d)=phase2(&p);d.home=mix(p.before(),p.after(),1);
    assert!(t.observe(&p,&d,GOOD).is_err());assert_eq!(t.phase(),Phase::Poisoned);
}
#[test]
fn failed_fence_with_persisted_bytes_is_not_ack(){
    let p=plan();let(mut t,mut d)=phase2(&p);d.home=*p.after();
    assert!(t.observe(&p,&d,Checked{completion:true,fence:false,errseq:true}).is_err());
    assert!(!t.acknowledge());assert_eq!(restart(&p,&d).unwrap().kind,RecoveryKind::Already);
    assert!(t.observe(&p,&d,GOOD).is_err());assert_eq!(t.phase(),Phase::Poisoned);
}
#[test]
fn restart_authority_wrong_and_undecided(){
    let p=plan();let mut d=Durable::initial(&p);
    assert_eq!(restart(&p,&d).unwrap().kind,RecoveryKind::Old);
    d.home=*p.after();assert!(restart(&p,&d).is_err());
    d.home=*p.before();d.decision=Some(p.decision());assert!(restart(&p,&d).is_err());
    d.log=*p.intent();let mut wrong=p.decision();wrong.file_reference^=1;d.decision=Some(wrong);
    assert!(restart(&p,&d).is_err());d.decision=Some(p.decision());
    let x=restart(&p,&d).unwrap();assert_eq!(x.kind,RecoveryKind::Redo);assert_eq!(&x.exact,p.after());
    d.home=x.exact;assert_eq!(restart(&p,&d).unwrap().kind,RecoveryKind::Already);
}
#[test]
fn all_home_and_log_sector_cuts(){
    let p=plan();for m in 0..=255u8{
        let mut d=Durable::initial(&p);d.log=mix(&d.log,p.intent(),m);
        assert_eq!(restart(&p,&d).unwrap().kind,RecoveryKind::Old);
        d.decision=Some(p.decision());
        assert_eq!(restart(&p,&d).is_ok(),m==255);
        d.log=*p.intent();d.home=mix(p.before(),p.after(),m);
        assert_eq!(&restart(&p,&d).unwrap().exact,p.after());
        let next=mix(&d.home,p.after(),255);d.home=next;
        assert_eq!(restart(&p,&d).unwrap().kind,RecoveryKind::Already);
    }
}
#[test]
fn structurally_valid_reprotected_foreign_intents_refused(){
    use native_lfs_wire::{protect,unprotect,Magic,ActionHeader,RecordHeader,Geometry};
    let p=plan();let g=Geometry::new(2*1024*1024).unwrap();
    let raw=unprotect(p.intent(),Magic::Record).unwrap();
    // Wrong valid action LCN: native shape decodes, but not its authority.
    let mut b=raw;b[144..152].copy_from_slice(&21i64.to_le_bytes());
    assert_eq!(ActionHeader::decode(&b[112..232]).unwrap().lcn(&b[112..232],0),Ok(21));
    let reprotected=protect(&b,Magic::Record,0x3456).unwrap();
    assert!(p.verify_intent(&reprotected).is_err());
    // Wrong valid header transaction slot.
    b=raw;b[100..104].copy_from_slice(&64u32.to_le_bytes());
    assert_eq!(RecordHeader::decode(&b[64..],g).unwrap().transaction,64);
    assert!(p.verify_intent(&protect(&b,Magic::Record,0x3456).unwrap()).is_err());
    // Permissible native length, but non-timestamp redo byte differs.
    b=raw;b[168]^=1;assert!(ActionHeader::decode(&b[112..232]).is_ok());
    assert!(p.verify_intent(&protect(&b,Magic::Record,0x3456).unwrap()).is_err());
    // A valid alternative USA tag is not the expected complete record.
    assert!(p.verify_intent(&protect(&raw,Magic::Record,0x3457).unwrap()).is_err());
}
