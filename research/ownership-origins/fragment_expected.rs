// SPDX-License-Identifier: GPL-2.0-only
// This laboratory profile has fixed complete origin spans. Every time an
// expected FILE is needed, reparse the supplied immutable native pair and
// compare its native coordinates, sizes and identities with the enrolled
// geometry. DATA selection itself carries no LBA.
#[path="native_origins.rs"] mod native_origins;
use self::pool_map as compact_ownership;
include!("origin_const.rs");
fn fragment_basis(v:&Volume)->Res<native_origins::Basis<'static>>{
    native_origins::Basis::new(v.geometry.volume_bytes/(B as u64),[ORIGIN_T,ORIGIN_R]).map_err(|_|EUCLEAN)
}
#[inline(never)]
fn fragment_seed(v:&Volume,rec:&mut [u8],owner:u64,seq:u16,side:usize)->Res<()>{
    fixup(rec)?;
    if u16_at(rec,22)?!=1||u64_at(rec,32)?!=0||owner<16||u64::from(u32_at(rec,44)?)!=owner||
       seq==0||u16_at(rec,16)?!=seq||u16_at(rec,18)?!=1||record_nlink(rec)?!=1{return Err(EUCLEAN);}
    let a=data_attr_observe(rec,|a|{
        if (a.kind==DATA&&a.named)||(!a.resident&&a.kind!=DATA){return Err(EOPNOTSUPP);} Ok(())
    })?.ok_or(EIO)?;
    if a.resident||a.named||a.flags!=0||u16_at(a.raw,34)?!=0{return Err(EOPNOTSUPP);}
    let (runs,size,init)=a.nonresident(v.geometry,false)?;
    let want=[ORIGIN_T,ORIGIN_R].get(side).copied().ok_or(EIO)?;
    if size!=[pool_map::N,pool_map::K][side] as u64*B as u64||init!=size||u64_at(a.raw,40)?!=size||
       runs.all()?.len()!=want.len(){return Err(EUCLEAN);}
    for (r,s) in runs.all()?.iter().zip(want){
        if r.logical!=s.vcn as u64*B as u64||r.disk!=s.lcn*B as u64||r.bytes!=s.pages as u64*B as u64{return Err(EUCLEAN);}
    }
    Ok(())
}
