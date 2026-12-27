// SPDX-License-Identifier: GPL-2.0-only
// This module is appended to the disposable kernel's existing parser for
// the range qualification fixture. The only authority for physical homes
// is the immutable twin seed. A descriptor can choose sides, not addresses.
#[path = "range_codec.rs"]
mod range_codec;

#[inline(never)]
fn range_record(v:&Volume,rec:&mut [u8],mask:&[u8;range_codec::MASK],
                owner:usize,bases:[u64;2],epoch:u64)->Res<()> {
    let len=(range_codec::PAGES*B) as u64;
    let a=data_attr(rec)?.ok_or(EIO)?;
    let ptr=(a.raw.as_ptr() as usize).checked_sub(rec.as_ptr() as usize).ok_or(EIO)?;
    let pair=usize::from(u16_at(a.raw,32)?);let end=ptr.checked_add(a.raw.len()).ok_or(OVERFLOW)?;
    let used=u32_at(rec,24)? as usize;let allocated=u32_at(rec,28)? as usize;
    if allocated!=RS||used>allocated||end>used||!(4..=8).contains(&(used-end))||
       u32_at(rec,end)?!=0xffff_ffff||pair<64||pair>a.raw.len(){return Err(EOPNOTSUPP);}
    let mut enc=[0u8;RS];
    let (n,_)=range_codec::encode(mask,owner,bases,&mut enc,MAX_RUNS).map_err(|e|match e{
        range_codec::PlanError::Capacity=>EOPNOTSUPP,_=>EUCLEAN})?;
    let nlen=(pair+n+7)&!7;let newend=ptr+nlen;let newused=newend+(used-end);
    if newused>allocated|| (newused>used&&rec[used..newused].iter().any(|b|*b!=0)){
        return Err(EOPNOTSUPP);
    }
    rec.copy_within(end..used,newend);
    rec[ptr+pair..newend].fill(0);
    rec[ptr+pair..ptr+pair+n].copy_from_slice(&enc[..n]);
    if newused<used{rec[newused..used].fill(0);}
    rec[ptr+4..ptr+8].copy_from_slice(&(nlen as u32).to_le_bytes());
    rec[24..28].copy_from_slice(&(newused as u32).to_le_bytes());
    // Reparse with native driver, not codec: verify run identity, VCN
    // continuity and complement of all 4096 contiguous preallocated pairs.
    let a=data_attr(rec)?.ok_or(EIO)?;
    let (runs,size,init)=a.nonresident(v.geometry,false)?;
    if size!=len||init!=len||u64_at(a.raw,40)?!=len{return Err(EUCLEAN);}
    let mut j=0;
    for r in runs.all()?{
        if r.logical!=j as u64*B as u64||r.bytes==0||r.bytes%B as u64!=0{return Err(EUCLEAN);}
        if j>=range_codec::PAGES{return Err(EUCLEAN);}
        let end=range_codec::run_end(mask,j);
        let want=bases[owner^range_codec::side(mask,j)].checked_add(j as u64)
            .and_then(|l|l.checked_mul(B as u64)).ok_or(OVERFLOW)?;
        // Native run is affine; equality of base, logical start and full
        // length against a constant-owner interval certifies EVERY VCN.
        if r.disk!=want||r.bytes!=(end-j)as u64*B as u64{return Err(EUCLEAN);}
        j=end;
    }
    if j!=range_codec::PAGES{return Err(EUCLEAN);}
    let at=usize::from(u16_at(rec,4)?);let seed=u64::from(u16_at(rec,at)?);
    if !(1..=65534).contains(&seed)||epoch==0{return Err(EUCLEAN);}
    let prev=1+(seed-1+(epoch-1)%65534)%65534;
    rec.get_mut(at..at+2).ok_or(EIO)?.copy_from_slice(&(prev as u16).to_le_bytes());
    seal_usa(rec)
}
#[inline(never)]
fn range_expected(v:&Volume,owners:[u64;2],seq:[u16;2],epoch:u64,p:&[u64],
                  base:&[u8],mask:&[u8;range_codec::MASK],out:&mut [u8],dec:&mut[u8])->Res<()>{
    if v.geometry.sector!=512||v.geometry.cluster!=B as u64||v.geometry.record_size!=RS||
       v.requires_ro()||epoch>1_000_000||base.len()!=2*B||out.len()!=2*B||
       dec.len()!=RS||owners[0]==owners[1]{return Err(EOPNOTSUPP);}
    let blk=[mft_block(v,owners[0])?,mft_block(v,owners[1])?];
    if blk[0]==blk[1]||p.len()!=if blk[0].disk==blk[1].disk{1}else{2}||
       p.first().copied()!=Some(blk[0].disk.min(blk[1].disk))||
       (p.len()==2&&p.get(1).copied()!=Some(blk[0].disk.max(blk[1].disk)))||
       (p.len()==1&&base[B..].iter().any(|z|*z!=0)){return Err(EUCLEAN);}
    out.copy_from_slice(base);
    let mut bases=[0u64;2];
    for i in 0..2{
        let a=inspect(v,record_mut(v,blk[i],p,out)?,owners[i],seq[i])?;
        if a.bytes!= (range_codec::PAGES*B) as u64 || a.disk%B as u64!=0{return Err(EUCLEAN);}
        bases[i]=a.disk/B as u64;
    }
    if bases[0].abs_diff(bases[1])<range_codec::PAGES as u64{return Err(EUCLEAN);}
    if epoch==0{
        if mask.iter().any(|b|*b!=0){return Err(EUCLEAN);}
        out.copy_from_slice(base);
    }else{
        for i in 0..2{range_record(v,record_mut(v,blk[i],p,out)?,mask,i,bases,epoch)?;}
    }
    dec.copy_from_slice(record_mut(v,blk[0],p,out)?);fixup(dec)?;
    Ok(())
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_range_expected(state:*const c_void,target:u64,ts:u16,reserved:u64,rs:u16,
    epoch:u64,plan:*const u64,n:usize,base:*const u8,mask:*const u8,out:*mut u8,decoded:*mut u8)->i32{
    if plan.is_null()||!plan.is_aligned()||base.is_null()||mask.is_null()||out.is_null()||decoded.is_null()||
       !(1..=2).contains(&n){return EINVAL;}
    let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
    // Private caller owns fixed, disjoint slices of these sizes.
    let m=unsafe{&*mask.cast::<[u8;range_codec::MASK]>()};
    let p=unsafe{slice::from_raw_parts(plan,n)};let b=unsafe{slice::from_raw_parts(base,2*B)};
    let w=unsafe{slice::from_raw_parts_mut(out,2*B)};let d=unsafe{slice::from_raw_parts_mut(decoded,RS)};
    match range_expected(v,[target,reserved],[ts,rs],epoch,p,b,m,w,d){Ok(())=>0,Err(e)=>e}
}
