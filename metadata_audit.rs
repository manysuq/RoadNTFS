// SPDX-License-Identifier: GPL-2.0-only
//! Experimental journal-wide ownership audit. The ranges used for resident
//! MFT mutations or bitmap updates must be exclusively owned by the NTFS
//! metadata attributes that describe them. On recovery audit the validated
//! saved old image overlay BEFORE replaying even a single block.
use super::*;

const B: usize = 4096;
#[derive(Clone,Copy)]
pub(crate) struct Overlay<'a> { pub(crate) plan:&'a [u64], pub(crate) old:&'a [u8] }
impl<'a> Overlay<'a> {
    fn block(self,disk:u64)->Res<Option<&'a [u8]>> {
        if self.old.len()!=self.plan.len().checked_mul(B).ok_or(OVERFLOW)? {return Err(EINVAL);}
        for (i,p) in self.plan.iter().enumerate(){if *p==disk{return Ok(Some(bytes(self.old,i.checked_mul(B).ok_or(OVERFLOW)?,B)?));}}
        Ok(None)
    }
}
fn old_record<'a>(v:&Volume,ctx:*mut c_void,n:u64,scratch:&'a mut [u8],overlay:Option<Overlay<'_>>)->Res<&'a [u8]> {
    if let Some(o)=overlay {
        let loc=mft_block(v,n)?;
        if let Some(block)=o.block(loc.disk)? {
            let rec=scratch.get_mut(..v.geometry.record_size).ok_or(EIO)?;
            rec.copy_from_slice(bytes(block,loc.inner,v.geometry.record_size)?);
            if rec.get(..4)==Some(&[0,0,0,0]){return Err(ENOENT);}
            fixup(rec)?;
            if u16_at(rec,22)?&1==0{return Err(ENOENT);}
            if u16_at(rec,16)?==0{return Err(EUCLEAN);}
            return Ok(rec);
        }
    }
    v.raw_record(ctx,n,scratch)
}

