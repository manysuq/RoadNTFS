// SPDX-License-Identifier: GPL-2.0-only
// S controls native layout version; every completed S OR F has its own DATA
// content epoch. Project the canonical target FILE's SI and USA from the
// authoritative content epoch without retagging the other owner's FILE.
#[no_mangle]
pub unsafe extern "C" fn rntfs_joint_content_file(state:*const c_void,owner:u64,seq:u16,
    epoch:u64,ticks:u64,physical:*const u64,n:usize,base:*const u8,groups:*mut u8,decoded:*mut u8)->i32{
    if state.is_null() || physical.is_null() || base.is_null() || groups.is_null() || decoded.is_null() ||
       !physical.is_aligned() || !state.cast::<Volume>().is_aligned() || !(1..=2).contains(&n) ||
       epoch>1_000_000 || (epoch==0)!=(ticks==0) || ticks>i64::MAX as u64{return EINVAL;}
    if epoch==0{return 0;}
    let run=||->Res<()>{
        let v=unsafe{state.cast::<Volume>().as_ref()}.ok_or(EINVAL)?;
        let p=unsafe{slice::from_raw_parts(physical,n)};let b=unsafe{slice::from_raw_parts(base,n*B)};
        let out=unsafe{slice::from_raw_parts_mut(groups,n*B)};let dec=unsafe{slice::from_raw_parts_mut(decoded,RS)};
        if v.geometry.record_size!=RS||v.geometry.sector!=512{return Err(EOPNOTSUPP);}
        let loc=mft_block(v,owner)?;let i=p.iter().position(|a|*a==loc.disk).ok_or(EUCLEAN)?;
        let off=i.checked_mul(B).and_then(|b|b.checked_add(loc.inner)).ok_or(OVERFLOW)?;
        let initial=b.get(off..off.checked_add(RS).ok_or(OVERFLOW)?).ok_or(EUCLEAN)?;
        if u16_at(initial,16)?!=seq||u64::from(u32_at(initial,44)?)!=owner{return Err(EUCLEAN);}
        let seed=u64::from(u16_at(initial,usize::from(u16_at(initial,4)?))?);
        if !(1..=65534).contains(&seed){return Err(EUCLEAN);}
        let rec=record_mut(v,loc,p,out)?;fixup(rec)?;
        if u16_at(rec,22)?!=1||u16_at(rec,16)?!=seq||u64::from(u32_at(rec,44)?)!=owner{return Err(EUCLEAN);}
        let si=namespace::times_write::si_location(rec,seq)?;let t=ticks.to_le_bytes();
        rec.get_mut(si+8..si+16).ok_or(EUCLEAN)?.copy_from_slice(&t);
        rec.get_mut(si+16..si+24).ok_or(EUCLEAN)?.copy_from_slice(&t);
        let usa=usize::from(u16_at(rec,4)?);let before=1+(seed-1+epoch-1)%65534;
        rec.get_mut(usa..usa+2).ok_or(EUCLEAN)?.copy_from_slice(&(before as u16).to_le_bytes());
        seal_usa(rec)?;dec.copy_from_slice(rec);fixup(dec)?;Ok(())
    };match run(){Ok(())=>0,Err(e)=>e}
}
