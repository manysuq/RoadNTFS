// SPDX-License-Identifier: GPL-2.0-only
// Appended to the existing fixture-only guest_swap_rust.rs in a scratch
// build. The live group builder is unchanged. This code reconstructs an
// independent permitted generation from the initial witness and validates
// a canonical overlay of a torn on-disk MFT before any recovery write.

#[inline(never)]
fn typed_expected(v:&Volume,owners:[u64;2],seq:[u16;2],len:u64,epoch:u64,
    plan:&[u64],base:&[u8],out:&mut [u8],decoded:&mut [u8])->Res<()>{
    if v.geometry.sector!=512||v.geometry.cluster!=B as u64||v.geometry.record_size!=RS||
       v.requires_ro()||len==0||epoch>1_000_000||base.len()!=2*B||out.len()!=2*B||decoded.len()!=RS {
        return Err(EOPNOTSUPP);
    }
    let blocks=[mft_block(v,owners[0])?,mft_block(v,owners[1])?];
    if blocks[0]==blocks[1]||plan.len()!=if blocks[0].disk==blocks[1].disk{1}else{2}||
       plan.first().copied()!=Some(blocks[0].disk.min(blocks[1].disk))||
       (plan.len()==2&&plan.get(1).copied()!=Some(blocks[0].disk.max(blocks[1].disk))) {
        return Err(EUCLEAN);
    }
    if plan.len()==1&&base.get(B..).ok_or(EIO)?.iter().any(|b|*b!=0){return Err(EUCLEAN);}
    out.copy_from_slice(base);
    let a=inspect(v,record_mut(v,blocks[0],plan,out)?,owners[0],seq[0])?;
    let b=inspect(v,record_mut(v,blocks[1],plan,out)?,owners[1],seq[1])?;
    if a.bytes!=len||b.bytes!=len||
       (a.disk<b.disk.checked_add(b.bytes).ok_or(OVERFLOW)?&&b.disk<a.disk.checked_add(a.bytes).ok_or(OVERFLOW)?){
        return Err(EUCLEAN);
    }
    if epoch==0 {
        out.copy_from_slice(base);
        decoded.copy_from_slice(record_mut(v,blocks[0],plan,out)?);
        fixup(decoded)?;
        return Ok(());
    }
    for (i,(old,peer)) in [(a,b),(b,a)].into_iter().enumerate(){
        let rec=record_mut(v,blocks[i],plan,out)?;
        let next=if epoch%2==0{old}else{peer};
        patch(rec,old,next)?;
        let usa=usize::from(u16_at(rec,4)?);let seed=u64::from(u16_at(rec,usa)?);
        if !(1..=65534).contains(&seed){return Err(EUCLEAN);}
        let before=1+(seed-1+(epoch-1)%65534)%65534;
        rec.get_mut(usa..usa.checked_add(2).ok_or(OVERFLOW)?).ok_or(EIO)?
            .copy_from_slice(&(before as u16).to_le_bytes());
        let attr=data_attr(rec)?.ok_or(EIO)?;
        let (runs,size,init)=attr.nonresident(v.geometry,false)?;
        let [r]=runs.all()? else{return Err(EUCLEAN);};
        if r.disk!=next.disk||r.bytes!=len||size!=len||init!=len||r.logical!=0{return Err(EUCLEAN);}
        seal_usa(rec)?;
        if i==0{decoded.copy_from_slice(rec);fixup(decoded)?;}
    }
    Ok(())
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_typed_expected(state:*const c_void, target:u64,ts:u16,reserved:u64,rs:u16,
    len:u64,epoch:u64,plan:*const u64,n:usize,base:*const u8,out:*mut u8,decoded:*mut u8)->i32{
    if plan.is_null()||!plan.is_aligned()||base.is_null()||out.is_null()||decoded.is_null()||!(1..=2).contains(&n){return EINVAL;}
    let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
    // Private caller owns distinct, initialized fixed-capacity allocations.
    let p=unsafe{slice::from_raw_parts(plan,n)};let b=unsafe{slice::from_raw_parts(base,2*B)};
    let w=unsafe{slice::from_raw_parts_mut(out,2*B)};let d=unsafe{slice::from_raw_parts_mut(decoded,RS)};
    match typed_expected(v,[target,reserved],[ts,rs],len,epoch,p,b,w,d){Ok(())=>0,Err(e)=>e}
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_typed_guard(state:*const c_void,primary:u64,mirror:u64,
    clean:*const u8,dirty:*mut u8)->i32{
    if clean.is_null()||dirty.is_null(){return EINVAL;}
    let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
    let run=||->Res<()>{
        let d=mft_block(v,3)?;
        if d.disk!=primary||d.inner!=3*RS||mirror==primary||mirror%B as u64!=0{return Err(EUCLEAN);}
        let old=unsafe{slice::from_raw_parts(clean,2*B)};
        let out=unsafe{slice::from_raw_parts_mut(dirty,2*B)};
        out.copy_from_slice(old);
        set_dirty_record(v,d,out.get_mut(..B).ok_or(EIO)?)?;
        set_dirty_record(v,MftBlock{disk:mirror,inner:d.inner},out.get_mut(B..2*B).ok_or(EIO)?)?;
        Ok(())
    };
    match run(){Ok(())=>0,Err(e)=>e}
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_typed_clean_volume(ctx:*mut c_void,state:*const c_void,scratch:*mut u8)->i32{
    if ctx.is_null()||scratch.is_null(){return EINVAL;}
    let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
    let w=unsafe{slice::from_raw_parts_mut(scratch,B)};
    match v.record(ctx,3,w).and_then(check_volume_info){Ok(())=>0,Err(e)=>e}
}

#[derive(Clone,Copy)]
struct Protected{disk:u64,len:u64,owner:u64,kind:u32,exact:bool}
impl Protected {
    fn new(disk:u64,len:u64,owner:u64,kind:u32,exact:bool)->Self{Self{disk,len,owner,kind,exact}}
}
fn typed_raw<'a>(v:&Volume,ctx:*mut c_void,n:u64,plan:&[u64],homes:&[u8],
    primary:u64,guard:&[u8],scratch:&'a mut [u8])->Res<&'a [u8]>{
    // Do not decode a possibly torn live record from any protected MFT
    // group. Every other initialized record is read directly from disk.
    let block=mft_block(v,n)?;
    let source=if block.disk==primary{Some(guard)}else{
        match plan.iter().position(|p|*p==block.disk){Some(i)=>Some(bytes(homes,i*B,B)?),None=>None}
    };
    let Some(source)=source else {return v.raw_record(ctx,n,scratch);};
    let rec=scratch.get_mut(..RS).ok_or(EIO)?;
    rec.copy_from_slice(bytes(source,block.inner,RS)?);
    if rec.get(..4)==Some(&[0,0,0,0]){return Err(ENOENT);}
    fixup(rec)?;
    if u16_at(rec,22)?&1==0{return Err(ENOENT);}
    if u16_at(rec,16)?==0{return Err(EUCLEAN);}
    Ok(rec)
}
// Narrow fixture bitmap reader. Return exact physical allocation for the
// bitmap itself, so its blocks are included in the alias audit. No bitmap
// may be trusted solely because its candidate bits happen to be set.
#[inline(never)]
fn typed_bitmap(v:&Volume,ctx:*mut c_void,record:&[u8],kind:u32,out:&mut [u8])->Res<(u64,u64)>{
    let mut found=None;
    visit(record,|a|{
        if a.kind==kind&&!a.named{
            if found.is_some()||a.resident||a.flags!=0{return Err(EUCLEAN);}
            let (runs,size,init)=a.nonresident(v.geometry,false)?;
            let [r]=runs.all()? else {return Err(EOPNOTSUPP);};
            if r.logical!=0||r.disk==SPARSE||r.bytes==0||r.bytes!=u64_at(a.raw,40)?||
               size!=init||size<out.len() as u64{return Err(EUCLEAN);}
            runs.read(ctx,v.geometry,0,out)?;
            found=Some((r.disk,r.bytes));
        }
        Ok(())
    })?;
    found.ok_or(EUCLEAN)
}
#[inline(never)]
fn typed_audit(v:&Volume,ctx:*mut c_void,owners:[u64;3],seq:[u16;3],ranges:[u64;3],
    length:u64,ctl_len:u64,plan:&[u64],homes:&[u8],primary:u64,mirror:u64,
    ctrlgroup:u64,clean_guard:&[u8],scratch:&mut [u8],mft_bits:&mut [u8],vol_bits:&mut [u8])->Res<()>{
    if v.requires_ro()||v.geometry.cluster!=B as u64||v.geometry.record_size!=RS||
       v.geometry.sector!=512||!(1..=2).contains(&plan.len())||homes.len()!=2*B||clean_guard.len()!=B {
        return Err(EOPNOTSUPP);
    }
    let mneed=usize::try_from(v.records.checked_add(7).ok_or(OVERFLOW)?/8).map_err(|_|OVERFLOW)?;
    let total=v.geometry.volume_bytes/(B as u64);
    let vneed=usize::try_from(total.checked_add(7).ok_or(OVERFLOW)?/8).map_err(|_|OVERFLOW)?;
    let mb=mft_bits.get_mut(..mneed).ok_or(EOPNOTSUPP)?;
    let vb=vol_bits.get_mut(..vneed).ok_or(EOPNOTSUPP)?;
    let m0=typed_raw(v,ctx,0,plan,homes,primary,clean_guard,scratch)?;
    let (mb_disk,mb_len)=typed_bitmap(v,ctx,m0,BITMAP,mb)?;
    let v6=typed_raw(v,ctx,6,plan,homes,primary,clean_guard,scratch)?;
    let (vb_disk,vb_len)=typed_bitmap(v,ctx,v6,DATA,vb)?;
    if mft_block(v,3)?.disk!=primary||mft_block(v,owners[2])?.disk!=ctrlgroup{
        return Err(EUCLEAN);
    }
    // Data extents (including the independent control anchor), target
    // groups, $Volume primary, control-record group, $MFTMirr and both
    // allocation bitmaps. Each physical byte has exactly its specified
    // native owner in the selected canonical view.
    let mut all=[Protected::new(0,0,0,0,false);10];
    let mut count=0;
    for i in 0..3 {
        if owners[i]<16||owners[..i].contains(&owners[i])||seq[i]==0{return Err(EUCLEAN);}
        all[count]=Protected::new(ranges[i],if i==2{ctl_len}else{length},owners[i],DATA,true);count+=1;
        let rec=typed_raw(v,ctx,owners[i],plan,homes,primary,clean_guard,scratch)?;
        if u16_at(rec,16)?!=seq[i]||u16_at(rec,22)?!=1||u64_at(rec,32)?!=0||record_nlink(rec)?!=1||u32_at(rec,44)? as u64!=owners[i]{
            return Err(EUCLEAN);
        }
        let a=data_attr_observe(rec,|a| {
            if a.kind==DATA&&a.named{return Err(EOPNOTSUPP);}
            Ok(())
        })?.ok_or(EUCLEAN)?;
        if a.flags!=0||a.resident||a.named{return Err(EUCLEAN);}
        let (runs,size,init)=a.nonresident(v.geometry,false)?;
        let [r]=runs.all()? else{return Err(EOPNOTSUPP);};
        if r.disk!=ranges[i]||r.bytes!=all[count-1].len||size!=r.bytes||init!=size||u64_at(a.raw,40)?!=size{
            return Err(EUCLEAN);
        }
    }
    for disk in plan.iter().copied().chain([primary,ctrlgroup]){
        all[count]=Protected::new(disk,B as u64,0,DATA,false);count+=1;
    }
    all[count]=Protected::new(mirror,B as u64,1,DATA,true);count+=1;
    all[count]=Protected::new(mb_disk,mb_len,0,BITMAP,true);count+=1;
    all[count]=Protected::new(vb_disk,vb_len,6,DATA,true);count+=1;
    let protected=all.get(..count).ok_or(EIO)?;
    for (i,p) in protected.iter().enumerate(){
        if p.disk%B as u64!=0||p.len==0||p.len%B as u64!=0||
           p.disk.checked_add(p.len).ok_or(OVERFLOW)?>v.geometry.volume_bytes {return Err(EUCLEAN);}
        for q in &protected[..i] {
            if p.disk<q.disk.checked_add(q.len).ok_or(OVERFLOW)?&&q.disk<p.disk.checked_add(p.len).ok_or(OVERFLOW)?{
                return Err(EUCLEAN);
            }
        }
        for cluster in p.disk/(B as u64)..(p.disk+p.len)/(B as u64){
            let bit=*vb.get((cluster/8) as usize).ok_or(EIO)?;
            if bit&(1u8<<(cluster%8))==0{return Err(EUCLEAN);}
        }
    }
    let mut found=[false;10];
    for n in 0..v.records {
        let used=(*mb.get((n/8) as usize).ok_or(EIO)?&(1u8<<(n%8)))!=0;
        let rec=match typed_raw(v,ctx,n,plan,homes,primary,clean_guard,scratch){
            Ok(r)=>{if !used{return Err(EUCLEAN);}r},
            Err(ENOENT)=>{if used{return Err(EUCLEAN);}continue;},
            Err(e)=>return Err(e),
        };
        if u64_at(rec,32)?!=0{return Err(EOPNOTSUPP);}
        visit(rec,|a|{
            if a.kind==ATTR_LIST{return Err(EOPNOTSUPP);}
            if a.resident{return Ok(());}
            let off=usize::from(u16_at(a.raw,32)?);
            if off<64||u64_at(a.raw,16)?!=0{return Err(EOPNOTSUPP);}
            let runs=Runs::decode(a.raw.get(off..).ok_or(EIO)?,v.geometry,true)?;
            if runs.covered!=0&&u64_at(a.raw,24)?.checked_add(1)!=Some(runs.covered/(B as u64)){return Err(EUCLEAN);}
            if n==0&&a.kind==DATA&&!a.named&&(runs!=v.mft||a.flags!=0){return Err(EUCLEAN);}
            for r in runs.all()? {
                if r.disk==SPARSE{continue;}
                let end=r.disk.checked_add(r.bytes).ok_or(OVERFLOW)?;
                for (i,p) in protected.iter().enumerate(){
                    let pend=p.disk.checked_add(p.len).ok_or(OVERFLOW)?;
                    if r.disk<pend&&p.disk<end {
                        if found[i]||n!=p.owner||a.kind!=p.kind||a.named||a.flags!=0||
                           r.disk>p.disk||end<pend||(p.exact&&(r.disk!=p.disk||end!=pend)){
                            return Err(EUCLEAN);
                        }
                        found[i]=true;
                    }
                }
            }
            Ok(())
        })?;
    }
    if !found[..count].iter().all(|b|*b){return Err(EUCLEAN);}
    Ok(())
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_typed_audit(ctx:*mut c_void,state:*const c_void,
    owners:*const u64,seq:*const u16,ranges:*const u64,len:u64,ctl_len:u64,
    plan:*const u64,n:usize,homes:*const u8,primary:u64,mirror:u64,ctrlgroup:u64,guard:*const u8,
    scratch:*mut u8,mb:*mut u8,vb:*mut u8)->i32{
    if ctx.is_null()||owners.is_null()||!owners.is_aligned()||seq.is_null()||!seq.is_aligned()||
       ranges.is_null()||!ranges.is_aligned()||plan.is_null()||!plan.is_aligned()||!(1..=2).contains(&n)||
       homes.is_null()||guard.is_null()||scratch.is_null()||mb.is_null()||vb.is_null(){return EINVAL;}
    let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
    // Distinct fixture-owned native parser workspace: two fixed MFT groups,
    // a separate fixed clean guard group and three initialized audit buffers.
    let own=unsafe{*owners.cast::<[u64;3]>()};let sq=unsafe{*seq.cast::<[u16;3]>()};
    let rg=unsafe{*ranges.cast::<[u64;3]>()};let p=unsafe{slice::from_raw_parts(plan,n)};
    let h=unsafe{slice::from_raw_parts(homes,2*B)};let gu=unsafe{slice::from_raw_parts(guard,B)};
    let s=unsafe{slice::from_raw_parts_mut(scratch,B)};
    let m=unsafe{slice::from_raw_parts_mut(mb,8192)};
    let b=unsafe{slice::from_raw_parts_mut(vb,B)};
    match typed_audit(v,ctx,own,sq,rg,len,ctl_len,p,h,primary,mirror,ctrlgroup,gu,s,m,b){
        Ok(())=>0,Err(e)=>e
    }
}
