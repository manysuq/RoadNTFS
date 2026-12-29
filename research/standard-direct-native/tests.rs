// SPDX-License-Identifier: GPL-2.0-only
// Static synthetic FILE declarations, no storage operations.
use standard_direct_native::{self as direct,Error,Times,GROUP};
const REC:usize=1024;
fn w16(b:&mut[u8],i:usize,x:u16){b[i..i+2].copy_from_slice(&x.to_le_bytes());}
fn w32(b:&mut[u8],i:usize,x:u32){b[i..i+4].copy_from_slice(&x.to_le_bytes());}
fn w64(b:&mut[u8],i:usize,x:u64){b[i..i+8].copy_from_slice(&x.to_le_bytes());}
fn r16(b:&[u8],i:usize)->u16{u16::from_le_bytes(b[i..i+2].try_into().unwrap())}
fn r64(b:&[u8],i:usize)->u64{u64::from_le_bytes(b[i..i+8].try_into().unwrap())}

fn header(id:u32,tag:u16,used:u32)->[u8;REC]{
    let mut r=[0u8;REC];r[..4].copy_from_slice(b"FILE");
    w16(&mut r,4,48);w16(&mut r,6,3);w64(&mut r,8,7);
    w16(&mut r,16,1);w16(&mut r,18,1);w16(&mut r,20,56);w16(&mut r,22,1);
    w32(&mut r,24,used);w32(&mut r,28,1024);w32(&mut r,44,id);
    w16(&mut r,48,tag);w16(&mut r,50,0x1234);w16(&mut r,52,0xabcd);
    w16(&mut r,510,tag);w16(&mut r,1022,tag);r
}
fn user_file(id:u32,tag:u16)->[u8;GROUP]{
    let mut r=header(id,tag,208);
    // 48-byte resident SI; a 72-byte allocated DATA attribute.
    w32(&mut r,56,0x10);w32(&mut r,60,72);w32(&mut r,72,48);w16(&mut r,76,24);
    for (i,t) in [10,20,30,40].into_iter().enumerate(){w64(&mut r,80+8*i,t)}
    w32(&mut r,128,0x80);w32(&mut r,132,72);r[136]=1;w64(&mut r,152,1);
    w16(&mut r,160,64);for p in [168,176,184]{w64(&mut r,p,8192)}
    r[192..196].copy_from_slice(&[0x11,2,20,0]);w32(&mut r,200,u32::MAX);
    // Shaped collateral bytes, treated as exact pinned bystanders.
    let mut g=[0xa5;GROUP];let at=id as usize%4*REC;
    g[at..at+REC].copy_from_slice(&r);g
}
fn volume_file(tag:u16)->[u8;GROUP]{
    let mut r=header(3,tag,104);
    w32(&mut r,56,0x70);w32(&mut r,60,40);w32(&mut r,72,12);w16(&mut r,76,24);
    r[88..90].copy_from_slice(&[3,1]);w32(&mut r,96,u32::MAX);
    let mut g=[0x5a;GROUP];g[3*REC..].copy_from_slice(&r);g
}
#[test]
fn si_exact_bytes_and_reopen(){
    let seed=user_file(65,13);let t=Times{mtime:987654,ctime:987655};
    assert_eq!(direct::check_si(&seed,&seed,65,1),Ok(Times{mtime:20,ctime:30}));
    let next=direct::next_si(&seed,&seed,65,1,t).unwrap();
    let mut expected=seed;
    w64(&mut expected,REC+88,t.mtime);w64(&mut expected,REC+96,t.ctime);
    for off in [48,510,1022]{w16(&mut expected,REC+off,14)}
    assert_eq!(next,expected);
    assert_eq!(direct::check_si(&seed,&next,65,1),Ok(t));
    assert_eq!(r64(&next,REC+8),7);
    let again=direct::next_si(&seed,&next,65,1,Times{mtime:5,ctime:6}).unwrap();
    assert_eq!(r16(&again,REC+48),15);
    assert_eq!(direct::check_si(&seed,&again,65,1),Ok(Times{mtime:5,ctime:6}));
}
#[test]
fn guard_pair_set_and_fresh_clear_without_seed_rollback(){
    let seed=volume_file(42);
    direct::check_guard(&seed,&seed,&seed,false).unwrap();
    let dirty=direct::next_guard(&seed,&seed,&seed,false).unwrap();
    let mut expected=seed;
    w16(&mut expected,3*REC+90,1);
    for off in [48,510,1022]{w16(&mut expected,3*REC+off,43)}
    assert_eq!(dirty,expected);
    assert_eq!(direct::check_guard(&seed,&dirty,&dirty,false),Err(Error::State));
    direct::check_guard(&seed,&dirty,&dirty,true).unwrap();
    let clean=direct::next_guard(&seed,&dirty,&dirty,true).unwrap();
    for off in [48,510,1022]{w16(&mut expected,3*REC+off,44)}
    w16(&mut expected,3*REC+90,0);
    assert_eq!(clean,expected);assert_ne!(clean,seed);
    direct::check_guard(&seed,&clean,&clean,false).unwrap();
    assert_eq!(direct::next_guard(&seed,&seed,&dirty,false),Err(Error::Changed));
}
#[test]
fn no_hidden_nonselected_byte_mask(){
    let seed=user_file(64,7);
    let good=direct::next_si(&seed,&seed,64,1,Times{mtime:160,ctime:161}).unwrap();
    // Independently declared static non-matching metadata shapes.
    for at in [8,20,24,32,44,50,52,80,104,112,168,192,509,1024,4095]{
        let mut other=good;other[at]^=1;
        assert!(direct::check_si(&seed,&other,64,1).is_err(),"unexpected byte allowed at {at}");
    }
    assert!(matches!(direct::check_si(&seed,&good,64,2),Err(Error::Identity)));
    let mut unsupported=seed;w64(&mut unsupported,184,4096);
    assert_eq!(direct::check_si(&unsupported,&unsupported,64,1),Err(Error::Unsupported));
    assert_eq!(direct::next_si(&seed,&seed,64,1,Times{mtime:u64::MAX,ctime:0}),Err(Error::Shape));
}
#[test]
fn tag_transition_wrap_and_valid_trailers(){
    let seed=user_file(64,65534);
    let next=direct::next_si(&seed,&seed,64,1,Times{mtime:20,ctime:30}).unwrap();
    for off in [48,510,1022]{assert_eq!(r16(&next,off),1);}
    assert_eq!(r16(&next,50),0x1234);
    assert_eq!(r16(&next,52),0xabcd);
    assert_eq!(direct::check_si(&seed,&next,64,1),Ok(Times{mtime:20,ctime:30}));
}
#[test]
fn reject_unsupported_dirty_bits_and_guard_collateral(){
    let seed=volume_file(11);
    let mut weird=seed;w16(&mut weird,3*REC+90,2);
    assert_eq!(direct::check_guard(&seed,&weird,&weird,false),Err(Error::State));
    assert_eq!(direct::check_guard(&weird,&weird,&weird,true),Err(Error::State));
    let mut other=seed;other[REC+44]^=1;
    assert_eq!(direct::check_guard(&seed,&other,&other,false),Err(Error::Changed));
    let mut other=seed;other[3*REC+8]^=1;
    assert_eq!(direct::check_guard(&seed,&other,&other,false),Err(Error::Changed));
}
#[test]
fn all_eligible_usa_generations_advance_and_keep_collateral(){
    for tag in 1..=65534u16{
        let seed=user_file(64,tag);
        let b=direct::next_si(&seed,&seed,64,1,Times{mtime:43,ctime:44}).unwrap();
        let wanted=if tag==65534{1}else{tag+1};
        assert_eq!([r16(&b,48),r16(&b,510),r16(&b,1022)],[wanted;3]);
        assert_eq!(b[REC..],seed[REC..]);
    }
}
