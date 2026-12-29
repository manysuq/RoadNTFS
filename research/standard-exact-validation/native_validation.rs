// SPDX-License-Identifier: GPL-2.0-only
// Exact #69 group comparison, isolated Standard adaptation.
#[inline(never)]
fn compare_mft_grouped(v:&Volume,ctx:*mut c_void,plan:&[u64],homes:&[u8],primary:u64,guard:&[u8],
    raw:&[u8],stats:&mut[u64;8])->Res<bool>{
    let records=usize::try_from(v.records).map_err(|_|OVERFLOW)?;
    if v.geometry.record_size!=RS||v.geometry.cluster!=B as u64||v.geometry.sector!=512||
       records==0||records>CENSUS_MAX_RECORDS||raw.len()!=records*RS{return Err(EOPNOTSUPP);}
    let mut at=0usize;let mut disk=0u64;let mut used=0usize;
    fn flush(ctx:*mut c_void,raw:&[u8],at:usize,disk:u64,used:usize)->Res<bool>{
        if used==0{return Ok(true);}
        let want=bytes(raw,at,used)?;
        match unsafe{rntfs_compare_native_span(ctx,disk,want.as_ptr(),used)} {
            1=>Ok(true),0=>Ok(false),e=>Err(if e<0{e}else{EIO})
        }
    }
    for n in (0..records).step_by(B/RS){
        // Resolve every individual current logical group just as in the
        // scalar stream, including protected groups/final partial block.
        let (block,len,source)=census_group(v,records,n,plan,homes,primary,guard)?;
        let expect=bytes(raw,n*RS,len)?;
        stats[3]+=len as u64;
        if let Some(source)=source{
            if !flush(ctx,raw,at,disk,used)?{return Ok(false);}
            used=0;if expect!=source{return Ok(false);}
        }else{
            if used!=0&&(disk.checked_add(used as u64)!=Some(block.disk)||
                at.checked_add(used)!=Some(n*RS)||used+len>64*B){
                if !flush(ctx,raw,at,disk,used)?{return Ok(false);}used=0;
            }
            if used==0{at=n*RS;disk=block.disk;}
            used+=len;stats[1]+=1;stats[6]+=1;
        }
    }
    flush(ctx,raw,at,disk,used)
}

fn standard_empty_log_read(v:&Volume,ctx:*mut c_void,scratch:&mut[u8])->Res<()>{
    let rec=v.record(ctx,2,scratch)?;
    let mi=info(rec)?;
    if mi.directory!=0||mi.reserved[0]!=0||u64_at(rec,32)?!=0||u32_at(rec,44)?!=2{
        return Err(EOPNOTSUPP);
    }
    let a=data_attr_observe(rec,|a|{
        if a.kind==DATA&&a.named{return Err(EOPNOTSUPP);}
        if !a.resident&&a.kind!=DATA{return Err(EOPNOTSUPP);}
        Ok(())
    })?.ok_or(EIO)?;
    if a.resident||a.named||a.flags!=0||u16_at(a.raw,34)?!=0{return Err(EOPNOTSUPP);}
    let (runs,size,init)=a.nonresident(v.geometry,false)?;
    if size!=mi.size||size!=init||size!=runs.covered||size!=u64_at(a.raw,40)?||
       size<B as u64||size>(16<<20)||size%(B as u64)!=0{return Err(EOPNOTSUPP);}
    let mut logical=0u64;
    for r in runs.all()?{
        if r.logical!=logical||r.disk==SPARSE||r.disk%(B as u64)!=0||
           r.bytes==0||r.bytes%(B as u64)!=0||
           r.disk.checked_add(r.bytes).ok_or(OVERFLOW)?>v.geometry.volume_bytes{
            return Err(EUCLEAN);
        }
        let mut done=0u64;
        while done<r.bytes{
            let pages=usize::try_from((r.bytes-done)/(B as u64)).map_err(|_|OVERFLOW)?.min(32);
            let off=r.disk.checked_add(done).ok_or(OVERFLOW)?;
            let rc=unsafe{rntfs_standard_empty_log_span(ctx,off,pages)};
            if rc!=0{return Err(if rc<0{rc}else{EIO});}
            done=done.checked_add((pages*B)as u64).ok_or(OVERFLOW)?;
        }
        logical=logical.checked_add(r.bytes).ok_or(OVERFLOW)?;
    }
    if logical!=size{return Err(EUCLEAN);}
    Ok(())
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_standard_empty_log_read(ctx:*mut c_void,state:*const c_void,scratch:*mut u8,len:usize)->i32{
    if ctx.is_null()||state.is_null()||scratch.is_null()||len!=MAX_RECORD{return EINVAL;}
    let v=unsafe{&*state.cast::<Volume>()};
    let temp=unsafe{slice::from_raw_parts_mut(scratch,len)};
    match standard_empty_log_read(v,ctx,temp){Ok(())=>0,Err(e)=>e}
}
