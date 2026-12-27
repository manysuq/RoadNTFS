// SPDX-License-Identifier: GPL-2.0-only
//! Fixture-lab only. Derive a bounded two-owner mapping transfer from the
//! real Rust Volume/MFT parser; no writes, and no caller-selected homes.
//! Both records are independently inspected before mutation of the caller's
//! private full-block copies. C compares output to its immutable fixture
//! witness before any DATA or decision is submitted.
use super::*;

const B: usize = 4096;
const RS: usize = 1024;

#[derive(Clone, Copy)]
struct Plain {
    disk: u64,
    bytes: u64,
    pair_at: usize,
    pair_len: usize,
}

#[inline(never)]
fn inspect(v: &Volume, record: &mut [u8], owner: u64, sequence: u16) -> Res<Plain> {
    fixup(record)?;
    if !matches!(u16_at(record, 22)?, 1)
        || u64_at(record,32)? != 0
        || owner < 16 || u64::from(u32_at(record,44)?) != owner
        || sequence == 0 || u16_at(record,16)? != sequence
        || u16_at(record,18)? != 1 || record_nlink(record)? != 1 {
        return Err(EUCLEAN);
    }
    let a = data_attr_observe(record, |a| {
        if a.kind == DATA && a.named { return Err(EOPNOTSUPP); }
        if !a.resident && a.kind != DATA { return Err(EOPNOTSUPP); }
        Ok(())
    })?.ok_or(EIO)?;
    if a.resident || a.named || a.flags != 0 || u16_at(a.raw,34)? != 0 {
        return Err(EOPNOTSUPP);
    }
    let (runs, size, initialized) = a.nonresident(v.geometry,false)?;
    let [r] = runs.all()? else {return Err(EOPNOTSUPP);};
    if r.logical != 0 || r.disk == SPARSE || r.bytes == 0
        || r.bytes != size || size != initialized || size != u64_at(a.raw,40)?
        || r.disk % B as u64 != 0 || size % B as u64 != 0 {
        return Err(EOPNOTSUPP);
    }
    let offset = usize::from(u16_at(a.raw,32)?);
    let at = (a.raw.as_ptr() as usize).checked_sub(record.as_ptr() as usize).ok_or(EIO)?;
    let pair_at = at.checked_add(offset).ok_or(OVERFLOW)?;
    let pair_len = a.raw.len().checked_sub(offset).ok_or(EIO)?;
    bytes(record,pair_at,pair_len)?;
    Ok(Plain{disk:r.disk,bytes:size,pair_at,pair_len})
}
fn positive_width(n: u64) -> Res<usize> {
    if n==0 {return Err(EINVAL);}
    // NTFS mapping pairs must encode positive run length and positive first
    // LCN without a sign bit set. e.g. 200 -> c8 00, not c8.
    (1..=8).find(|width| n >> (width*8-1) == 0).ok_or(OVERFLOW)
}
fn patch(record: &mut [u8], old: Plain, peer: Plain) -> Res<()> {
    if old.bytes != peer.bytes || peer.disk%B as u64!=0 {return Err(EUCLEAN);}
    let length=old.bytes/(B as u64);let lcn=peer.disk/(B as u64);
    let ln=positive_width(length)?;let dn=positive_width(lcn)?;
    let required=ln.checked_add(dn).and_then(|n|n.checked_add(2)).ok_or(OVERFLOW)?;
    if required>old.pair_len{return Err(EOPNOTSUPP);}
    let p=record.get_mut(old.pair_at..old.pair_at.checked_add(old.pair_len).ok_or(OVERFLOW)?).ok_or(EIO)?;
    p.fill(0);
    *p.first_mut().ok_or(EIO)?=u8::try_from((dn<<4)|ln).map_err(|_|OVERFLOW)?;
    p.get_mut(1..1+ln).ok_or(EIO)?.copy_from_slice(length.to_le_bytes().get(..ln).ok_or(EIO)?);
    p.get_mut(1+ln..1+ln+dn).ok_or(EIO)?.copy_from_slice(lcn.to_le_bytes().get(..dn).ok_or(EIO)?);
    Ok(())
}
fn record_mut<'a>(v:&Volume, block:MftBlock, plan:&[u64], groups:&'a mut [u8])->Res<&'a mut [u8]>{
    let i=plan.iter().position(|p|*p==block.disk).ok_or(EIO)?;
    block_record(v,block,groups.get_mut(i*B..(i+1)*B).ok_or(EIO)?)
}
fn build(ctx:*mut c_void,v:&Volume,owners:[u64;2],seq:[u16;2],
         expected:u64,plan:&mut [u64;2],groups:&mut [u8],decoded:&mut [u8])->Res<usize> {
    if owners[0]==owners[1]||expected==0||expected%B as u64!=0
       ||v.geometry.sector!=512||v.geometry.cluster!=B as u64||v.geometry.record_size!=RS
       ||groups.len()!=2*B||decoded.len()!=RS||v.requires_ro(){return Err(EOPNOTSUPP);}
    let blocks=[mft_block(v,owners[0])?,mft_block(v,owners[1])?];
    if blocks[0]==blocks[1] {return Err(EUCLEAN);}
    plan[0]=blocks[0].disk.min(blocks[1].disk);
    plan[1]=blocks[0].disk.max(blocks[1].disk);
    let count=if plan[0]==plan[1]{plan[1]=0;1}else{2};
    let p=plan.get(..count).ok_or(EIO)?;
    for (i,d) in p.iter().enumerate(){
        disk_read(ctx,v.geometry.volume_bytes,*d,groups.get_mut(i*B..(i+1)*B).ok_or(EIO)?)?;
    }
    // Both records can live in one buffer. Never create overlapping Rust
    // mutable borrows or independently patch stale copies of the shared block.
    let a=inspect(v,record_mut(v,blocks[0],p,groups)?,owners[0],seq[0])?;
    let b=inspect(v,record_mut(v,blocks[1],p,groups)?,owners[1],seq[1])?;
    if a.bytes!=expected||b.bytes!=expected||
       (a.disk<b.disk.checked_add(b.bytes).ok_or(OVERFLOW)?&&b.disk<a.disk.checked_add(a.bytes).ok_or(OVERFLOW)?){
        return Err(EUCLEAN);
    }
    for (i,(old,peer)) in [(a,b),(b,a)].into_iter().enumerate(){
        let rec=record_mut(v,blocks[i],p,groups)?;
        patch(rec,old,peer)?;
        // Independently decode the rewritten record through the normal
        // NTFS parser, not merely our own bytes/pair encoder.
        let attr=data_attr(rec)?.ok_or(EIO)?;
        let (runs,size,init)=attr.nonresident(v.geometry,false)?;
        let [r]=runs.all()? else{return Err(EUCLEAN);};
        if r.disk!=peer.disk||r.logical!=0||r.bytes!=peer.bytes||size!=expected||init!=expected{
            return Err(EUCLEAN);
        }
        // Save raw sealed group with correct USA, and normal fixed-up
        // record for the existing cache_file_checked_record ABI.
        seal_usa(rec)?;
        if i==0 {
            decoded.copy_from_slice(rec);
            fixup(decoded)?;
        }
    }
    Ok(count)
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_swap_build_groups(ctx:*mut c_void,state:*const c_void,
    target:u64,target_seq:u16,reserved:u64,reserved_seq:u16,length:u64,
    plan:*mut u64,groups:*mut u8,decoded:*mut u8)->i32{
    if ctx.is_null()||plan.is_null()||groups.is_null()||decoded.is_null()
       ||(plan as usize)%core::mem::align_of::<u64>()!=0 {return EINVAL;}
    let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
    // SAFETY: private fixture C handler owns distinct initialized
    // allocations of exactly 2*u64, 8192 and 1024 bytes; mount writer
    // serializer covers their lifetime and current mounted MFT mapping.
    let p=unsafe{&mut *plan.cast::<[u64;2]>()};
    let out=unsafe{slice::from_raw_parts_mut(groups,2*B)};
    let dec=unsafe{slice::from_raw_parts_mut(decoded,RS)};
    match build(ctx,v,[target,reserved],[target_seq,reserved_seq],length,p,out,dec){
        Ok(n)=>n as i32,Err(e)=>e
    }
}
