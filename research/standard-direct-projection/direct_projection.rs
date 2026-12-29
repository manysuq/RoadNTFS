// SPDX-License-Identifier: GPL-2.0-only
// Included in the original guest_swap_rust module only by this isolated stage.
// Exact projection of the #74 canonical witness from a just observed #84 cohort.
// Not a replacement block device and not a metadata read API.
// The observer binds immutable projected pieces at full initial admission;
// every exact expected-wire update thereafter must preserve those pieces.
// All actual live bytes are still compared before each projection.
extern "C" {
    fn rntfs_direct_observed_equal(ctx:*mut c_void, off:u64, expected:*const u8, len:usize)->i32;
}
fn projected_equal(ctx:*mut c_void,off:u64,expect:&[u8])->Res<()>{
    if expect.is_empty(){return Err(EINVAL);}
    match unsafe{rntfs_direct_observed_equal(ctx,off,expect.as_ptr(),expect.len())}{
        1=>Ok(()),0=>Err(EUCLEAN),e=>Err(if e<0{e}else{EIO})
    }
}
#[inline(never)]
fn projected_mft(v:&Volume,ctx:*mut c_void,plan:&[u64],homes:&[u8],primary:u64,guard:&[u8],
    raw:&[u8],stats:&mut[u64;8])->Res<()>{
    let records=usize::try_from(v.records).map_err(|_|OVERFLOW)?;
    if raw.len()!=records.checked_mul(RS).ok_or(OVERFLOW)?{return Err(EINVAL);}
    // Resolve every original logical group independently. Merge only
    // adjacent physical AND logical byte ranges, including the final
    // partial initialized FILE group. No wire offsets supplied by #74.
    let mut pending:Option<(u64,usize,usize)>=None;
    for n in (0..records).step_by(B/RS){
        let (block,len,source)=census_group(v,records,n,plan,homes,primary,guard)?;
        let at=n*RS;let expected=bytes(raw,at,len)?;
        stats[0]+=1;stats[1]+=len as u64;
        if let Some((disk,start,old_len))=pending{
            if source.is_none()&&disk.checked_add(old_len as u64)==Some(block.disk)&&
                start.checked_add(old_len)==Some(at){
                pending=Some((disk,start,old_len.checked_add(len).ok_or(OVERFLOW)?));continue;
            }
            projected_equal(ctx,disk,bytes(raw,start,old_len)?)?;
            stats[3]+=1;pending=None;
        }
        if let Some(source)=source{
            // Same old canonical substitution. The changed physical
            // group itself has already been checked in full against
            // current native bytes, not this historical seed.
            if expected!=source{return Err(EUCLEAN);}
            stats[2]+=len as u64;
        }else{pending=Some((block.disk,at,len));}
    }
    if let Some((disk,start,len))=pending{
        projected_equal(ctx,disk,bytes(raw,start,len)?)?;stats[3]+=1;
    }
    Ok(())
}
#[inline(never)]
fn projected_bitmap(v:&Volume,ctx:*mut c_void,record:&[u8],kind:u32,expect:&[u8])->Res<(u64,u64)>{
    // Match typed_bitmap's exact one-run, fully initialized native
    // locator restrictions, then compare the same logical prefix.
    let mut found=None;
    visit(record,|a|{
        if a.kind==kind&&!a.named{
            if found.is_some()||a.resident||a.flags!=0{return Err(EUCLEAN);}
            let (runs,size,init)=a.nonresident(v.geometry,false)?;
            let [r]=runs.all()? else{return Err(EOPNOTSUPP);};
            if r.logical!=0||r.disk==SPARSE||r.bytes==0||r.bytes!=u64_at(a.raw,40)?||
                size!=init||size<expect.len() as u64||runs.covered<expect.len() as u64||
                r.disk.checked_add(expect.len() as u64).ok_or(OVERFLOW)?>v.geometry.volume_bytes{
                return Err(EUCLEAN);}
            projected_equal(ctx,r.disk,expect)?;
            found=Some((r.disk,r.bytes));
        }
        Ok(())
    })?;
    found.ok_or(EUCLEAN)
}
#[inline(never)]
fn projected_snapshot(v:&Volume,bound:&OriginState,ctx:*mut c_void,
    owners:[u64;3],seq:[u16;3],ranges:[u64;3],length:u64,ctl_len:u64,plan:&[u64],homes:&[u8],
    primary:u64,mirror:u64,ctrlgroup:u64,guard:&[u8],scratch:&mut[u8],key:&mut[u8],
    saved:&[u8],stats:&mut[u64;8])->Res<()>{
    let records=usize::try_from(v.records).map_err(|_|OVERFLOW)?;
    if v.requires_ro()||v.geometry.record_size!=RS||v.geometry.cluster!=B as u64||
       v.geometry.sector!=512||records==0||records>CENSUS_MAX_RECORDS||
       !(1..=2).contains(&plan.len())||homes.len()!=2*B||guard.len()!=B{return Err(EOPNOTSUPP);}
    let rawbytes=records.checked_mul(RS).ok_or(OVERFLOW)?;
    if saved.len()!=CENSUS_KEY+rawbytes+8192+B||key.len()!=CENSUS_KEY{return Err(EINVAL);}
    let mneed=(records+7)/8;
    let vneed=usize::try_from((v.geometry.volume_bytes/(B as u64)+7)/8).map_err(|_|OVERFLOW)?;
    if mneed>8192||vneed>B||mneed==0||vneed==0{return Err(EOPNOTSUPP);}
    let (saved_key,rest)=saved.split_at(CENSUS_KEY);
    let (raw,bits)=rest.split_at(rawbytes);
    let (mb,vb)=bits.split_at(8192);
    projected_mft(v,ctx,plan,homes,primary,guard,raw,stats)?;
    // Only after full equality of this canonical view may the exact
    // old record 0/6 locator be decoded, just as on old witness hit.
    let mut unused=[0u64;8];
    let m0=typed_raw(v,ctx,0,plan,homes,primary,guard,scratch,Some(raw),&mut unused)?;
    let (md,ml)=projected_bitmap(v,ctx,m0,BITMAP,&mb[..mneed])?;
    let v6=typed_raw(v,ctx,6,plan,homes,primary,guard,scratch,Some(raw),&mut unused)?;
    let (vd,vl)=projected_bitmap(v,ctx,v6,DATA,&vb[..vneed])?;
    if mb[mneed..].iter().any(|b|*b!=0)||vb[vneed..].iter().any(|b|*b!=0){return Err(EUCLEAN);}
    // Re-serialize ALL original immutable parser/context inputs every
    // admission; neither a stored generation nor a hash is accepted.
    key.fill(0);
    census_key(v,bound,owners,seq,ranges,length,ctl_len,plan,primary,mirror,ctrlgroup,[md,ml,vd,vl],key)?;
    if key!=saved_key{return Err(EUCLEAN);}
    stats[4]=mneed as u64;stats[5]=vneed as u64;stats[6]=CENSUS_KEY as u64;
    stats[7]=records as u64;
    Ok(())
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_direct_canonical_projection(ctx:*mut c_void,state:*const c_void,bind:*const c_void,
    owners:*const u64,seq:*const u16,ranges:*const u64,len:u64,ctl_len:u64,
    plan:*const u64,n:usize,homes:*const u8,primary:u64,mirror:u64,ctrlgroup:u64,guard:*const u8,
    scratch:*mut u8,key:*mut u8,saved:*const u8,census_len:usize,stats:*mut u64)->i32{
    if ctx.is_null()||state.is_null()||!state.cast::<Volume>().is_aligned()||
        bind.is_null()||!bind.cast::<OriginState>().is_aligned()||
        owners.is_null()||!owners.is_aligned()||seq.is_null()||!seq.is_aligned()||
        ranges.is_null()||!ranges.is_aligned()||plan.is_null()||!plan.is_aligned()||!(1..=2).contains(&n)||
        homes.is_null()||guard.is_null()||scratch.is_null()||key.is_null()||saved.is_null()||
        key.cast_const()==saved||census_len<CENSUS_KEY||census_len>CENSUS_KEY+CENSUS_MAX_RECORDS*RS+8192+B||
        stats.is_null()||!stats.is_aligned(){return EINVAL;}
    // Trusted module-owned, disjoint allocations; write serializer
    // protects the callback and all inputs for this synchronous call.
    let st=unsafe{&mut *stats.cast::<[u64;8]>()};st.fill(0);
    let result=projected_snapshot(unsafe{&*state.cast::<Volume>()},unsafe{&*bind.cast::<OriginState>()},ctx,
        unsafe{*owners.cast::<[u64;3]>()},unsafe{*seq.cast::<[u16;3]>()},unsafe{*ranges.cast::<[u64;3]>()},
        len,ctl_len,unsafe{slice::from_raw_parts(plan,n)},unsafe{slice::from_raw_parts(homes,2*B)},
        primary,mirror,ctrlgroup,unsafe{slice::from_raw_parts(guard,B)},unsafe{slice::from_raw_parts_mut(scratch,B)},
        unsafe{slice::from_raw_parts_mut(key,CENSUS_KEY)},unsafe{slice::from_raw_parts(saved,census_len)},st);
    match result{Ok(())=>0,Err(e)=>e}
}

