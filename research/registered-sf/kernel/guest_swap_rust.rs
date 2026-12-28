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
    primary:u64,guard:&[u8],scratch:&'a mut [u8],raw:Option<&[u8]>,stats:&mut [u64;8])->Res<&'a [u8]>{
    stats[2]+=1;
    // Do not decode a possibly torn live record from any protected MFT
    // group. Every other initialized record is read directly from disk.
    let block=mft_block(v,n)?;
    let source=if block.disk==primary{Some(guard)}else{
        match plan.iter().position(|p|*p==block.disk){Some(i)=>Some(bytes(homes,i*B,B)?),None=>None}
    };
    let protected=source.is_some();
    let rec=if let Some(view)=raw {
        let rec=scratch.get_mut(..RS).ok_or(EIO)?;
        let at=usize::try_from(n).map_err(|_|OVERFLOW)?.checked_mul(RS).ok_or(OVERFLOW)?;
        rec.copy_from_slice(bytes(view,at,RS)?);rec
    }else if let Some(source)=source {
        let rec=scratch.get_mut(..RS).ok_or(EIO)?;
        rec.copy_from_slice(bytes(source,block.inner,RS)?);rec
    }else {
        stats[1]+=1;return v.raw_record(ctx,n,scratch);
    };
    if rec.get(..4)==Some(&[0,0,0,0]){return Err(ENOENT);}
    fixup(rec)?;
    if u16_at(rec,22)?&1==0{return Err(ENOENT);}
    if u16_at(rec,16)?==0{return Err(if protected{EUCLEAN}else{EIO});}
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
/* Exact bitmap bytes and their validated native locators. The snapshot
 * route reads these afresh, even on a witness hit. */
#[inline(never)]
fn census_bitmaps(v:&Volume,ctx:*mut c_void,plan:&[u64],homes:&[u8],primary:u64,guard:&[u8],
    scratch:&mut [u8],mb:&mut[u8],vb:&mut[u8],raw:Option<&[u8]>,stats:&mut[u64;8])->Res<[u64;4]>{
    let m0=typed_raw(v,ctx,0,plan,homes,primary,guard,scratch,raw,stats)?;
    let (md,ml)=typed_bitmap(v,ctx,m0,BITMAP,mb)?;
    let v6=typed_raw(v,ctx,6,plan,homes,primary,guard,scratch,raw,stats)?;
    let (vd,vl)=typed_bitmap(v,ctx,v6,DATA,vb)?;
    Ok([md,ml,vd,vl])
}
#[inline(never)]
fn typed_audit(v:&Volume,bound:&OriginState,all:&mut [Protected],ctx:*mut c_void,owners:[u64;3],seq:[u16;3],ranges:[u64;3],
    length:u64,ctl_len:u64,plan:&[u64],homes:&[u8],primary:u64,mirror:u64,
    ctrlgroup:u64,clean_guard:&[u8],scratch:&mut [u8],mft_bits:&mut [u8],vol_bits:&mut [u8],
    raw:Option<&[u8]>,preloaded:Option<[u64;4]>,stats:&mut[u64;8])->Res<()>{
    stats[5]+=1;
    if v.requires_ro()||v.geometry.cluster!=B as u64||v.geometry.record_size!=RS||
       v.geometry.sector!=512||!(1..=2).contains(&plan.len())||homes.len()!=2*B||clean_guard.len()!=B {
        return Err(EOPNOTSUPP);
    }
    let mneed=usize::try_from(v.records.checked_add(7).ok_or(OVERFLOW)?/8).map_err(|_|OVERFLOW)?;
    let total=v.geometry.volume_bytes/(B as u64);
    let vneed=usize::try_from(total.checked_add(7).ok_or(OVERFLOW)?/8).map_err(|_|OVERFLOW)?;
    let mb=mft_bits.get_mut(..mneed).ok_or(EOPNOTSUPP)?;
    let vb=vol_bits.get_mut(..vneed).ok_or(EOPNOTSUPP)?;
    let [mb_disk,mb_len,vb_disk,vb_len]=match preloaded{
        Some(p)=>p,
        None=>census_bitmaps(v,ctx,plan,homes,primary,clean_guard,scratch,mb,vb,raw,stats)?,
    };
    if mft_block(v,3)?.disk!=primary||mft_block(v,owners[2])?.disk!=ctrlgroup{
        return Err(EUCLEAN);
    }
    // Data extents (including the independent control anchor), target
    // groups, $Volume primary, control-record group, $MFTMirr and both
    // allocation bitmaps. Each physical byte has exactly its specified
    // native owner in the selected canonical view.
    if all.len()!=72{return Err(EINVAL);}
    let mut count=0;
    for i in 0..3 {
        if owners[i]<16||owners[..i].contains(&owners[i])||seq[i]==0{return Err(EUCLEAN);}
        let rec=typed_raw(v,ctx,owners[i],plan,homes,primary,clean_guard,scratch,raw,stats)?;
        if u16_at(rec,16)?!=seq[i]||u16_at(rec,22)?!=1||u64_at(rec,32)?!=0||record_nlink(rec)?!=1||u32_at(rec,44)? as u64!=owners[i]{
            return Err(EUCLEAN);
        }
        let a=data_attr_observe(rec,|a| {
            if a.kind==DATA&&a.named{return Err(EOPNOTSUPP);}
            Ok(())
        })?.ok_or(EUCLEAN)?;
        if a.flags!=0||a.resident||a.named{return Err(EUCLEAN);}
        let (runs,size,init)=a.nonresident(v.geometry,false)?;
        let rr=runs.all()?;
        let expected_len=if i==0{length}else if i==1{bound.logical[1]}else{ctl_len};
        if size!=expected_len||init!=size||u64_at(a.raw,40)?!=size.div_ceil(B as u64)*B as u64{return Err(EUCLEAN);}
        if i==2 {
            let [r]=rr else{return Err(EOPNOTSUPP);};
            if r.logical!=0||r.disk!=ranges[2]||r.bytes!=ctl_len{return Err(EUCLEAN);}
            all[count]=Protected::new(r.disk,r.bytes,owners[2],DATA,true);count+=1;
        }else{
            let origins=bound.stream(i)?;
            if rr.len()!=origins.len()||origins.first().map(|z|z.lcn*B as u64)!=Some(ranges[i]){return Err(EUCLEAN);}
            for (r,z) in rr.iter().zip(origins){
                if r.logical!=z.vcn as u64*B as u64||r.disk!=z.lcn*B as u64||r.bytes!=z.pages as u64*B as u64{return Err(EUCLEAN);}
                all[count]=Protected::new(r.disk,r.bytes,owners[i],DATA,true);count+=1;
            }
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
    let mut found=[false;72];
    for n in 0..v.records {
        let used=(*mb.get((n/8) as usize).ok_or(EIO)?&(1u8<<(n%8)))!=0;
        let rec=match typed_raw(v,ctx,n,plan,homes,primary,clean_guard,scratch,raw,stats){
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
/* Complete canonical input bytes, not a sampled or probabilistic digest.
 * Read every live MFT group (excluding exactly the pre-existing protected
 * seed substitutions), every relevant bitmap byte, and a serialized key
 * for ALL fixed parser/native-origin/context inputs. No cache coherency
 * assumption replaces a current read. A changed input triggers the same
 * full audit on that exact captured snapshot, never a stale certificate. */
const CENSUS_KEY:usize=4096;
const CENSUS_MAX_RECORDS:usize=4096;
fn key_word(key:&mut[u8],at:&mut usize,x:u64)->Res<()>{
    let end=at.checked_add(8).ok_or(OVERFLOW)?;
    key.get_mut(*at..end).ok_or(EINVAL)?.copy_from_slice(&x.to_le_bytes());*at=end;Ok(())
}
#[inline(never)]
fn census_key(v:&Volume,bound:&OriginState,owners:[u64;3],seq:[u16;3],ranges:[u64;3],
    length:u64,ctl_len:u64,plan:&[u64],primary:u64,mirror:u64,ctrlgroup:u64,
    bitmaps:[u64;4],key:&mut[u8])->Res<()>{
    let mut at=0;
    for x in [v.geometry.volume_bytes,v.geometry.sector,v.geometry.cluster,v.geometry.record_size as u64,
        v.geometry.mft_offset,v.geometry.serial,v.records,v.mft.covered,v.mft.count as u64,
        v.mft_listed as u64,v.root_listed as u64,v.large_boot_index as u64,length,ctl_len,
        primary,mirror,ctrlgroup,plan.len() as u64]{
        key_word(key,&mut at,x)?;
    }
    // Runs derives Eq for its entire fixed backing array, including
    // unused slots. Serialize precisely that whole comparison input.
    for r in &v.mft.values{
        for x in [r.logical,r.disk,r.bytes]{key_word(key,&mut at,x)?;}
    }
    for x in owners.into_iter().chain(seq.into_iter().map(u64::from)).chain(ranges).chain(plan.iter().copied()).chain(bitmaps){
        key_word(key,&mut at,x)?;
    }
    for i in 0..2{
        let runs=bound.stream(i)?;
        for x in [bound.logical[i],bound.pages[i] as u64,runs.len() as u64]{key_word(key,&mut at,x)?;}
        for r in runs{
            for x in [r.vcn as u64,r.lcn,r.pages as u64]{key_word(key,&mut at,x)?;}
        }
    }
    Ok(())
}
extern "C" {
    fn rntfs_compare_native_block(ctx:*mut c_void,off:u64,expected:*const u8,len:usize)->i32;
}
/* Capture and compare share this exact logical-to-native group resolver. */
fn census_group<'a>(v:&Volume,records:usize,n:usize,plan:&[u64],homes:&'a[u8],primary:u64,guard:&'a[u8])
 ->Res<(MftBlock,usize,Option<&'a[u8]>)>{
    let block=mft_block(v,n as u64)?;
    if block.inner!=0||n>=records{return Err(EUCLEAN);}
    let len=(records-n).min(B/RS)*RS;
    let source=if block.disk==primary{Some(bytes(guard,0,len)?)}
        else if let Some(i)=plan.iter().position(|p|*p==block.disk){Some(bytes(homes,i*B,len)?)}
        else{None};
    Ok((block,len,source))
}
#[inline(never)]
fn capture_mft(v:&Volume,ctx:*mut c_void,plan:&[u64],homes:&[u8],primary:u64,guard:&[u8],
    raw:&mut[u8],stats:&mut[u64;8])->Res<()>{
    let records=usize::try_from(v.records).map_err(|_|OVERFLOW)?;
    if v.geometry.record_size!=RS||v.geometry.cluster!=B as u64||v.geometry.sector!=512||
       records==0||records>CENSUS_MAX_RECORDS||raw.len()!=records*RS{return Err(EOPNOTSUPP);}
    for n in (0..records).step_by(B/RS){
        let (block,len,source)=census_group(v,records,n,plan,homes,primary,guard)?;
        let dst=raw.get_mut(n*RS..n*RS+len).ok_or(EIO)?;
        if let Some(source)=source{dst.copy_from_slice(source);}
        else{
            disk_read(ctx,v.geometry.volume_bytes,block.disk,dst)?;
            stats[1]+=1;stats[6]+=1;
        }
    }
    Ok(())
}
#[inline(never)]
fn compare_mft(v:&Volume,ctx:*mut c_void,plan:&[u64],homes:&[u8],primary:u64,guard:&[u8],
    raw:&[u8],stats:&mut[u64;8])->Res<bool>{
    let records=usize::try_from(v.records).map_err(|_|OVERFLOW)?;
    if v.geometry.record_size!=RS||v.geometry.cluster!=B as u64||v.geometry.sector!=512||
       records==0||records>CENSUS_MAX_RECORDS||raw.len()!=records*RS{return Err(EOPNOTSUPP);}
    for n in (0..records).step_by(B/RS){
        let (block,len,source)=census_group(v,records,n,plan,homes,primary,guard)?;
        let expect=bytes(raw,n*RS,len)?;
        stats[3]+=len as u64;
        if let Some(source)=source{
            if expect!=source{return Ok(false);}
        }else{
            // The referenced coherent native bh is compared directly to
            // this immutable previously validated witness, exactly the
            // same bytes the ordinary copying reader would return.
            let rc=unsafe{rntfs_compare_native_block(ctx,block.disk,expect.as_ptr(),expect.len())};
            stats[1]+=1;stats[6]+=1;
            match rc{1=>{},0=>return Ok(false),e=>return Err(if e<0{e}else{EIO})}
        }
    }
    Ok(true)
}
#[inline(never)]
fn census_snapshot(v:&Volume,bound:&OriginState,all:&mut[Protected],ctx:*mut c_void,
    owners:[u64;3],seq:[u16;3],ranges:[u64;3],length:u64,ctl_len:u64,plan:&[u64],homes:&[u8],
    primary:u64,mirror:u64,ctrlgroup:u64,guard:&[u8],scratch:&mut[u8],
    old_mb:&mut[u8],old_vb:&mut[u8],mode:u32,current:&mut[u8],saved:&mut[u8],
    was_valid:bool,stats:&mut[u64;8])->Res<bool>{
    let records=usize::try_from(v.records).map_err(|_|OVERFLOW)?;
    if v.requires_ro()||v.geometry.record_size!=RS||v.geometry.cluster!=B as u64||
       v.geometry.sector!=512||records==0||records>CENSUS_MAX_RECORDS||
       !(1..=2).contains(&plan.len())||homes.len()!=2*B||guard.len()!=B{return Err(EOPNOTSUPP);}
    let rawbytes=records.checked_mul(RS).ok_or(OVERFLOW)?;
    let size=CENSUS_KEY+rawbytes+8192+B;
    if current.len()!=size||saved.len()!=size{return Err(EINVAL);}
    let mneed=(records+7)/8;
    let vneed=usize::try_from((v.geometry.volume_bytes/(B as u64)+7)/8).map_err(|_|OVERFLOW)?;
    if mneed>8192||vneed>B{return Err(EOPNOTSUPP);}
    // On a previously certified input, compare every live canonical MFT
    // byte directly against the prior raw record bytes. Only after that
    // complete equality may its record 0/6 decode be reused to read both
    // current bitmap prefixes. A changed context, locator or bitmap also
    // triggers a full new capture+validation with no stale certificate.
    let hit=if mode!=1&&was_valid{
        let (saved_key,saved_rest)=saved.split_at(CENSUS_KEY);
        let (saved_raw,saved_bits)=saved_rest.split_at(rawbytes);
        let (saved_mb,saved_vb)=saved_bits.split_at(8192);
        if compare_mft(v,ctx,plan,homes,primary,guard,saved_raw,stats)?{
            let key=current.get_mut(..CENSUS_KEY).ok_or(EIO)?;
            key.fill(0);
            let mb=old_mb.get_mut(..mneed).ok_or(EIO)?;
            let vb=old_vb.get_mut(..vneed).ok_or(EIO)?;
            let bp=census_bitmaps(v,ctx,plan,homes,primary,guard,scratch,mb,vb,Some(saved_raw),stats)?;
            census_key(v,bound,owners,seq,ranges,length,ctl_len,plan,primary,mirror,ctrlgroup,bp,key)?;
            stats[3]+=(CENSUS_KEY+mneed+vneed) as u64;
            key==saved_key&&mb==&saved_mb[..mneed]&&vb==&saved_vb[..vneed]
        }else{false}
    }else{false};
    stats[4]=hit as u64;
    if !hit{
        let (key,rest)=current.split_at_mut(CENSUS_KEY);
        let (raw,bits)=rest.split_at_mut(rawbytes);
        let (mb,vb)=bits.split_at_mut(8192);
        key.fill(0);mb.fill(0);vb.fill(0);
        capture_mft(v,ctx,plan,homes,primary,guard,raw,stats)?;
        let bp=census_bitmaps(v,ctx,plan,homes,primary,guard,scratch,&mut mb[..mneed],&mut vb[..vneed],Some(raw),stats)?;
        census_key(v,bound,owners,seq,ranges,length,ctl_len,plan,primary,mirror,ctrlgroup,bp,key)?;
        typed_audit(v,bound,all,ctx,owners,seq,ranges,length,ctl_len,plan,homes,primary,mirror,ctrlgroup,guard,scratch,
            mb,vb,Some(raw),Some(bp),stats)?;
    }
    if mode==3 {
        // Ordinary dual witness: re-run the original per-record reader
        // and full audit independently, even when the exact snapshot hit.
        typed_audit(v,bound,all,ctx,owners,seq,ranges,length,ctl_len,plan,homes,primary,mirror,ctrlgroup,guard,scratch,
            old_mb,old_vb,None,None,stats)?;
    }
    if mode!=1&&!hit{saved.copy_from_slice(current);}
    Ok(mode!=1)
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_typed_audit(ctx:*mut c_void,state:*const c_void,bind:*const c_void,area:*mut u64,
    owners:*const u64,seq:*const u16,ranges:*const u64,len:u64,ctl_len:u64,
    plan:*const u64,n:usize,homes:*const u8,primary:u64,mirror:u64,ctrlgroup:u64,guard:*const u8,
    scratch:*mut u8,mb:*mut u8,vb:*mut u8,mode:u32,current:*mut u8,saved:*mut u8,census_len:usize,valid:*mut u8,stats:*mut u64)->i32{
    if ctx.is_null()||owners.is_null()||!owners.is_aligned()||seq.is_null()||!seq.is_aligned()||
       ranges.is_null()||!ranges.is_aligned()||plan.is_null()||!plan.is_aligned()||!(1..=2).contains(&n)||
       homes.is_null()||guard.is_null()||scratch.is_null()||mb.is_null()||vb.is_null()||mode>3||valid.is_null()||stats.is_null()||!stats.is_aligned(){return EINVAL;}
    let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
    // Distinct fixture-owned native parser workspace: two fixed MFT groups,
    // a separate fixed clean guard group and three initialized audit buffers.
    let own=unsafe{*owners.cast::<[u64;3]>()};let sq=unsafe{*seq.cast::<[u16;3]>()};
    let rg=unsafe{*ranges.cast::<[u64;3]>()};let p=unsafe{slice::from_raw_parts(plan,n)};
    let h=unsafe{slice::from_raw_parts(homes,2*B)};let gu=unsafe{slice::from_raw_parts(guard,B)};
    let s=unsafe{slice::from_raw_parts_mut(scratch,B)};
    let m=unsafe{slice::from_raw_parts_mut(mb,8192)};
    let b=unsafe{slice::from_raw_parts_mut(vb,B)};
    const _:()=assert!(core::mem::size_of::<Protected>()<=40&&core::mem::align_of::<Protected>()<=8);
    if bind.is_null()||!bind.cast::<OriginState>().is_aligned()||area.is_null()||!area.is_aligned(){return EINVAL;}
    let bound=unsafe{&*bind.cast::<OriginState>()};unsafe{core::ptr::write_bytes(area,0,72*5)};
    let pa=unsafe{slice::from_raw_parts_mut(area.cast::<Protected>(),72)};
    let stats=unsafe{&mut *stats.cast::<[u64;8]>()};stats.fill(0);stats[0]=v.records;
    let was_valid=unsafe{*valid}==1;
    unsafe{*valid=0;}
    let result=if mode==0 {
        typed_audit(v,bound,pa,ctx,own,sq,rg,len,ctl_len,p,h,primary,mirror,ctrlgroup,gu,s,m,b,None,None,stats).map(|_|false)
    }else{
        if current.is_null()||saved.is_null()||current==saved||
           census_len>CENSUS_KEY+CENSUS_MAX_RECORDS*RS+8192+B{return EINVAL;}
        let current=unsafe{slice::from_raw_parts_mut(current,census_len)};
        let saved=unsafe{slice::from_raw_parts_mut(saved,census_len)};
        census_snapshot(v,bound,pa,ctx,own,sq,rg,len,ctl_len,p,h,primary,mirror,ctrlgroup,gu,s,m,b,mode,current,saved,was_valid,stats)
    };
    match result{Ok(cached)=>{unsafe{*valid=cached as u8;}0},Err(e)=>e}
}

// SPDX-License-Identifier: GPL-2.0-only
// This module is appended to the disposable kernel's existing parser for
// the range qualification fixture. The only authority for physical homes
// is the immutable twin seed. A descriptor can choose sides, not addresses.
#[path = "pool_map.rs"]
mod pool_map;
// SPDX-License-Identifier: GPL-2.0-only
// This laboratory profile has fixed complete origin spans. Every time an
// expected FILE is needed, reparse the supplied immutable native pair and
// compare its native coordinates, sizes and identities with the enrolled
// geometry. DATA selection itself carries no LBA.
#[path="native_origins.rs"] mod native_origins;
use self::pool_map as compact_ownership;
// SPDX-License-Identifier: GPL-2.0-only
// Per-superblock origin map. No extra disk-address list in the enrollment.
#[repr(C)]
struct OriginState {logical:[u64;2],pages:[usize;2],count:[usize;2], spans:[[pool_map::Span;32];2]}
impl OriginState {
    fn stream(&self,o:usize)->Res<&[pool_map::Span]>{
        let n=*self.count.get(o).ok_or(EINVAL)?;
        if n==0||n>32{return Err(EUCLEAN);}
        self.spans[o].get(..n).ok_or(EUCLEAN)
    }
    fn basis(&self,v:&Volume)->Res<native_origins::Basis<'_>>{
        native_origins::Basis::new(v.geometry.volume_bytes/(B as u64),self.pages,[self.stream(0)?,self.stream(1)?]).map_err(|_|EUCLEAN)
    }
}
#[no_mangle]
pub extern "C" fn rntfs_native_origin_size()->usize {core::mem::size_of::<OriginState>()}
#[no_mangle]
pub unsafe extern "C" fn rntfs_native_origin_derive(state:*const c_void,
 target:u64,ts:u16,reserve:u64,rs:u16,plan:*const u64,n:usize,base:*const u8,tmp:*mut u8,out:*mut c_void)->i32 {
 if state.is_null() || plan.is_null() || !plan.is_aligned() || !(1..=2).contains(&n) ||
    base.is_null() || tmp.is_null() || out.is_null() || !out.cast::<OriginState>().is_aligned(){return EINVAL;}
 let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
 let p=unsafe{slice::from_raw_parts(plan,n)};let b=unsafe{slice::from_raw_parts(base,2*B)};
 let temp=unsafe{slice::from_raw_parts_mut(tmp,RS)};let o=unsafe{&mut *out.cast::<OriginState>()};
 let derive=(||->Res<()>{
    if v.geometry.sector!=512||v.geometry.cluster!=B as u64||v.geometry.record_size!=RS||
       v.requires_ro()||target==reserve{return Err(EOPNOTSUPP);}
    let ids=[target,reserve];let seqs=[ts,rs];let bl=[mft_block(v,target)?,mft_block(v,reserve)?];
    if bl[0]==bl[1]||p[0]!=bl[0].disk.min(bl[1].disk)||
        (n==1 && (bl[0].disk!=bl[1].disk||b[B..].iter().any(|q|*q!=0)))||
        (n==2 && (bl[0].disk==bl[1].disk||p[1]!=bl[0].disk.max(bl[1].disk))){return Err(EUCLEAN);}
    for i in 0..2{
        let index=p.iter().position(|q|*q==bl[i].disk).ok_or(EUCLEAN)?;
        let off=index.checked_mul(B).and_then(|x|x.checked_add(bl[i].inner)).ok_or(OVERFLOW)?;
        temp.copy_from_slice(b.get(off..off.checked_add(RS).ok_or(OVERFLOW)?).ok_or(EUCLEAN)?);fixup(temp)?;
        if u16_at(temp,22)?!=1||u64_at(temp,32)?!=0||ids[i]<16||u64::from(u32_at(temp,44)?)!=ids[i]||
            seqs[i]==0||u16_at(temp,16)?!=seqs[i]||u16_at(temp,18)?!=1||record_nlink(temp)?!=1{return Err(EUCLEAN);}
        let a=data_attr_observe(temp,|a|{
            if (a.kind==DATA&&a.named)||(!a.resident&&a.kind!=DATA){return Err(EOPNOTSUPP);}Ok(())
        })?.ok_or(EUCLEAN)?;
        if a.resident||a.named||a.flags!=0||u16_at(a.raw,34)?!=0{return Err(EOPNOTSUPP);}
        let (r,size,init)=a.nonresident(v.geometry,false)?;let rr=r.all()?;
        if rr.is_empty()||rr.len()>32{return Err(EOPNOTSUPP);}
        if size==0||size>8192*B as u64||init!=size||
           u64_at(a.raw,40)?!=size.div_ceil(B as u64)*B as u64{return Err(EOPNOTSUPP);}
        o.logical[i]=size;
        if i==1&&(size>o.logical[0]||size%B as u64!=o.logical[0]%B as u64||
                   (size%B as u64!=0&&size<=B as u64)){return Err(EOPNOTSUPP);}
        let pages=usize::try_from(size.div_ceil(B as u64)).map_err(|_|OVERFLOW)?;
        if pages>[8192,2048][i] || (i==1 && pages>o.pages[0]){return Err(EOPNOTSUPP);}
        o.pages[i]=pages;
        for (j,run) in rr.iter().enumerate(){
            if run.logical%B as u64!=0 || run.bytes==0||run.bytes%B as u64!=0||run.disk==SPARSE||run.disk%B as u64!=0{return Err(EUCLEAN);}
            o.spans[i][j]=pool_map::Span{vcn:usize::try_from(run.logical/B as u64).map_err(|_|OVERFLOW)?,
                lcn:run.disk/B as u64,pages:usize::try_from(run.bytes/B as u64).map_err(|_|OVERFLOW)?};
        }
        o.count[i]=rr.len();
    }
    o.basis(v)?;Ok(())
 })();match derive{Ok(())=>0,Err(e)=>e}
}

#[inline(never)]
fn fragment_seed(v:&Volume,bound:&OriginState,rec:&mut [u8],owner:u64,seq:u16,side:usize)->Res<()>{
    fixup(rec)?;
    if u16_at(rec,22)?!=1||u64_at(rec,32)?!=0||owner<16||u64::from(u32_at(rec,44)?)!=owner||
       seq==0||u16_at(rec,16)?!=seq||u16_at(rec,18)?!=1||record_nlink(rec)?!=1{return Err(EUCLEAN);}
    let a=data_attr_observe(rec,|a|{
        if (a.kind==DATA&&a.named)||(!a.resident&&a.kind!=DATA){return Err(EOPNOTSUPP);} Ok(())
    })?.ok_or(EIO)?;
    if a.resident||a.named||a.flags!=0||u16_at(a.raw,34)?!=0{return Err(EOPNOTSUPP);}
    let (runs,size,init)=a.nonresident(v.geometry,false)?;
    let want=bound.stream(side)?;
    if size!=bound.logical[side]||init!=size||u64_at(a.raw,40)?!=bound.pages[side]as u64*B as u64||
       runs.all()?.len()!=want.len(){return Err(EUCLEAN);}
    for (r,s) in runs.all()?.iter().zip(want){
        if r.logical!=s.vcn as u64*B as u64||r.disk!=s.lcn*B as u64||r.bytes!=s.pages as u64*B as u64{return Err(EUCLEAN);}
    }
    Ok(())
}

const JOINT_CAPACITY:i32=-28;
const PS_MASK:usize=512;
fn ps_map(dims:[usize;2],tail:bool,bytes:&[u8;PS_MASK])->Res<pool_map::WindowMap>{let rank=u64_at(bytes,496)?;let ticks=u64_at(bytes,504)?;
 if (rank==0&&ticks!=0)||ticks>i64::MAX as u64{return Err(EUCLEAN);}
 pool_map::WindowMap::parse(bytes,dims,tail).map_err(|_|EUCLEAN)}
#[no_mangle]
pub unsafe extern "C" fn rntfs_window_valid(n:usize,k:usize,tail:u8,a:*const u8)->i32{
 let Some(a)=(unsafe{a.cast::<[u8;PS_MASK]>().as_ref()})else{return EINVAL;};ps_map([n,k],tail!=0,a).map_or_else(|e|e,|_|0)
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_window_relation(n:usize,k:usize,tail:u8,a:*const u8,b:*const u8)->i32{
 let(Some(a),Some(b))=(unsafe{(a.cast::<[u8;PS_MASK]>().as_ref(),b.cast::<[u8;PS_MASK]>().as_ref())})else{return EINVAL;};
 let got=(||{
 let old=ps_map([n,k],tail!=0,a)?;let new=ps_map([n,k],tail!=0,b)?;
 let prior=u64_at(a,496)?;let current=u64_at(b,496)?;
 if current==0||current<prior||(current==prior&&a[504..]!=b[504..]){return Err(EUCLEAN);}
 old.relation(&new).map_err(|_|EUCLEAN)})();got.map_or_else(|e|e,|_|0)
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_window_propose(target:usize,k:usize,tail:u8,a:*const u8,v:usize,n:usize,out:*mut u8)->i32{
 if a.is_null()||out.is_null(){return EINVAL;}
 let got=(||ps_map([target,k],tail!=0,unsafe{&*a.cast::<[u8;PS_MASK]>()})?.proposed(v,n).map_err(|e|match e{pool_map::Error::Capacity=>EOPNOTSUPP,_=>EUCLEAN}))();
 match got{Ok(b)=>{unsafe{*out.cast::<[u8;PS_MASK]>()=b};0},Err(e)=>e}
}

#[inline(never)]
fn range_record(v:&Volume,rec:&mut [u8],mask:&[u8;PS_MASK],
                owner:usize,basis:native_origins::Basis<'_>,epoch:u64,visible:u64,storage:&mut [Run])->Res<()> {
    let map=ps_map(basis.dims,visible%B as u64!=0,mask)?;let pages=basis.dims[owner];let len=(pages*B) as u64;
    let a=data_attr(rec)?.ok_or(EIO)?;
    let ptr=(a.raw.as_ptr() as usize).checked_sub(rec.as_ptr() as usize).ok_or(EIO)?;
    let pair=usize::from(u16_at(a.raw,32)?);let end=ptr.checked_add(a.raw.len()).ok_or(OVERFLOW)?;
    let used=u32_at(rec,24)? as usize;let allocated=u32_at(rec,28)? as usize;
    if allocated!=RS||used>allocated||end>used||!(4..=8).contains(&(used-end))||
       u32_at(rec,end)?!=0xffff_ffff||pair<64||pair>a.raw.len(){return Err(EOPNOTSUPP);}
    let mut enc=[0u8;RS];
    let limit=if &mask[..4]==b"RWM2"{LAB_NATIVE_RUNS}else{MAX_RUNS};
    let (n,_)=basis.encode(&map,owner,&mut enc,limit).map_err(|e|match e{
        pool_map::Error::Capacity=>JOINT_CAPACITY,_=>EUCLEAN})?;
    let nlen=(pair+n+7)&!7;let newend=ptr+nlen;let newused=newend+(used-end);
    if newused>allocated{return Err(JOINT_CAPACITY);}
    if newused>used&&rec[used..newused].iter().any(|b|*b!=0){return Err(EOPNOTSUPP);}
    rec.copy_within(end..used,newend);
    rec[ptr+pair..newend].fill(0);
    rec[ptr+pair..ptr+pair+n].copy_from_slice(&enc[..n]);
    if newused<used{rec[newused..used].fill(0);}
    rec[ptr+4..ptr+8].copy_from_slice(&(nlen as u32).to_le_bytes());
    rec[24..28].copy_from_slice(&(newused as u32).to_le_bytes());
    // Reparse with native driver, not codec: verify run identity, VCN
    // continuity and complement of all 4096 contiguous preallocated pairs.
    let a=data_attr(rec)?.ok_or(EIO)?;
    // The normal native FILE mapping parser decodes into the separately
    // bounded caller-owned storage. Neither the global 32-run stack type
    // nor unrelated inode capacity is enlarged. No list/sparse/compression.
    let parsed=FileMapping::from_record_with_storage(v,u16_at(rec,16)?,rec,&mut [],
        storage.get_mut(..limit).ok_or(EINVAL)?,EOPNOTSUPP)?;
    if parsed.size!=visible||parsed.initialized!=visible||parsed.resident_len.is_some()||
       parsed.listed||parsed.compression_unit!=0||u64_at(a.raw,40)?!=len{return Err(EUCLEAN);}

    let mut j=0usize;
    for r in parsed.runs.all()?{
        if r.logical!=j as u64*B as u64||r.bytes==0||r.bytes%B as u64!=0{return Err(EUCLEAN);}
        let count=usize::try_from(r.bytes/(B as u64)).map_err(|_|OVERFLOW)?;
        if r.disk==SPARSE||r.disk%B as u64!=0{return Err(EUCLEAN);}
        basis.verify(&map,owner,j,r.disk/B as u64,count).map_err(|_|EUCLEAN)?;
        j=j.checked_add(count).ok_or(OVERFLOW)?;
    }
    if j!=pages{return Err(EUCLEAN);}
    if owner==0 && u64_at(mask,496)?!=0 {
        let ticks=u64_at(mask,504)?;let at=namespace::times_write::si_location(rec,u16_at(rec,16)?)?;
        let stamp=ticks.to_le_bytes();rec.get_mut(at+8..at+16).ok_or(EUCLEAN)?.copy_from_slice(&stamp);
        rec.get_mut(at+16..at+24).ok_or(EUCLEAN)?.copy_from_slice(&stamp);
    }
    let at=usize::from(u16_at(rec,4)?);let seed=u64::from(u16_at(rec,at)?);
    if !(1..=65534).contains(&seed)||epoch==0{return Err(EUCLEAN);}
    let prev=1+(seed-1+(epoch-1)%65534)%65534;
    rec.get_mut(at..at+2).ok_or(EIO)?.copy_from_slice(&(prev as u16).to_le_bytes());
    seal_usa(rec)
}
#[inline(never)]
fn range_expected(v:&Volume,bound:&OriginState,owners:[u64;2],seq:[u16;2],epoch:u64,layout:u64,p:&[u64],
                  base:&[u8],mask:&[u8;PS_MASK],out:&mut [u8],dec:&mut[u8],storage:&mut [Run])->Res<()>{
    if v.geometry.sector!=512||v.geometry.cluster!=B as u64||v.geometry.record_size!=RS||
       v.requires_ro()||epoch>1_000_000||layout>epoch||(layout==0&&mask[..496].iter().any(|b|*b!=0))||base.len()!=2*B||out.len()!=2*B||
       dec.len()!=RS||owners[0]==owners[1]{return Err(EOPNOTSUPP);}
    let blk=[mft_block(v,owners[0])?,mft_block(v,owners[1])?];
    if blk[0]==blk[1]||p.len()!=if blk[0].disk==blk[1].disk{1}else{2}||
       p.first().copied()!=Some(blk[0].disk.min(blk[1].disk))||
       (p.len()==2&&p.get(1).copied()!=Some(blk[0].disk.max(blk[1].disk)))||
       (p.len()==1&&base[B..].iter().any(|z|*z!=0)){return Err(EUCLEAN);}
    out.copy_from_slice(base);
    let basis=bound.basis(v)?;ps_map(bound.pages,bound.logical[0]%B as u64!=0,mask)?;
    for i in 0..2{fragment_seed(v,bound,record_mut(v,blk[i],p,out)?,owners[i],seq[i],i)?;}
    if epoch==0{
        if mask.iter().any(|b|*b!=0){return Err(EUCLEAN);}
        out.copy_from_slice(base);
    }else{
        range_record(v,record_mut(v,blk[0],p,out)?,mask,0,basis,epoch,bound.logical[0],storage)?;
        if layout!=0 {
            range_record(v,record_mut(v,blk[1],p,out)?,mask,1,basis,layout,bound.logical[1],storage)?;
        }else{
            // The immutable reserve FILE has never exchanged ownership.
            // fragment_seed decoded its USA in the output scratch; restore
            // the entire original *encoded* FILE after the validation.
            let origin=out.as_ptr() as usize;
            let reserve=record_mut(v,blk[1],p,out)?;
            let off=(reserve.as_ptr() as usize).checked_sub(origin).ok_or(EIO)?;
            reserve.copy_from_slice(bytes(base,off,RS)?);
        }
    }
    dec.copy_from_slice(record_mut(v,blk[0],p,out)?);fixup(dec)?;
    Ok(())
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_range_expected(state:*const c_void,bind:*const c_void,target:u64,ts:u16,reserved:u64,rs:u16,
    epoch:u64,layout:u64,plan:*const u64,n:usize,base:*const u8,mask:*const u8,out:*mut u8,decoded:*mut u8,
    runs:*mut u64,words:usize)->i32{
    const _:()=assert!(size_of::<Run>()==3*size_of::<u64>());
    if plan.is_null()||!plan.is_aligned()||base.is_null()||mask.is_null()||out.is_null()||decoded.is_null()||
       runs.is_null()||!runs.cast::<Run>().is_aligned()||words!=LAB_NATIVE_RUNS*3||!(1..=2).contains(&n){return EINVAL;}
    let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
    // Private caller owns fixed, disjoint slices of these sizes.
    let m=unsafe{&*mask.cast::<[u8;PS_MASK]>()};
    let p=unsafe{slice::from_raw_parts(plan,n)};let b=unsafe{slice::from_raw_parts(base,2*B)};
    let w=unsafe{slice::from_raw_parts_mut(out,2*B)};let d=unsafe{slice::from_raw_parts_mut(decoded,RS)};
    if bind.is_null()||!bind.cast::<OriginState>().is_aligned(){return EINVAL;}
    let bound=unsafe{&*bind.cast::<OriginState>()};
    // C owns an independent aligned u64 array in its zeroed typed_work.
    let storage=unsafe{slice::from_raw_parts_mut(runs.cast::<Run>(),LAB_NATIVE_RUNS)};
    match range_expected(v,bound,[target,reserved],[ts,rs],epoch,layout,p,b,m,w,d,storage){Ok(())=>0,Err(e)=>e}
}

// Exact capacity of the original last DATA attribute, including the actual
// zero-only expandable tail. The same geometry is rechecked by range_record
// on every selected future FILE, not inferred merely from a run count.
fn pair_room(rec:&[u8])->Res<usize>{
    let a=data_attr(rec)?.ok_or(EUCLEAN)?;
    if a.resident||a.named||a.flags!=0{return Err(EUCLEAN);}
    let ptr=(a.raw.as_ptr() as usize).checked_sub(rec.as_ptr() as usize).ok_or(EUCLEAN)?;
    let pair=usize::from(u16_at(a.raw,32)?);let end=ptr.checked_add(a.raw.len()).ok_or(OVERFLOW)?;
    let used=u32_at(rec,24)? as usize;let allocated=u32_at(rec,28)? as usize;
    if allocated!=RS||used>allocated||end>used||!(4..=8).contains(&(used-end))||
       u32_at(rec,end)?!=0xffff_ffff||pair<64||pair>a.raw.len(){return Err(EUCLEAN);}
    let zeros=rec[used..allocated].iter().take_while(|&&b|b==0).count();
    let ceiling=(used+zeros).checked_sub(ptr).and_then(|n|n.checked_sub(used-end)).ok_or(EUCLEAN)?&!7;
    ceiling.checked_sub(pair).ok_or(EUCLEAN)
}
fn reserve_lcn(basis:native_origins::Basis<'_>,old:&pool_map::WindowMap,lcn:u64)->Res<Option<usize>>{
    let mut v=0;let k=basis.dims[1];
    while v<k{
        let(p,n)=basis.piece(old,1,v).map_err(|_|EUCLEAN)?;
        if n==0||n>k-v{return Err(EUCLEAN);}
        if lcn>=p&&lcn-p<n as u64{return Ok(Some(v+(lcn-p)as usize));}
        v+=n;
    }
    Ok(None)
}
#[inline(never)]
fn plan_interval(basis:native_origins::Basis<'_>,work:&mut pool_map::PlanWorkspace,tail:bool,start:usize,n:usize,
                 mode:u32,room:[usize;2],wire:&mut[u8;PS_MASK])->Res<usize>{
    let old=&work.old;let trial=&mut work.trial;let replay=&mut work.replay;
    let [a,b]=basis.dims;let usable=b-usize::from(tail);
    if !(1..=2).contains(&mode)||n==0||n>usable||start>=a||n>a-start{return Err(EUCLEAN);}
    let terminal=tail&&start+n==a;let full=n-usize::from(terminal);
    // Seven bounded choices, not a scan of all candidate permutations.
    // Every offset is a VCN in the PREDECESSOR reserve. None is physical.
    let mut choices=[None;7];choices[0]=Some(0);
    if mode==2&&full!=0{
        choices[1]=Some(usable-full);
        choices[2]=old.reserve_code(start);
        if start>0{
            let(p,_)=basis.piece(old,0,start-1).map_err(|_|EUCLEAN)?;
            if let Some(after)=p.checked_add(1){choices[3]=reserve_lcn(basis,old,after)?;}
        }
        if start+n<a{
            let(p,_)=basis.piece(old,0,start+n).map_err(|_|EUCLEAN)?;
            if let Some(before)=p.checked_sub(full as u64){choices[4]=reserve_lcn(basis,old,before)?;}
        }else if terminal {
            let(p,_)=basis.piece(old,1,b-1).map_err(|_|EUCLEAN)?;
            if let Some(before)=p.checked_sub(full as u64){choices[4]=reserve_lcn(basis,old,before)?;}
        }
        let(p,_)=basis.piece(old,0,start).map_err(|_|EUCLEAN)?;
        if let Some(before)=p.checked_sub(1){choices[5]=reserve_lcn(basis,old,before)?.and_then(|q|q.checked_add(1));}
        let(p,_)=basis.piece(old,0,start+full-1).map_err(|_|EUCLEAN)?;
        if let Some(after)=p.checked_add(1){choices[6]=reserve_lcn(basis,old,after)?.and_then(|q|q.checked_sub(full));}
    }
    let mut best:Option<[usize;6]>=None;let mut relative=false;
    let mut enc=[0u8;RS];
    for (i,q) in choices.into_iter().enumerate(){
        let Some(q)=q else{continue;};
        if q>usable-full||(full==0&&q!=0)||choices[..i].contains(&Some(q)){continue;}
        match old.propose_into(start,n,q,trial){Ok(())=>{},Err(pool_map::Error::Capacity)=>continue,Err(_)=>return Err(EUCLEAN)}
        relative=true;let mut bytes=[0;2];let mut runs=[0;2];let mut fits=true;
        for owner in 0..2{
            match basis.encode(trial,owner,enc.get_mut(..room[owner]).ok_or(EUCLEAN)?,LAB_NATIVE_RUNS){
                Ok((size,nr))=>{bytes[owner]=size;runs[owner]=nr;},
                Err(pool_map::Error::Capacity)=>{fits=false;break;},Err(_)=>return Err(EUCLEAN)
            }
        }
        if !fits{continue;}
        let score=[runs[0]+runs[1],runs[0].max(runs[1]),runs[0],bytes[0]+bytes[1],trial.relative_runs(),q];
        if best.as_ref().is_none_or(|s|score<*s){
            // Replay the complete exact relation, not the planner's score.
            old.relation_into(trial,replay).map_err(|_|EUCLEAN)?;
            trial.encode_into(wire);best=Some(score);
        }
    }
    let q=best.ok_or(if relative{JOINT_CAPACITY}else{EOPNOTSUPP})?[5];
    trial.parse_into(wire,[a,b],tail).map_err(|_|EUCLEAN)?;old.relation_into(trial,replay).map_err(|_|EUCLEAN)?;
    Ok(q)
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_window_plan(state:*const c_void,bind:*const c_void,target:u64,ts:u16,reserve:u64,rs:u16,
    plan:*const u64,n:usize,base:*const u8,prior:*const u8,start:usize,count:usize,mode:u32,
    scratch:*mut u8,out:*mut u8,slot:*mut usize,maps:*mut u64,words:usize)->i32{
    const _:()=assert!(size_of::<pool_map::PlanWorkspace>()<=384*size_of::<u64>());
    if plan.is_null()||!plan.is_aligned()||base.is_null()||prior.is_null()||scratch.is_null()||out.is_null()||
       slot.is_null()||!slot.is_aligned()||bind.is_null()||!bind.cast::<OriginState>().is_aligned()||
       maps.is_null()||!maps.cast::<pool_map::PlanWorkspace>().is_aligned()||words!=384||!(1..=2).contains(&n){return EINVAL;}
    let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
    let bound=unsafe{&*bind.cast::<OriginState>()};let p=unsafe{slice::from_raw_parts(plan,n)};
    let b=unsafe{slice::from_raw_parts(base,2*B)};let tmp=unsafe{slice::from_raw_parts_mut(scratch,RS)};
    let old=unsafe{&*prior.cast::<[u8;PS_MASK]>()};let wire=unsafe{&mut *out.cast::<[u8;PS_MASK]>()};
    // Private caller owns fresh zeroed, aligned storage. Every field of
    // PlanWorkspace is an integer or bool with a valid all-zero value.
    // No disk-supplied pointer or retained borrow; work is mount serialized.
    let work=unsafe{&mut *maps.cast::<pool_map::PlanWorkspace>()};
    let result=(||->Res<usize>{
        let bl=[mft_block(v,target)?,mft_block(v,reserve)?];
        if bl[0]==bl[1]||p[0]!=bl[0].disk.min(bl[1].disk)||n!=if bl[0].disk==bl[1].disk{1}else{2}||
           (n==2&&p[1]!=bl[0].disk.max(bl[1].disk))||(n==1&&b[B..].iter().any(|&v|v!=0)){return Err(EUCLEAN);}
        let mut room=[0;2];let owners=[target,reserve];let seqs=[ts,rs];
        for i in 0..2{
            let at=p.iter().position(|&x|x==bl[i].disk).ok_or(EUCLEAN)?*B+bl[i].inner;
            tmp.copy_from_slice(bytes(b,at,RS)?);
            // Any malformed/unsupported pinned base is a hard refusal,
            // never a capacity fallback or an excuse to try another route.
            fragment_seed(v,bound,tmp,owners[i],seqs[i],i).map_err(|_|EUCLEAN)?;
            room[i]=pair_room(tmp).map_err(|_|EUCLEAN)?;
        }
        let tail=bound.logical[0]%B as u64!=0;
        let rank=u64_at(old,496)?;let ticks=u64_at(old,504)?;
        if (rank==0&&ticks!=0)||ticks>i64::MAX as u64{return Err(EUCLEAN);}
        work.old.parse_into(old,bound.pages,tail).map_err(|_|EUCLEAN)?;
        plan_interval(bound.basis(v)?,work,tail,start,count,mode,room,wire)
    })();
    match result{Ok(q)=>{unsafe{slot.write(q);}0},Err(e)=>e}
}

// SPDX-License-Identifier: GPL-2.0-only
#[path = "fixed_pack.rs"]
mod fixed_pack;

fn distinct_slices(a:*const u8,an:usize,b:*mut u8,bn:usize)->bool{
    if a.is_null()||b.is_null(){return false;}
    let x=a as usize;let y=b as usize;
    match (x.checked_add(an),y.checked_add(bn)){
        (Some(xe),Some(ye))=>xe<=y||ye<=x,
        _=>false,
    }
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_fixed_pack(raw:*const u8,n:usize,packed:*mut u8,cap:usize)->i32{
    if n<2*B||n>8*B||n%(2*B)!=0||cap!=n||!distinct_slices(raw,n,packed,cap){return EINVAL;}
    let a=unsafe{slice::from_raw_parts(raw,n)};let b=unsafe{slice::from_raw_parts_mut(packed,cap)};
    match fixed_pack::encode(a,b){Ok(v)=>v as i32,Err(_)=>EINVAL}
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_fixed_unpack(packed:*const u8,storage:usize,used:usize,raw:*mut u8,n:usize)->i32{
    if n<2*B||n>8*B||n%(2*B)!=0||storage==0||storage>n-B||storage%B!=0||
       used>storage||!distinct_slices(packed,storage,raw,n){return EINVAL;}
    let a=unsafe{slice::from_raw_parts(packed,storage)};let b=unsafe{slice::from_raw_parts_mut(raw,n)};
    match fixed_pack::decode(a,used,b){Ok(())=>0,Err(_)=>EUCLEAN}
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_fixed_verify(packed:*const u8,storage:usize,used:usize,raw:*const u8,n:usize)->i32{
    if n<2*B||n>8*B||n%(2*B)!=0||storage==0||storage>n-B||storage%B!=0||
       used>storage||!distinct_slices(packed,storage,raw.cast_mut(),n){return EINVAL;}
    let a=unsafe{slice::from_raw_parts(packed,storage)};let b=unsafe{slice::from_raw_parts(raw,n)};
    match fixed_pack::verify(a,used,b){Ok(())=>0,Err(_)=>EUCLEAN}
}