// Stream the same bounded signed mapping pairs used by the parser, without
// instantiating large Runs stack values in a nested journal recovery chain.
#[derive(Clone,Copy)]
struct RunList<'a>{encoded:&'a [u8],g:Geometry,sparse:bool}
impl<'a> RunList<'a>{
    fn new(a:Attr<'a>,g:Geometry,sparse:bool)->Res<Self>{
        if a.resident||u64_at(a.raw,16)?!=0{return Err(EOPNOTSUPP);}
        let off=u16_at(a.raw,32)? as usize;if off<64{return Err(EIO);}
        Ok(Self{encoded:a.raw.get(off..).ok_or(EIO)?,g,sparse})
    }
    fn each(self,mut f:impl FnMut(usize,Run)->Res<()>)->Res<(usize,u64)>{
        let(mut at,mut lcn,mut logical,mut count)=(0usize,0i64,0u64,0usize);
        loop{
            let head=*self.encoded.get(at).ok_or(EIO)?;
            if head==0{return Ok((count,logical));}
            if count>=MAX_RUNS{return Err(EOPNOTSUPP);}
            at=at.checked_add(1).ok_or(OVERFLOW)?;
            let nb=(head&15) as usize;let ob=(head>>4) as usize;
            let clusters=little_var(bytes(self.encoded,at,nb)?)?;
            if clusters==0||ob>8{return Err(EIO);}
            at=at.checked_add(nb).ok_or(OVERFLOW)?;
            let len=clusters.checked_mul(self.g.cluster).ok_or(OVERFLOW)?;
            let disk=if ob==0{if !self.sparse{return Err(EOPNOTSUPP);}SPARSE}else{
                lcn=lcn.checked_add(signed_var(bytes(self.encoded,at,ob)?)?).ok_or(OVERFLOW)?;
                if lcn<0{return Err(EIO);}
                let disk=(lcn as u64).checked_mul(self.g.cluster).ok_or(OVERFLOW)?;
                if disk.checked_add(len).ok_or(OVERFLOW)?>self.g.volume_bytes{return Err(EIO);}disk
            };
            at=at.checked_add(ob).ok_or(OVERFLOW)?;
            f(count,Run{logical,bytes:len,disk})?;
            count=count.checked_add(1).ok_or(OVERFLOW)?;
            logical=logical.checked_add(len).ok_or(OVERFLOW)?;
        }
    }
    fn check_full(self,a:Attr<'_>)->Res<u64>{
        let (_,covered)=self.each(|i,r|{
            if r.disk==SPARSE{return Err(EUCLEAN);}
            self.each(|j,other|{if j<i&&overlap(r,other)?{return Err(EUCLEAN);}Ok(())})?;
            Ok(())
        })?;
        if covered==0||covered!=u64_at(a.raw,40)?||u64_at(a.raw,24)?.checked_add(1)!=Some(covered.checked_div(self.g.cluster).ok_or(EIO)?) {return Err(EUCLEAN);}
        Ok(covered)
    }
}
#[derive(Clone,Copy)]
enum Bitmap<'a>{Inline(&'a [u8]),Disk{list:RunList<'a>,size:u64}}
impl<'a> Bitmap<'a>{
    fn open(a:Attr<'a>,v:&Volume,bits:u64)->Res<Self>{
        if a.named||a.flags!=0{return Err(EOPNOTSUPP);}
        let required=bits.checked_add(7).ok_or(OVERFLOW)?/8;
        if a.resident{
            let b=a.value()?;if (b.len() as u64)<required{return Err(EUCLEAN);}return Ok(Self::Inline(b));
        }
        let list=RunList::new(a,v.geometry,false)?;
        let allocated=list.check_full(a)?;let size=u64_at(a.raw,48)?;let init=u64_at(a.raw,56)?;
        if size!=init||size<required||size>allocated{return Err(EUCLEAN);}
        Ok(Self::Disk{list,size})
    }
    fn overlaps(self,r:Run)->Res<bool>{
        let mut yes=false;
        if let Self::Disk{list,..}=self{list.each(|_,other|{yes|=overlap(r,other)?;Ok(())})?;}
        Ok(yes)
    }
    fn byte(self,v:&Volume,ctx:*mut c_void,off:u64,old:Option<Overlay<'_>>)->Res<u8>{
        match self{
            Self::Inline(b)=>Ok(*b.get(usize::try_from(off).map_err(|_|OVERFLOW)?).ok_or(EIO)?),
            Self::Disk{list,size}=>{
                if off>=size{return Err(EIO);}
                let mut disk=None;
                list.each(|_,r|{
                    if off>=r.logical&&off<r.logical.checked_add(r.bytes).ok_or(OVERFLOW)?{
                        if disk.is_some()||r.disk==SPARSE{return Err(EUCLEAN);}
                        disk=Some(r.disk.checked_add(off.checked_sub(r.logical).ok_or(EIO)?).ok_or(OVERFLOW)?);
                    }Ok(())
                })?;
                let disk=disk.ok_or(EIO)?;
                if let Some(o)=old{let base=disk&!4095;if let Some(b)=o.block(base)?{
                    return Ok(*b.get(disk.checked_sub(base).ok_or(EIO)? as usize).ok_or(EIO)?);
                }}
                let mut b=[0u8;1];disk_read(ctx,v.geometry.volume_bytes,disk,&mut b)?;Ok(b[0])
            }
        }
    }
}
struct Cursor{at:u64,byte:u8}
impl Cursor{
    fn new()->Self{Self{at:u64::MAX,byte:0}}
    fn bit(&mut self,bitmap:Bitmap<'_>,v:&Volume,ctx:*mut c_void,n:u64,old:Option<Overlay<'_>>)->Res<bool>{
        if n/8!=self.at{self.at=n/8;self.byte=bitmap.byte(v,ctx,self.at,old)?;}
        Ok(self.byte&(1u8<<(n%8))!=0)
    }
}
fn allocated_run(v:&Volume,ctx:*mut c_void,b:Bitmap<'_>,r:Run,old:Option<Overlay<'_>>,cursor:&mut Cursor,remaining:&mut u64)->Res<()> {
    if r.disk==SPARSE||r.disk.checked_rem(v.geometry.cluster)!=Some(0)||r.bytes.checked_rem(v.geometry.cluster)!=Some(0){return Err(EUCLEAN);}
    let first=r.disk.checked_div(v.geometry.cluster).ok_or(EIO)?;
    let end=first.checked_add(r.bytes.checked_div(v.geometry.cluster).ok_or(EIO)?).ok_or(OVERFLOW)?;
    *remaining=remaining.checked_sub(end.checked_sub(first).ok_or(EIO)?).ok_or(EOPNOTSUPP)?;
    for c in first..end {if !cursor.bit(b,v,ctx,c,old)?{return Err(EUCLEAN);}}
    Ok(())
}

// Use three separately allocated record scratch areas and no unbounded
// stack objects. The clean mount check establishes ownership invariant;
// supported mutations preserve it, and per-allocation/index proofs cover
// any newly allocated region. Recheck old overlay before crash replay.
#[inline(never)]
pub(crate) fn prove(v:&Volume,ctx:*mut c_void,old:Option<Overlay<'_>>,mft_buf:&mut [u8],volume_buf:&mut [u8],scratch:&mut [u8])->Res<()> {
    prove_inner(v,ctx,old,None,mft_buf,volume_buf,scratch)
}
#[derive(Clone,Copy)]
struct SpareInit { mirror:u64, new_records:u64, log:journal::Desc, allocate:Option<u64> }
/// Added proof for the mount-only MFT spare operation. The existing full
/// MFT allocation is already exclusively checked by prove_inner; prove the
/// independent record1 mirror allocation and that the newly initialized
/// slots fit the existing bitmap and all have clear bits in the old view.
#[inline(never)]
pub(crate) fn prove_mft_init(v:&Volume,ctx:*mut c_void,old:Option<Overlay<'_>>,mirror:u64,new_records:u64,log:&journal::Desc,mft_buf:&mut[u8],volume_buf:&mut[u8],scratch:&mut[u8])->Res<()> {
    if v.geometry.cluster!=4096 || v.geometry.record_size!=1024 || v.geometry.sector!=512
        || new_records<=v.records || new_records.checked_sub(v.records).ok_or(EIO)?>4
        || new_records>MAX_RECORDS || new_records%4!=0 {return Err(EOPNOTSUPP);}
    prove_inner(v,ctx,old,Some(SpareInit{mirror,new_records,log:*log,allocate:None}),mft_buf,volume_buf,scratch)
}
/// Resolve one full physical $Bitmap block for a candidate LCN. The
/// metadata ownership proof below independently validates the exact old bit.
#[inline(never)]
pub(crate) fn mft_allocate_bitmap(v:&Volume,ctx:*mut c_void,lcn:u64,scratch:&mut[u8])->Res<(u64,usize,u8)> {
    let r=v.record(ctx,6,scratch)?;
    if u64_at(r,32)?!=0{return Err(EUCLEAN);}
    let clusters=v.geometry.volume_bytes.checked_div(v.geometry.cluster).ok_or(EIO)?;
    if lcn<16 || lcn>=clusters.checked_sub(1).ok_or(EIO)?{return Err(EOPNOTSUPP);}
    let b=Bitmap::open(data_attr(r)?.ok_or(EUCLEAN)?,v,clusters)?;
    let Bitmap::Disk{list,size}=b else{return Err(EOPNOTSUPP);};
    let byte=lcn/8;if byte>=size{return Err(EIO);}
    let start=byte&!4095;let end=start.checked_add(B as u64).ok_or(OVERFLOW)?;
    let mut disk=None;
    list.each(|_,r|{if start>=r.logical && end<=r.logical.checked_add(r.bytes).ok_or(OVERFLOW)?{
        let p=r.disk.checked_add(start.checked_sub(r.logical).ok_or(EIO)?).ok_or(OVERFLOW)?;
        if r.disk==SPARSE || disk.replace(p).is_some(){return Err(EUCLEAN);}
    }Ok(())})?;
    Ok((disk.ok_or(EUCLEAN)?,usize::try_from(byte.checked_sub(start).ok_or(EIO)?).map_err(|_|OVERFLOW)?,1u8<<(lcn%8)))
}
#[inline(never)]
pub(crate) fn prove_mft_allocate(v:&Volume,ctx:*mut c_void,old:Option<Overlay<'_>>,mirror:u64,new_records:u64,log:&journal::Desc,candidate:u64,mft_buf:&mut[u8],volume_buf:&mut[u8],scratch:&mut[u8])->Res<()> {
    if v.geometry.cluster!=4096 || v.geometry.record_size!=1024 || v.geometry.sector!=512
      || v.records%4!=0 || v.records.checked_add(4)!=Some(new_records) || new_records>MAX_RECORDS
      || candidate%4096!=0 || candidate<16*4096 || candidate.checked_add(4096).ok_or(OVERFLOW)?>=v.geometry.volume_bytes {return Err(EOPNOTSUPP);}
    prove_inner(v,ctx,old,Some(SpareInit{mirror,new_records,log:*log,allocate:Some(candidate)}),mft_buf,volume_buf,scratch)
}
#[inline(never)]
fn prove_inner(v:&Volume,ctx:*mut c_void,old:Option<Overlay<'_>>,spare:Option<SpareInit>,mft_buf:&mut [u8],volume_buf:&mut [u8],scratch:&mut [u8])->Res<()> {
    if v.requires_ro(){return Err(EOPNOTSUPP);}
    let mft=old_record(v,ctx,0,mft_buf,old)?;
    let a=data_attr(mft)?.ok_or(EUCLEAN)?;
    if a.flags!=0{return Err(EUCLEAN);}
    let mftr=RunList::new(a,v.geometry,false)?;mftr.check_full(a)?;
    let (n,c)=mftr.each(|i,r|{if v.mft.values.get(i)!=Some(&r){return Err(EUCLEAN);}Ok(())})?;
    if n!=v.mft.count||c!=v.mft.covered{return Err(EUCLEAN);}
    let mut mft_bitmap=None;
    visit(mft,|a| {if a.kind==BITMAP&&!a.named{if mft_bitmap.is_some(){return Err(EUCLEAN);}mft_bitmap=Some(Bitmap::open(a,v,spare.map_or(v.records,|s|s.new_records))?);}Ok(())})?;
    let mb=mft_bitmap.ok_or(EUCLEAN)?;
    let vol=old_record(v,ctx,6,volume_buf,old)?;
    let clusters=v.geometry.volume_bytes.checked_div(v.geometry.cluster).ok_or(EIO)?;
    let vb=Bitmap::open(data_attr(vol)?.ok_or(EUCLEAN)?,v,clusters)?;
    let candidate=spare.and_then(|s|s.allocate).map(|disk|Run{logical:0,disk,bytes:B as u64});
    if let Some(r)=candidate {if Cursor::new().bit(vb,v,ctx,r.disk/v.geometry.cluster,old)?{return Err(EUCLEAN);}}
    let mirror = if let Some(s)=spare {
        let root_seq=u16_at(old_record(v,ctx,5,scratch,old)?,16)?;
        let r=old_record(v,ctx,1,scratch,old)?;
        if u16_at(r,22)?&2!=0 || u64_at(r,32)?!=0
            || !record_has_name(r,5,root_seq,b"$\0M\0F\0T\0M\0i\0r\0r\0",3)? {return Err(EUCLEAN);}
        let a=data_attr(r)?.ok_or(EUCLEAN)?;
        if a.flags!=0 || u16_at(a.raw,34)?!=0 || u64_at(a.raw,48)?!=B as u64 || u64_at(a.raw,56)?!=B as u64 {return Err(EUCLEAN);}
        let list=RunList::new(a,v.geometry,false)?;
        if list.check_full(a)?!=B as u64 {return Err(EUCLEAN);}
        let mut selected=None;
        let (count,_)=list.each(|_,r|{if selected.replace(r).is_some(){return Err(EUCLEAN);}Ok(())})?;
        let r=selected.ok_or(EUCLEAN)?;
        if count!=1 || r.logical!=0 || r.bytes!=B as u64 || r.disk!=s.mirror {return Err(EUCLEAN);}
        let mut bits=Cursor::new();
        for n in v.records..s.new_records {if bits.bit(mb,v,ctx,n,old)?{return Err(EUCLEAN);}}
        Some(r)
    } else {None};
    // Recovery may have a torn active MFT block, so do not defer the
    // reserved journal ownership check to a live mapping scan *after*
    // replay. Prove its exact old-view record and exclusive allocation in
    // the same overlay audit, before trusting any logged physical target.
    let log_run = if let Some(s)=spare {
        let log=s.log;
        if log.number<16 || log.number>=v.records || log.sequence==0
            || log.bytes!=journal::JOURNAL_BYTES || log.volume_bytes!=v.geometry.volume_bytes
            || log.serial!=v.geometry.serial || log.base% B as u64!=0 {return Err(EUCLEAN);}
        let r=old_record(v,ctx,log.number,scratch,old)?;
        if u16_at(r,16)?!=log.sequence || u16_at(r,22)?&2!=0 || u64_at(r,32)?!=0 || u32_at(r,44)? as u64!=log.number {return Err(EUCLEAN);}
        let a=data_attr(r)?.ok_or(EUCLEAN)?;
        if a.flags!=0 || u16_at(a.raw,34)?!=0 || u64_at(a.raw,48)?!=log.bytes || u64_at(a.raw,56)?!=log.bytes {return Err(EUCLEAN);}
        let list=RunList::new(a,v.geometry,false)?;
        if list.check_full(a)?!=log.bytes {return Err(EUCLEAN);}
        let mut selected=None;
        let (count,_)=list.each(|_,r|{if selected.replace(r).is_some(){return Err(EUCLEAN);}Ok(())})?;
        let r=selected.ok_or(EUCLEAN)?;
        if count!=1 || r.logical!=0 || r.bytes!=log.bytes || r.disk!=log.base {return Err(EUCLEAN);}
        Some(r)
    } else {None};
    let mut cursor=Cursor::new();
    let mut remaining=1u64<<20; // bound mount/recovery audit work
    mftr.each(|_,r|allocated_run(v,ctx,vb,r,old,&mut cursor,&mut remaining))?;
    for region in [mb,vb]{if let Bitmap::Disk{list,..}=region{list.each(|_,r|allocated_run(v,ctx,vb,r,old,&mut cursor,&mut remaining))?;}}
    if let Some(r)=mirror {allocated_run(v,ctx,vb,r,old,&mut cursor,&mut remaining)?;}
    if let Some(r)=log_run {allocated_run(v,ctx,vb,r,old,&mut cursor,&mut remaining)?;}
    let mut used=Cursor::new();let mut owners=0u8;
    for n in 0..v.records{
        let active=used.bit(mb,v,ctx,n,old)?;
        let rec=match old_record(v,ctx,n,scratch,old){Ok(r) if active=>r,Ok(_)=>return Err(EUCLEAN),Err(ENOENT) if !active=>continue,Err(ENOENT)=>return Err(EUCLEAN),Err(e)=>return Err(e)};
        if u64_at(rec,32)?!=0{return Err(EOPNOTSUPP);}
        visit(rec,|a|{
            if a.kind==ATTR_LIST{return Err(EOPNOTSUPP);}
            let mft_owner=n==0&&a.kind==DATA&&!a.named;
            let mb_owner=n==0&&a.kind==BITMAP&&!a.named;
            let vb_owner=n==6&&a.kind==DATA&&!a.named;
            let mirror_owner=mirror.is_some()&&n==1&&a.kind==DATA&&!a.named;
            let log_owner=spare.is_some_and(|s|n==s.log.number&&a.kind==DATA&&!a.named);
            let which=if mft_owner{1}else if mb_owner{2}else if vb_owner{4}else if mirror_owner{8}else if log_owner{16}else{0};
            if which!=0{if owners&which!=0||a.flags!=0{return Err(EUCLEAN);}owners|=which;}
            if a.resident {if mft_owner||mirror_owner||log_owner{return Err(EUCLEAN);}return Ok(());}
            let list=RunList::new(a,v.geometry,true)?;
            let (_,covered)=list.each(|_,r|{
                if r.disk==SPARSE{return Ok(());}
                if let Some(c)=candidate{if overlap(r,c)?{return Err(EUCLEAN);}}
                if !mft_owner {for other in v.mft.all()? {if overlap(r,*other)?{return Err(EUCLEAN);}}}
                if !mb_owner&&mb.overlaps(r)?{return Err(EUCLEAN);}
                if !vb_owner&&vb.overlaps(r)?{return Err(EUCLEAN);}
                if !mirror_owner {if let Some(m)=mirror {if overlap(r,m)? {return Err(EUCLEAN);}}}
                if !log_owner {if let Some(m)=log_run {if overlap(r,m)? {return Err(EUCLEAN);}}}
                Ok(())
            })?;
            let clusters=covered.checked_div(v.geometry.cluster).ok_or(EIO)?;
            if clusters!=0&&u64_at(a.raw,24)?.checked_add(1)!=Some(clusters){return Err(EUCLEAN);}
            Ok(())
        })?;
    }
    if owners != if mirror.is_some(){31}else{7}{return Err(EUCLEAN);}
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{vec, vec::Vec, fs};
    fn g()->Geometry {
        Geometry { volume_bytes:4096*1000, sector:512,cluster:4096,
            record_size:1024,mft_offset:4096,serial:1 }
    }
    fn compare(encoded:&[u8],sparse:bool) {
        let list=RunList{encoded,g:g(),sparse};
        let mut got=Vec::new();
        let checked=list.each(|_,r|{got.push(r);Ok(())});
        let baseline=Runs::decode(encoded,g(),sparse);
        match (checked,baseline) {
            (Ok((n,len)),Ok(runs))=>{
                assert_eq!(n,runs.count);assert_eq!(len,runs.covered);
                assert!(got.as_slice()==runs.all().unwrap());
            }
            (Err(_),Err(_))=>{},
            _=>panic!("mapping pair parser disagrees for {:?}",encoded),
        }
    }
    #[test]
    fn streamed_mapping_matches_checked_decoder_and_malformed_inputs() {
        for encoded in [&[0x11,2,50,0x01,3,0x11,1,0xf6,0][..],
                        &[0x21,0,1,0x88,0][..], &[0x11,0,1,0][..],
                        &[0x91,1,0xff][..], &[0x11,1,0xff,0][..]] {
            compare(encoded,true);
            compare(encoded,false);
        }
        let mut random=0xf132ac98bc23u64;
        let mut encoded=[0u8;96];
        for i in 0..8000 {
            for x in &mut encoded {
                random^=random<<13;random^=random>>7;random^=random<<17;*x=random as u8;
            }
            compare(&encoded[..i%encoded.len()], i%2==0);
        }
    }
    #[test]
    fn overlay_exact_physical_blocks_and_size() {
        let p=[0x1000,0x8000];
        let mut b=vec![0u8;2*B];b[..B].fill(0x11);b[B..].fill(0x22);
        let o=Overlay{plan:&p,old:&b};
        assert_eq!(o.block(p[0]).unwrap().unwrap(),&b[..B]);
        assert_eq!(o.block(p[1]).unwrap().unwrap(),&b[B..]);
        assert_eq!(o.block(p[1]+1),Ok(None));
        assert_eq!(Overlay{plan:&p,old:&b[..B]}.block(p[0]),Err(EINVAL));
    }
    #[test]
    fn global_ownership_real_mkntfs_fixture_and_old_mft_overlay() {
        let mut image=fs::read("images/good.img").unwrap();
        let ctx=(&mut image as *mut Vec<u8>).cast();
        let mut d=[0u8;MAX_RECORD];let mut f=[0u8;MAX_RECORD];let mut a=[0u8;MAX_RECORD];
        let v=Volume::open(ctx,image.len() as u64,&mut a).unwrap();
        assert_eq!(prove(&v,ctx,None,&mut d,&mut f,&mut a),Ok(()));
        // A torn unrelated active FILE is a refusal unless a validated old
        // overlay restores the entire physical MFT block for this check.
        let loc=mft_block(&v,6).unwrap();let pos=loc.disk as usize;
        let old=image[pos..pos+B].to_vec();image[pos+loc.inner]^=0x40;
        assert!(prove(&v,ctx,None,&mut d,&mut f,&mut a).is_err());
        assert_eq!(prove(&v,ctx,Some(Overlay{plan:&[loc.disk],old:&old}),
            &mut d,&mut f,&mut a),Ok(()));
    }
}
