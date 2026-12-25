// SPDX-License-Identifier: GPL-2.0-only
//! Experimental one-cluster allocation: resident -> ordinary nonresident
//! DATA only, on 4KiB clusters / 1KiB FILE records. No MFT/index growth,
//! attr lists, sparse/compressed/encrypted/multilink/ADS writes or freeing
//! the cluster. Every write is journaled as five exact physical blocks.
#![cfg_attr(test, allow(dead_code))]
use super::*;
#[path = "grow_one.rs"]
pub(crate) mod grow_one;

pub(crate) const ALLOC_BLOCKS: usize = 5;
pub(crate) const ALLOC_BYTES: usize = ALLOC_BLOCKS * 4096;
const CLUSTER: u64 = 4096;
// Deliberate prototype bound, including full MFT ownership scan.
const MAX_CLUSTERS: u64 = 1 << 20; // <4GiB allocated geometry
const FIRST_LCN: u64 = 16;

// The existing small-map destructive metadata kinds have 4..8 physical
// targets. Opt-in batching uses one header/scratch block PLUS exact old
// pictures; the original single-block workspace is unchanged by default.
fn small_metadata_workspace_len(count:usize, len:usize)->Res<usize> {
    if !(4..=8).contains(&count) {return Err(EINVAL);}
    let batch=journal::metadata_workspace_bytes(count)?;
    if len!=MAX_RECORD && len!=batch {return Err(EINVAL);}
    Ok(len)
}

#[cfg(test)]
#[test]
fn small_metadata_workspace_exact_bound() {
    for count in 4..=8 {
        let full=(count+1)*MAX_RECORD;
        assert_eq!(small_metadata_workspace_len(count,MAX_RECORD),Ok(MAX_RECORD));
        assert_eq!(small_metadata_workspace_len(count,full),Ok(full));
        for bad in [0,MAX_RECORD-1,MAX_RECORD+1,full-1,full+1,usize::MAX] {
            assert_eq!(small_metadata_workspace_len(count,bad),Err(EINVAL));
        }
    }
    for count in [0,3,9,usize::MAX] {assert_eq!(small_metadata_workspace_len(count,MAX_RECORD),Err(EINVAL));}
}

fn alloc_geometry(v: &Volume) -> Res<u64> {
    let total = v.geometry.volume_bytes.checked_div(CLUSTER).ok_or(EIO)?;
    if v.geometry.cluster != CLUSTER
        || v.geometry.record_size != 1024
        || v.mft_listed
        || total <= FIRST_LCN + 1
        || total > MAX_CLUSTERS
    {
        return Err(EOPNOTSUPP);
    }
    Ok(total)
}

pub(super) fn volume_bitmap(v: &Volume, ctx: *mut c_void, scratch: &mut [u8]) -> Res<BitmapMap> {
    let total = alloc_geometry(v)?;
    let record = v.record(ctx, 6, scratch)?;
    if u64_at(record, 32)? != 0 {
        return Err(EUCLEAN);
    }
    let a = data_attr(record)?.ok_or(EUCLEAN)?;
    if a.resident || a.flags != 0 || a.named {
        return Err(EOPNOTSUPP);
    }
    let (runs, size, initialized) = a.nonresident(v.geometry, false)?;
    if runs.count == 0
        || initialized != size
        || size < total.checked_add(7).ok_or(OVERFLOW)? / 8
        || u64_at(a.raw, 40)? != runs.covered
    {
        return Err(EUCLEAN);
    }
    let entries = runs.values.get(..runs.count).ok_or(EIO)?;
    for (i, r) in entries.iter().enumerate() {
        if r.disk == SPARSE || r.bytes == 0 || r.disk % CLUSTER != 0 || r.bytes % CLUSTER != 0 {
            return Err(EUCLEAN);
        }
        for previous in entries.get(..i).ok_or(EIO)? {
            if overlap(*r, *previous)? {
                return Err(EUCLEAN);
            }
        }
    }
    Ok(BitmapMap {
        runs,
        size,
        initialized,
    })
}

#[derive(Clone, Copy)]
struct AllocationPlacement {
    dirty: MftBlock,
    data: u64,
    bitmap: BitmapBlock,
    target: MftBlock,
    parent: MftBlock,
}
impl AllocationPlacement {
    fn plan(&self) -> [u64; ALLOC_BLOCKS] {
        [
            self.dirty.disk,
            self.data,
            self.bitmap.disk,
            self.target.disk,
            self.parent.disk,
        ]
    }
}

fn allocation_placement(
    v: &Volume,
    j: &journal::Desc,
    b: &BitmapMap,
    parent: u64,
    number: u64,
    lcn: u64,
) -> Res<AllocationPlacement> {
    let total = alloc_geometry(v)?;
    if lcn < FIRST_LCN || lcn >= total - 1 {
        return Err(EUCLEAN);
    }
    let p = resize_placement(v, j, parent, number)?;
    let bitmap = bitmap_block(v, b, lcn)?;
    let data = lcn.checked_mul(CLUSTER).ok_or(OVERFLOW)?;
    let p = AllocationPlacement {
        dirty: p.dirty,
        data,
        bitmap,
        target: p.target,
        parent: p.parent,
    };
    let plan = p.plan();
    let jend = j.base.checked_add(j.bytes).ok_or(OVERFLOW)?;
    let anchor = mft_block(v, j.number)?;
    let root = mft_block(v, 5)?;
    for (i, disk) in plan.iter().enumerate() {
        let end = disk.checked_add(CLUSTER).ok_or(OVERFLOW)?;
        if *disk < 16 * 1024
            || *disk % CLUSTER != 0
            || end > v.geometry.volume_bytes
            || *disk == anchor.disk
            || *disk == root.disk
            || (*disk < jend && j.base < end)
            || plan.get(..i).ok_or(EIO)?.contains(disk)
        {
            return Err(EUCLEAN);
        }
    }
    // Candidate and volume bitmap must not alias *any* allocated MFT
    // block (not merely the three touched records). The full attribute
    // scan below additionally checks $MFTMirr, $Boot, $BadClus, journal,
    // every directory/index and other named/unnamed data stream.
    for disk in [data, bitmap.disk] {
        let candidate = Run {
            logical: 0,
            bytes: CLUSTER,
            disk,
        };
        for r in v.mft.values.get(..v.mft.count).ok_or(EIO)? {
            if overlap(candidate, *r)? {
                return Err(EUCLEAN);
            }
        }
    }
    Ok(p)
}

// Only expose the checked native bitmap location to the allocated-I30
// deletion path, rather than duplicating geometry or journal overlap checks.
pub(super) fn index_release_bit(v:&Volume,j:&journal::Desc,b:&BitmapMap,parent:u64,number:u64,disk:u64)->Res<BitmapBlock>{
    if disk%CLUSTER!=0{return Err(EUCLEAN);}
    Ok(allocation_placement(v,j,b,parent,number,disk/CLUSTER)?.bitmap)
}

fn select_lcn(v: &Volume, ctx: *mut c_void, b: &BitmapMap, scratch: &mut [u8]) -> Res<u64> {
    let limit = alloc_geometry(v)? - 1;
    let end = limit.checked_add(7).ok_or(OVERFLOW)? / 8;
    let mut at = FIRST_LCN / 8;
    while at < end {
        let n = end.checked_sub(at).ok_or(EIO)?.min(scratch.len() as u64) as usize;
        if n == 0 {
            return Err(EIO);
        }
        let buf = scratch.get_mut(..n).ok_or(EIO)?;
        b.runs.read(ctx, v.geometry, at, buf)?;
        for (i, val) in buf.iter().enumerate() {
            if *val == 0xff {
                continue;
            }
            let base = at
                .checked_add(i as u64)
                .and_then(|b| b.checked_mul(8))
                .ok_or(OVERFLOW)?;
            for bit in 0u8..8 {
                let lcn = base.checked_add(bit as u64).ok_or(OVERFLOW)?;
                if lcn >= FIRST_LCN && lcn < limit && val & (1u8 << bit) == 0 {
                    return Ok(lcn);
                }
            }
        }
        at = at.checked_add(n as u64).ok_or(OVERFLOW)?;
    }
    Err(ENOSPC)
}

#[derive(Clone, Copy)]
struct AuditOverlay<'a> {
    blocks: &'a [u8],
    mft: [(u64, usize); 3], // physical disk offset, index in old snapshot
    bitmap: Option<(u64, usize)>,
    mft_bitmap: Option<(u64,usize)>,
}
impl<'a> AuditOverlay<'a> {
    fn allocation(p: AllocationPlacement, blocks: &'a [u8]) -> Self {
        Self {
            blocks,
            mft: [(p.dirty.disk, 0), (p.target.disk, 3), (p.parent.disk, 4)],
            bitmap: Some((p.bitmap.disk, 2)),
            mft_bitmap: None,
        }
    }
    fn grow(p: AllocationPlacement, blocks: &'a [u8]) -> Self {
        Self {
            blocks,
            mft: [(p.dirty.disk, 0), (p.target.disk, 2), (p.parent.disk, 3)],
            bitmap: None,
            mft_bitmap: None,
        }
    }
    fn free(p: AllocationPlacement, blocks: &'a [u8]) -> Self {
        Self {
            blocks,
            mft: [(p.dirty.disk, 0), (p.target.disk, 1), (p.parent.disk, 2)],
            bitmap: Some((p.bitmap.disk, 3)),
            mft_bitmap: None,
        }
    }
    fn two(p: AllocationPlacement, blocks: &'a [u8]) -> Self {
        Self {
            blocks,
            mft: [(p.dirty.disk, 0), (p.target.disk, 4), (p.parent.disk, 5)],
            bitmap: Some((p.bitmap.disk, 3)),
            mft_bitmap: None,
        }
    }
    fn mapped(p: AllocationPlacement, blocks: &'a [u8], n: usize) -> Self {
        Self {
            blocks,
            mft: [
                (p.dirty.disk, 0),
                (p.target.disk, n + 1),
                (p.parent.disk, n + 2),
            ],
            bitmap: None,
            mft_bitmap: None,
        }
    }
    fn many(p: AllocationPlacement, blocks: &'a [u8], old_n: usize) -> Self {
        Self {
            blocks,
            mft: [
                (p.dirty.disk, 0),
                (p.target.disk, old_n + 3),
                (p.parent.disk, old_n + 4),
            ],
            bitmap: Some((p.bitmap.disk, old_n + 2)),
            mft_bitmap: None,
        }
    }
    fn tail(p: AllocationPlacement, blocks: &'a [u8], n: usize) -> Self {
        Self {
            blocks,
            mft: [
                (p.dirty.disk, 0),
                (p.target.disk, n + 2),
                (p.parent.disk, n + 3),
            ],
            bitmap: Some((p.bitmap.disk, n + 1)),
            mft_bitmap: None,
        }
    }
    fn unlink(p:AllocationPlacement,mft_bitmap:BitmapBlock,blocks:&'a [u8])->Self{
        Self {
            blocks,mft:[(p.dirty.disk,0),(p.parent.disk,1),(p.target.disk,2)],
            bitmap:Some((p.bitmap.disk,4)),mft_bitmap:Some((mft_bitmap.disk,3)),
        }
    }
}
// During recovery use logged OLD MFT block images for the three affected
// blocks: the live target may already contain the new run, or a torn record.
// Neighbours within these blocks must be byte-identical in reconstruction.
// Other live MFT records never participate in this transaction.
fn audit_record<'a>(
    v: &Volume,
    ctx: *mut c_void,
    n: u64,
    old: Option<AuditOverlay<'_>>,
    scratch: &'a mut [u8],
) -> Res<&'a [u8]> {
    if let Some(old) = old {
        let m = mft_block(v, n)?;
        for (disk, i) in old.mft {
            if m.disk != disk {
                continue;
            }
            let block = bytes(old.blocks, i.checked_mul(4096).ok_or(OVERFLOW)?, 4096)?;
            let rec = scratch.get_mut(..v.geometry.record_size).ok_or(EIO)?;
            rec.copy_from_slice(bytes(block, m.inner, v.geometry.record_size)?);
            if rec.get(..4) == Some(&[0, 0, 0, 0]) {
                return Err(ENOENT);
            }
            fixup(rec)?;
            if u16_at(rec, 22)? & 1 == 0 {
                return Err(ENOENT);
            }
            if u16_at(rec, 16)? == 0 {
                return Err(EUCLEAN);
            }
            return Ok(rec);
        }
    }
    v.raw_record(ctx, n, scratch)
}

/// One private read-only audit's MFT group cache. A 4KiB MFT physical
/// block contains four 1KiB FILE records in the writer's proven geometry.
/// Each record is fixed up and checked separately; caller visits each
/// record exactly once in increasing logical order. Cache by *logical*
/// group, not disk address: even a corrupt physical alias must be reread,
/// never interpret a previous USA-fixed record as raw disk data.
struct AuditRecordGroup {
    group: Option<u64>,
    next: u64,
    overlay: bool,
}
impl AuditRecordGroup {
    fn new() -> Self {
        Self { group: None, next: 0, overlay: false }
    }
    fn record<'a>(
        &mut self, v: &Volume, ctx: *mut c_void, n: u64,
        old: Option<AuditOverlay<'_>>, scratch: &'a mut [u8],
    ) -> Res<&'a [u8]> {
        if n != self.next || n >= v.records { return Err(EUCLEAN); }
        self.next = n.checked_add(1).ok_or(OVERFLOW)?;
        if v.geometry.record_size != 1024 || v.geometry.cluster != CLUSTER || scratch.len() < 4096 {
            self.group=None;
            return audit_record(v,ctx,n,old,scratch);
        }
        let group = n / 4;
        let inner = (n % 4) as usize * 1024;
        if self.group != Some(group) {
            // mft_block proves the entire physical 4 KiB mapping lies in
            // one non-sparse validated MFT run. Preserve the prior reader
            // on unsupported/noncanonical geometry rather than widening it.
            let m = match mft_block(v,n) {
                Ok(m)=>m,
                Err(_)=>{self.group=None;return audit_record(v,ctx,n,old,scratch);}
            };
            if m.inner!=inner {return Err(EUCLEAN);}
            let raw = scratch.get_mut(..4096).ok_or(EIO)?;
            self.overlay=false;
            if let Some(o)=old {
                for (disk,index) in o.mft {
                    if m.disk==disk {
                        let offset=index.checked_mul(4096).ok_or(OVERFLOW)?;
                        raw.copy_from_slice(bytes(o.blocks,offset,4096)?);
                        self.overlay=true;
                        break;
                    }
                }
            }
            if !self.overlay { disk_read(ctx,v.geometry.volume_bytes,m.disk,raw)?; }
            self.group=Some(group);
        }
        // Unlike a persistent inode cache, these in-place fixed records are
        // private to this monotonic scan; no later group may reuse them.
        let rec=scratch.get_mut(inner..inner+1024).ok_or(EIO)?;
        if rec.get(..4)==Some(&[0,0,0,0]) {return Err(ENOENT);}
        fixup(rec)?;
        if u16_at(rec,22)?&1==0 {return Err(ENOENT);}
        if u16_at(rec,16)?==0 {return Err(if self.overlay{EUCLEAN}else{EIO});}
        Ok(rec)
    }
}

fn volume_bit(
    v: &Volume,
    ctx: *mut c_void,
    b: &BitmapMap,
    lcn: u64,
    old: Option<AuditOverlay<'_>>,
) -> Res<bool> {
    let where_ = bitmap_block(v, b, lcn)?;
    if let Some(old) = old {
        if let Some((disk, i)) = old.bitmap {
            if where_.disk == disk {
                let block = bytes(old.blocks, i.checked_mul(4096).ok_or(OVERFLOW)?, 4096)?;
                return Ok(*block.get(where_.inner).ok_or(EIO)? & where_.mask != 0);
            }
        }
    }
    let mut one = [0u8; 1];
    b.runs.read(ctx, v.geometry, lcn / 8, &mut one)?;
    Ok(one[0] & (1 << (lcn % 8)) != 0)
}

// A clear $Bitmap bit is necessary but NOT sufficient. Every initialized
// MFT record is checked against the *MFT* bitmap and its actual in-use bit.
// Scan all active attributes, including named system streams and $BadClus
// sparse mappings. Refuse attribute lists/extension records rather than
// guessing incomplete ownership. The bitmap block itself is also audited
// for exclusive ownership by record 6's one unnamed data stream.
fn audit_candidate(
    v: &Volume,
    ctx: *mut c_void,
    b: &BitmapMap,
    p: AllocationPlacement,
    old: Option<&[u8]>,
    scratch: &mut [u8],
) -> Res<()> {
    audit_run(
        v,
        ctx,
        b,
        p,
        None,
        old.map(|blocks| AuditOverlay::allocation(p, blocks)),
        scratch,
    )
}

// General ownership proof: allocation expects a clear bit and zero owners;
// bounded resize of an already allocated cluster expects the set bit and
// exactly one plain unnamed DATA run belonging to the target record.
fn audit_run(
    v: &Volume,
    ctx: *mut c_void,
    b: &BitmapMap,
    p: AllocationPlacement,
    expected_owner: Option<u64>,
    old: Option<AuditOverlay<'_>>,
    scratch: &mut [u8],
) -> Res<()> {
    audit_claims(
        v,
        ctx,
        b,
        p,
        &[DataClaim {
            disk: p.data,
            owner: expected_owner,
        }],
        old,
        scratch,
    )
}

#[derive(Clone, Copy)]
struct DataClaim {
    disk: u64,
    owner: Option<u64>,
}

// Check all bounded existing logical physical clusters and any one new
// free candidate in one complete MFT scan. Exactly one existing owner,
// exact old logical map, no aliases, no attribute lists or extensions.
fn audit_claims(
    v: &Volume,
    ctx: *mut c_void,
    b: &BitmapMap,
    p: AllocationPlacement,
    claims: &[DataClaim],
    old: Option<AuditOverlay<'_>>,
    scratch: &mut [u8],
) -> Res<()> {
    audit_claims_full(v,ctx,b,p,claims,None,old,scratch)
}

fn audit_claims_full(
    v:&Volume,ctx:*mut c_void,b:&BitmapMap,p:AllocationPlacement,
    claims:&[DataClaim],mft_target:Option<BitmapBlock>,old:Option<AuditOverlay<'_>>,
    scratch:&mut [u8],
)->Res<()> {
    audit_claims_bound(v,ctx,b,p,claims,mft_target,old,scratch,0)
}
fn audit_claims_bulk(v:&Volume,ctx:*mut c_void,b:&BitmapMap,p:AllocationPlacement,claims:&[DataClaim],old:Option<AuditOverlay<'_>>,scratch:&mut [u8])->Res<()> {
    audit_claims_bound(v,ctx,b,p,claims,None,old,scratch,1)
}
fn audit_claims_promote(v:&Volume,ctx:*mut c_void,b:&BitmapMap,p:AllocationPlacement,claims:&[DataClaim],old:Option<AuditOverlay<'_>>,scratch:&mut [u8])->Res<()> {
    audit_claims_bound(v,ctx,b,p,claims,None,old,scratch,3)
}
fn audit_claims_large(v:&Volume,ctx:*mut c_void,b:&BitmapMap,p:AllocationPlacement,claims:&[DataClaim],old:Option<AuditOverlay<'_>>,scratch:&mut [u8])->Res<()> {
    audit_claims_bound(v,ctx,b,p,claims,None,old,scratch,2)
}
fn audit_claims_unlink_large(v:&Volume,ctx:*mut c_void,b:&BitmapMap,p:AllocationPlacement,claims:&[DataClaim],mft_target:BitmapBlock,old:Option<AuditOverlay<'_>>,scratch:&mut [u8])->Res<()> {
    audit_claims_bound(v,ctx,b,p,claims,Some(mft_target),old,scratch,4)
}
#[inline(never)]
fn audit_claims_bound(v:&Volume,ctx:*mut c_void,b:&BitmapMap,p:AllocationPlacement,claims:&[DataClaim],mft_target:Option<BitmapBlock>,old:Option<AuditOverlay<'_>>,scratch:&mut [u8],mode:u8)->Res<()> {

    if claims.is_empty()
        || claims.len() > if mode!=0 {mapped::MAX_BULK_CLUSTERS}else{mapped::MAX_CLUSTERS_MAPPED}
        || !claims.iter().any(|c| c.disk == p.data)
    {
        return Err(EUCLEAN);
    }
    let expected_owner = claims.iter().find_map(|c| c.owner);
    let old_count = claims.iter().filter(|c| c.owner.is_some()).count();
    if mode>4
        || (mode==4 && (!(4..=11).contains(&old_count)||old_count!=claims.len()||mft_target.is_none()))
        || (mode==1 && (old_count==0||old_count>=claims.len()||claims.len()<5))
        || (mode==3 && (old_count!=0||claims.len()<2))
        || (mode==2 && (old_count<5||old_count!=claims.len()))
        || (mode==0 && claims.iter().filter(|c| c.owner.is_none()).count() > 1)
        || claims
            .iter()
            .any(|c| c.owner.is_some() && c.owner != expected_owner)
    {
        return Err(EUCLEAN);
    }
    for (i, c) in claims.iter().enumerate() {
        if c.disk % CLUSTER != 0
            || claims.get(..i).ok_or(EIO)?.iter().any(|x| x.disk == c.disk)
            || volume_bit(v, ctx, b, c.disk / CLUSTER, old)? != c.owner.is_some()
        {
            return Err(EUCLEAN);
        }
    }
    for disk in [p.dirty.disk, p.target.disk, p.parent.disk, p.bitmap.disk] {
        if !volume_bit(v, ctx, b, disk / CLUSTER, old)? {
            return Err(EUCLEAN);
        }
    }
    if let Some(target)=mft_target {
        if target.disk%CLUSTER!=0||!volume_bit(v,ctx,b,target.disk/CLUSTER,old)?{
            return Err(EUCLEAN);
        }
    }
    if let Some(o)=old {
        if let Some((disk,_))=o.mft_bitmap {
            if mft_target.map(|b|b.disk)!=Some(disk){return Err(EUCLEAN);}
        }
    }
    let mft_bits = mft_bitmap(v, ctx, scratch)?;
    let required = v.records.checked_add(7).ok_or(OVERFLOW)? / 8;
    if mft_bits.initialized < required || mft_bits.size < required {
        return Err(EUCLEAN);
    }
    let bitmap = Run {
        logical: 0,
        bytes: CLUSTER,
        disk: p.bitmap.disk,
    };
    // Every MFT block changed by the operation must itself be exclusively
    // owned by record 0's exact unnamed DATA mapping. A valid volume bit
    // alone does not disprove another active file/metadata run crosslink.
    // Recovery proves this using the same OLD overlay as candidate ownership.
    let mft_targets = [p.dirty.disk, p.target.disk, p.parent.disk].map(|disk| Run {
        logical: 0,
        bytes: CLUSTER,
        disk,
    });
    let mut found_mft_blocks = [false; 3];
    let mut found_mft_data = false;
    let mut bits = [0u8; 1];
    let mut bit_at = u64::MAX;
    let mut found_bitmap = false;
    let mut found_data_owner = false;
    let mut found_mft_bitmap_owner=false;
    let mut found_mft_bitmap_block=false;
    let mut records=AuditRecordGroup::new();
    for n in 0..v.records {
        if n / 8 != bit_at {
            bit_at = n / 8;
            let mut overlaid=false;
            if let Some(o)=old {
                if let Some((disk,index))=o.mft_bitmap {
                    let where_=bitmap_block(v,&mft_bits,n)?;
                    if where_.disk==disk {
                        let block=bytes(o.blocks,index.checked_mul(4096).ok_or(OVERFLOW)?,4096)?;
                        bits[0]=*block.get(where_.inner).ok_or(EIO)?;
                        overlaid=true;
                    }
                }
            }
            if !overlaid {mft_bits.runs.read(ctx,v.geometry,bit_at,&mut bits)?;}

        }
        let used = bits[0] & (1u8 << (n % 8)) != 0;
        let rec = match records.record(v, ctx, n, old, scratch) {
            Ok(x) => {
                if !used {
                    return Err(EUCLEAN);
                }
                x
            }
            Err(ENOENT) => {
                if used {
                    return Err(EUCLEAN);
                }
                continue;
            }
            Err(e) => return Err(e),
        };
        if u64_at(rec, 32)? != 0 {
            return Err(EOPNOTSUPP);
        }
        visit(rec, |a| {
            if a.kind == ATTR_LIST {
                return Err(EOPNOTSUPP);
            }
            if a.resident {
                return Ok(());
            }
            let first = u64_at(a.raw, 16)?;
            let last = u64_at(a.raw, 24)?;
            let off = u16_at(a.raw, 32)? as usize;
            if off < 64 || first != 0 {
                return Err(EOPNOTSUPP);
            }
            let runs = Runs::decode(a.raw.get(off..).ok_or(EIO)?, v.geometry, true)?;
            let count = runs.covered.checked_div(CLUSTER).ok_or(EIO)?;
            if count != 0 && last.checked_add(1) != Some(count) {
                return Err(EUCLEAN);
            }
            let owner = n == 6 && a.kind == DATA && !a.named;
            if owner {
                if found_bitmap
                    || a.flags != 0
                    || runs != b.runs
                    || u64_at(a.raw, 48)? != b.size
                    || u64_at(a.raw, 56)? != b.initialized
                {
                    return Err(EUCLEAN);
                }
                found_bitmap = true;
            }
            let mft_owner = n == 0 && a.kind == DATA && !a.named;
            if mft_owner {
                if found_mft_data || a.flags != 0 || runs != v.mft {
                    return Err(EUCLEAN);
                }
                found_mft_data = true;
            }
            let mb_owner=mft_target.is_some()&&n==0&&a.kind==BITMAP&&!a.named;
            if mb_owner {
                if found_mft_bitmap_owner||a.flags!=0||runs!=mft_bits.runs
                    ||u64_at(a.raw,48)?!=mft_bits.size||u64_at(a.raw,56)?!=mft_bits.initialized
                {return Err(EUCLEAN);}
                found_mft_bitmap_owner=true;
            }
            let data_owner = expected_owner == Some(n) && a.kind == DATA && !a.named;
            if data_owner {
                if found_data_owner || a.flags != 0 || count != old_count as u64 {
                    return Err(EUCLEAN);
                }
                let (actual, actual_count) = mapped::expand_runs_bounded::<{mapped::MAX_BULK_CLUSTERS},_>(&runs)?;
                if actual_count != old_count
                    || !actual
                        .get(..actual_count)
                        .ok_or(EIO)?
                        .iter()
                        .copied()
                        .eq(claims.iter().filter(|c| c.owner.is_some()).map(|c| c.disk))
                {
                    return Err(EUCLEAN);
                }
                found_data_owner = true;
            }
            for claim in claims {
                let target = Run {
                    logical: 0,
                    bytes: CLUSTER,
                    disk: claim.disk,
                };
                if data_owner && claim.owner == Some(n) {
                    continue;
                }
                for r in runs.values.get(..runs.count).ok_or(EIO)? {
                    if overlap(*r, target)? {
                        return Err(EUCLEAN);
                    }
                }
            }
            for r in runs.values.get(..runs.count).ok_or(EIO)? {
                if !owner && overlap(*r, bitmap)? {
                    return Err(EUCLEAN);
                }
                if let Some(b)=mft_target {
                    let target=Run{logical:0,bytes:CLUSTER,disk:b.disk};
                    if overlap(*r,target)? {
                        if !mb_owner||found_mft_bitmap_block||r.disk>target.disk
                            ||r.disk.checked_add(r.bytes).ok_or(OVERFLOW)?<target.disk.checked_add(target.bytes).ok_or(OVERFLOW)?
                        {return Err(EUCLEAN);}
                        found_mft_bitmap_block=true;
                    }
                }
                for (mft, found) in mft_targets.iter().zip(found_mft_blocks.iter_mut()) {
                    if overlap(*r, *mft)? {
                        if !mft_owner
                            || *found
                            || r.disk > mft.disk
                            || r.disk.checked_add(r.bytes).ok_or(OVERFLOW)?
                                < mft.disk.checked_add(mft.bytes).ok_or(OVERFLOW)?
                        {
                            return Err(EUCLEAN);
                        }
                        *found = true;
                    }
                }
            }
            Ok(())
        })?;
    }
    if !found_bitmap
        || !found_mft_data
        || !found_mft_blocks.iter().all(|x| *x)
        || found_data_owner != expected_owner.is_some()
        || found_mft_bitmap_owner != mft_target.is_some()
        || found_mft_bitmap_block != mft_target.is_some()
    {
        return Err(EUCLEAN);
    }
    Ok(())
}

fn strict_identity(record: &[u8], seq: u16) -> Res<Identity> {
    let id = identity(record, seq)?;
    let mut mask = 0u8;
    visit(record, |a| {
        let k = match a.kind {
            0x10 => 1,
            FILE_NAME => 2,
            DATA => 4,
            _ => return Err(EOPNOTSUPP),
        };
        if mask & k != 0 || !a.resident || a.named || a.flags != 0 {
            return Err(EOPNOTSUPP);
        }
        mask |= k;
        Ok(())
    })?;
    if mask != 7 {
        return Err(EOPNOTSUPP);
    }
    Ok(id)
}

// Construct the exact nonresident unnamed DATA header and one mapping pair.
// The signed LCN delta is positive and minimally encoded (including its
// sign bit). Preserve the attribute instance and relocate the checked tail.
fn replace_data_nonresident(
    record: &mut [u8],
    attr_at: usize,
    old_len: usize,
    lcn: u64,
    new_size: u64,
) -> Res<()> {
    if !(513..=CLUSTER).contains(&new_size) || lcn == 0 || lcn > i64::MAX as u64 {
        return Err(EINVAL);
    }
    let used = u32_at(record, 24)? as usize;
    let allocated = u32_at(record, 28)? as usize;
    let old_end = attr_at.checked_add(old_len).ok_or(OVERFLOW)?;
    let old = bytes(record, attr_at, old_len)?;
    if u32_at(old, 0)? != DATA
        || old.get(8) != Some(&0)
        || old.get(9) != Some(&0)
        || u16_at(old, 12)? != 0
        || used > allocated
        || allocated > record.len()
        || old_end > used
    {
        return Err(EUCLEAN);
    }
    let instance = u16_at(old, 14)?;
    let mut delta_len = 1usize;
    while delta_len < 8 && lcn >= (1u64 << (delta_len * 8 - 1)) {
        delta_len += 1;
    }
    let new_len = align8(
        64usize
            .checked_add(3)
            .and_then(|x| x.checked_add(delta_len))
            .ok_or(OVERFLOW)?,
    )?;
    let new_end = attr_at.checked_add(new_len).ok_or(OVERFLOW)?;
    let new_used = used
        .checked_sub(old_len)
        .and_then(|x| x.checked_add(new_len))
        .ok_or(OVERFLOW)?;
    if new_used > allocated {
        return Err(ENOSPC);
    }
    let tail = used.checked_sub(old_end).ok_or(EIO)?;
    if new_end >= old_end {
        for i in (0..tail).rev() {
            let val = *record
                .get(old_end.checked_add(i).ok_or(OVERFLOW)?)
                .ok_or(EIO)?;
            *record
                .get_mut(new_end.checked_add(i).ok_or(OVERFLOW)?)
                .ok_or(EIO)? = val;
        }
    } else {
        for i in 0..tail {
            let val = *record
                .get(old_end.checked_add(i).ok_or(OVERFLOW)?)
                .ok_or(EIO)?;
            *record
                .get_mut(new_end.checked_add(i).ok_or(OVERFLOW)?)
                .ok_or(EIO)? = val;
        }
        record.get_mut(new_used..used).ok_or(EIO)?.fill(0);
    }
    let a = record.get_mut(attr_at..new_end).ok_or(EIO)?;
    a.fill(0);
    p32(a, 0, DATA)?;
    p32(a, 4, new_len as u32)?;
    *a.get_mut(8).ok_or(EIO)? = 1;
    p16(a, 14, instance)?;
    // VCN 0..0, no names/flags/compression, mapping offset 64.
    p16(a, 32, 64)?;
    p64(a, 40, CLUSTER)?;
    p64(a, 48, new_size)?;
    p64(a, 56, new_size)?;
    *a.get_mut(64).ok_or(EIO)? = (delta_len as u8) << 4 | 1;
    *a.get_mut(65).ok_or(EIO)? = 1;
    put(a, 66, lcn.to_le_bytes().get(..delta_len).ok_or(EIO)?)?;
    // zero mapping-pair terminator and padding from fill(0).
    p32(record, 24, new_used as u32)?;
    Ok(())
}

fn mutate_allocate(
    v: &Volume,
    p: AllocationPlacement,
    spec: ResizeSpec<'_>,
    blocks: &mut [u8],
) -> Res<()> {
    if blocks.len() != ALLOC_BYTES || !(513..=CLUSTER).contains(&spec.new_size) {
        return Err(EOPNOTSUPP);
    }
    let (dirty, rest) = blocks.split_at_mut(4096);
    let (data, rest) = rest.split_at_mut(4096);
    let (bitmap, rest) = rest.split_at_mut(4096);
    let (target, parent) = rest.split_at_mut(4096);
    let record = block_record(v, p.target, target)?;
    fixup(record)?;
    let id = strict_identity(record, spec.seq)?;
    if id.parent != spec.parent || id.parent_seq != spec.parent_seq {
        return Err(EUCLEAN);
    }
    let (old_at, old_size) = resident_value(record, spec.seq)?;
    if old_size as u64 > MAX_RESIDENT_SIZE {
        return Err(EOPNOTSUPP);
    }
    let end = spec
        .off
        .checked_add(spec.input.len() as u64)
        .ok_or(OVERFLOW)?;
    if (spec.input.is_empty() && spec.off != 0)
        || (!spec.input.is_empty()
            && (end > spec.new_size || spec.new_size != (old_size as u64).max(end)))
    {
        return Err(EOPNOTSUPP);
    }
    let bit = bitmap.get_mut(p.bitmap.inner).ok_or(EIO)?;
    if *bit & p.bitmap.mask != 0 {
        return Err(EUCLEAN);
    }
    *bit |= p.bitmap.mask;
    // Do not leak old free-cluster bytes, including final cluster slack.
    data.fill(0);
    put(data, 0, bytes(record, old_at, old_size)?)?;
    put(
        data,
        usize::try_from(spec.off).map_err(|_| OVERFLOW)?,
        spec.input,
    )?;
    let mut old_key = [0u8; MAX_FN];
    let mut new_key = [0u8; MAX_FN];
    let key = bytes(record, id.key_at, id.key_len)?;
    put(&mut old_key, 0, key)?;
    put(&mut new_key, 0, key)?;
    p64(&mut new_key, 16, spec.time)?;
    p64(&mut new_key, 24, spec.time)?;
    p64(&mut new_key, 40, CLUSTER)?;
    p64(&mut new_key, 48, spec.new_size)?;
    let key = new_key.get(..id.key_len).ok_or(EIO)?;
    put(record, id.key_at, key)?;
    p64(record, id.si_at.checked_add(8).ok_or(OVERFLOW)?, spec.time)?;
    p64(record, id.si_at.checked_add(16).ok_or(OVERFLOW)?, spec.time)?;
    let a = data_attr(record)?.ok_or(EUCLEAN)?;
    let attr = (a.raw.as_ptr() as usize)
        .checked_sub(record.as_ptr() as usize)
        .ok_or(EIO)?;
    let len = a.raw.len();
    replace_data_nonresident(record, attr, len, p.data / CLUSTER, spec.new_size)?;
    seal_usa(record)?;
    let par = block_record(v, p.parent, parent)?;
    fixup(par)?;
    replace_leaf_key(
        v,
        par,
        spec.parent,
        spec.parent_seq,
        spec.number,
        spec.seq,
        old_key.get(..id.key_len).ok_or(EIO)?,
        key,
    )?;
    seal_usa(par)?;
    set_dirty_record(v, p.dirty, dirty)
}

pub(crate) fn prepare_allocate(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Desc,
    number: u64,
    seq: u16,
    new_size: u64,
    off: u64,
    input: &[u8],
    time: u64,
    blocks: &mut [u8],
    scratch: &mut [u8],
) -> Res<(u64, u16, [u64; ALLOC_BLOCKS])> {
    if blocks.len() != ALLOC_BYTES || scratch.len() != MAX_RECORD {
        return Err(EINVAL);
    }
    if !(513..=CLUSTER).contains(&new_size) || input.len() > 4096 || off > new_size {
        return Err(EOPNOTSUPP);
    }
    let id = strict_identity(v.record(ctx, number, scratch)?, seq)?;
    let bitmap = volume_bitmap(v, ctx, scratch)?;
    let lcn = select_lcn(v, ctx, &bitmap, scratch)?;
    let p = allocation_placement(v, j, &bitmap, id.parent, number, lcn)?;
    let plan = p.plan();
    for (disk, b) in plan.iter().zip(blocks.chunks_exact_mut(4096)) {
        disk_read(ctx, v.geometry.volume_bytes, *disk, b)?;
    }
    audit_candidate(v, ctx, &bitmap, p, Some(blocks), scratch)?;
    mutate_allocate(
        v,
        p,
        ResizeSpec {
            number,
            seq,
            parent: id.parent,
            parent_seq: id.parent_seq,
            new_size,
            off,
            input,
            time,
        },
        blocks,
    )?;
    Ok((id.parent, id.parent_seq, plan))
}

#[cfg(not(test))]
pub(crate) fn recover_allocate(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<[u64; ALLOC_BLOCKS]> {
    use journal::Io;
    let h = j.header;
    let bitmap = volume_bitmap(v, ctx, scratch)?;
    let candidate = h.items.get(1).ok_or(EIO)?.target;
    if candidate % CLUSTER != 0 {
        return Err(EUCLEAN);
    }
    let p = allocation_placement(
        v,
        &j.desc,
        &bitmap,
        h.offset,
        h.target_number,
        candidate / CLUSTER,
    )?;
    let plan = p.plan();
    j.compare_plan(&plan)?;
    let area = work.get_mut(..2 * ALLOC_BYTES).ok_or(EINVAL)?;
    let (old, new) = area.split_at_mut(ALLOC_BYTES);
    if scratch.len() != MAX_RECORD || current.len() != MAX_RECORD {
        return Err(EINVAL);
    }
    for i in 0..ALLOC_BLOCKS {
        let at = i.checked_mul(4096).ok_or(OVERFLOW)?;
        let end = at.checked_add(4096).ok_or(OVERFLOW)?;
        let a = old.get_mut(at..end).ok_or(EIO)?;
        let b = new.get_mut(at..end).ok_or(EIO)?;
        j.read_old(io, i, a)?;
        j.read_new(io, i, b)?;
        io.read(*plan.get(i).ok_or(EIO)?, current)?;
        if h.committed() && i != 0 && current != b {
            return Err(EUCLEAN);
        }
        for k in 0..4096 {
            let c = current.get(k).ok_or(EIO)?;
            if c != a.get(k).ok_or(EIO)? && c != b.get(k).ok_or(EIO)? {
                return Err(EUCLEAN);
            }
        }
    }
    // Candidate ownership and free status must be proven in the old
    // snapshot even when the live transaction already installed the run.
    audit_candidate(v, ctx, &bitmap, p, Some(old), scratch)?;
    scratch.copy_from_slice(bytes(new, 3 * 4096, 4096)?);
    let rec = block_record(v, p.target, scratch)?;
    fixup(rec)?;
    if u16_at(rec, 16)? != h.target_sequence || u16_at(rec, 22)? & 3 != 1 {
        return Err(EUCLEAN);
    }
    let data = data_attr(rec)?.ok_or(EUCLEAN)?;
    if data.resident || data.flags != 0 || u64_at(data.raw, 40)? != CLUSTER {
        return Err(EUCLEAN);
    }
    let (runs, size, initialized) = data.nonresident(v.geometry, false)?;
    if size != h.argument
        || initialized != size
        || runs.count != 1
        || runs.covered != CLUSTER
        || runs.values.first().ok_or(EIO)?.disk != candidate
    {
        return Err(EUCLEAN);
    }
    let mut time = None;
    visit(rec, |a| {
        if a.kind == 0x10 {
            if time.is_some() || !a.resident || a.value()?.len() != 72 {
                return Err(EUCLEAN);
            }
            time = Some(u64_at(a.value()?, 8)?);
        }
        Ok(())
    })?;
    let off = usize::try_from(h.write_offset).map_err(|_| OVERFLOW)?;
    let input = bytes(bytes(new, 4096, 4096)?, off, h.write_length as usize)?;
    mutate_allocate(
        v,
        p,
        ResizeSpec {
            number: h.target_number,
            seq: h.target_sequence,
            parent: h.offset,
            parent_seq: h.length as u16,
            new_size: h.argument,
            off: h.write_offset,
            input,
            time: time.ok_or(EUCLEAN)?,
        },
        old,
    )?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok(plan)
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_alloc_prepare(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *const c_void,
    number: u64,
    seq: u16,
    new_size: u64,
    off: u64,
    len: usize,
    input: *const u8,
    time: u64,
    blocks: *mut u8,
    scratch: *mut u8,
    parent: *mut u64,
    parent_seq: *mut u16,
    caller_plan: *mut u64,
) -> i32 {
    if ctx.is_null()
        || blocks.is_null()
        || scratch.is_null()
        || parent.is_null()
        || parent_seq.is_null()
        || caller_plan.is_null()
        || len > 4096
        || (len != 0 && input.is_null())
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let Some(j) = (unsafe { storage.cast::<journal::Journal>().as_ref() }) else {
        return EINVAL;
    };
    if j.header.pending() {
        return EUCLEAN;
    }
    let input = if len == 0 {
        &[]
    } else {
        unsafe { slice::from_raw_parts(input, len) }
    };
    let b = unsafe { slice::from_raw_parts_mut(blocks, ALLOC_BYTES) };
    let s = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let out = unsafe { slice::from_raw_parts_mut(caller_plan, ALLOC_BLOCKS) };
    match prepare_allocate(
        v, ctx, &j.desc, number, seq, new_size, off, input, time, b, s,
    ) {
        Ok((n, ps, plan)) => {
            unsafe {
                parent.write(n);
                parent_seq.write(ps);
            }
            out.copy_from_slice(&plan);
            0
        }
        Err(e) => e,
    }
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_alloc_commit(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    number: u64,
    seq: u16,
    parent: u64,
    parent_seq: u16,
    new_size: u64,
    off: u64,
    len: usize,
    new_blocks: *const u8,
    caller_plan: *const u64,
    scratch: *mut u8,
    workspace_len: usize,
) -> i32 {
    if ctx.is_null()
        || new_blocks.is_null()
        || caller_plan.is_null()
        || scratch.is_null()
        || len > 4096
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let Some(j) = (unsafe { storage.cast::<journal::Journal>().as_mut() }) else {
        return EINVAL;
    };
    if j.header.pending() {
        return EUCLEAN;
    }
    let b = unsafe { slice::from_raw_parts(new_blocks, ALLOC_BYTES) };
    let caller = unsafe { slice::from_raw_parts(caller_plan, ALLOC_BLOCKS) };
    let work_len = match small_metadata_workspace_len(ALLOC_BLOCKS, workspace_len) {
        Ok(size) => size,
        Err(e) => return e,
    };
    // SAFETY: C owns the separate bounded heap allocation and supplies
    // exactly one block (serial) or count+1 blocks (opt-in batch).
    let work = unsafe { slice::from_raw_parts_mut(scratch, work_len) };
    let mut commit = || -> Res<()> {
        let s = work.get_mut(..MAX_RECORD).ok_or(EINVAL)?;
        let id = strict_identity(v.record(ctx, number, s)?, seq)?;
        if id.parent != parent || id.parent_seq != parent_seq {
            return Err(EUCLEAN);
        }
        let bitmap = volume_bitmap(v, ctx, s)?;
        let candidate = *caller.get(1).ok_or(EIO)?;
        if candidate % CLUSTER != 0 {
            return Err(EUCLEAN);
        }
        let p = allocation_placement(v, &j.desc, &bitmap, parent, number, candidate / CLUSTER)?;
        let plan = p.plan();
        if plan != caller {
            return Err(EUCLEAN);
        }
        // Re-prove immediately before logging, under caller mount writer
        // lock. No other write between prepare and commit is permitted.
        audit_candidate(v, ctx, &bitmap, p, None, s)?;
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        j.transact_allocate(
            &mut io, number, seq, parent, parent_seq, new_size, off, len as u32, &plan, b, work,
        )
    };
    match commit() {
        Ok(()) => 0,
        Err(e) => e,
    }
}

// Called after durable commit while mount and inode locks are still held
// and all file folios invalidated. No allocation: scratch and old resident
// buffer were preallocated. Publish only a re-read exact new mapping.
#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_alloc_refresh(
    ctx: *mut c_void,
    state: *const c_void,
    file_state: *mut c_void,
    number: u64,
    seq: u16,
    new_size: u64,
    disk: u64,
    scratch: *mut u8,
    resident: *mut u8,
) -> i32 {
    if ctx.is_null() || file_state.is_null() || scratch.is_null() || resident.is_null() {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let s = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let r = unsafe { slice::from_raw_parts_mut(resident, MAX_RECORD) };
    match FileMapping::new(v, ctx, number, seq, s, r) {
        Ok(f)
            if f.resident_len.is_none()
                && !f.listed
                && f.compression_unit == 0
                && f.size == new_size
                && f.initialized == new_size
                && f.runs.count == 1
                && f.runs.covered == CLUSTER
                && f.runs
                    .values
                    .first()
                    .is_some_and(|x| x.disk == disk && x.logical == 0 && x.bytes == CLUSTER) =>
        {
            // The converted inode owns an initial-capacity resident cache;
            // replace its opaque header and inline mapping in place only
            // after the durable metadata commit and exact re-read proof.
            let old = match unsafe { cached_mapping(file_state) } {
                Ok(x) => x,
                Err(e) => return e,
            };
            if old.listed
                || old.compression_unit != 0
                || !((old.resident_len.is_some() && old.runs.count == 0)
                    || (old.resident_len.is_none()
                        && old.runs.count == 1
                        && old.runs.covered == CLUSTER
                        && old.runs.values.as_ref().first().is_some_and(|x| {
                            x.disk == disk && x.logical == 0 && x.bytes == CLUSTER
                        })))
            {
                return EUCLEAN;
            }
            let capacity =
                unsafe { file_state.cast::<CachedFile>().as_ref() }.map_or(0, |h| h.capacity);
            if capacity != MAX_RUNS {
                return EUCLEAN;
            }
            let values = unsafe {
                slice::from_raw_parts_mut(
                    file_state
                        .cast::<u8>()
                        .add(size_of::<CachedFile>())
                        .cast::<Run>(),
                    capacity,
                )
            };
            let Some(first) = f.runs.values.first() else {
                return EUCLEAN;
            };
            let Some(dst) = values.first_mut() else {
                return EUCLEAN;
            };
            *dst = *first;
            let h = CachedFile {
                size: f.size,
                initialized: f.initialized,
                compression_unit: 0,
                covered: f.runs.covered,
                count: f.runs.count,
                capacity,
                resident_len: None,
                listed: false,
            };
            unsafe { file_state.cast::<CachedFile>().write(h) };
            0
        }
        Ok(_) => EUCLEAN,
        Err(e) => e,
    }
}

#[path = "free_one.rs"]
pub(crate) mod free_one;

#[path = "grow_many.rs"]
pub(crate) mod grow_many;
#[path = "grow_two.rs"]
pub(crate) mod grow_two;
#[path = "mapped.rs"]
pub(crate) mod mapped;

#[path = "free_many.rs"]
pub(crate) mod free_many;
#[path = "tail_free.rs"]
pub(crate) mod tail_free;

#[path = "unlink_many.rs"]
pub(crate) mod unlink_many;

#[path = "grow_bulk.rs"]
pub(crate) mod grow_bulk;

#[path = "large_resize.rs"]
pub(crate) mod large_resize;

#[path = "promote_bulk.rs"]
pub(crate) mod promote_bulk;


#[cfg(test)]
mod audit_group_tests {
    use super::*;
    use std::{fs, vec::Vec};
    fn compare(v:&Volume,ctx:*mut c_void,old:Option<AuditOverlay<'_>>) {
        let mut serial=[0u8;MAX_RECORD];let mut grouped=[0u8;MAX_RECORD];let mut g=AuditRecordGroup::new();
        for n in 0..v.records {
            let a=audit_record(v,ctx,n,old,&mut serial).map(|r|r.to_vec());
            let b=g.record(v,ctx,n,old,&mut grouped).map(|r|r.to_vec());
            assert_eq!(a,b,"MFT record {n}");
        }
        assert_eq!(g.record(v,ctx,0,old,&mut grouped),Err(EUCLEAN));
    }
    #[test]
    fn grouped_real_mft_matches_serial_for_every_record() {
        for fixture in ["images/good.img","images/complex.img"] {
            let mut image=fs::read(fixture).unwrap();let ctx=(&mut image as *mut Vec<u8>).cast();
            let mut scratch=[0;MAX_RECORD];let v=Volume::open(ctx,image.len() as u64,&mut scratch).unwrap();
            compare(&v,ctx,None);
        }
    }
    #[test]
    fn old_overlay_group_and_live_corruption_preserve_exact_serial_proof() {
        let mut image=fs::read("images/good.img").unwrap();let ctx=(&mut image as *mut Vec<u8>).cast();let mut scratch=[0;MAX_RECORD];
        let v=Volume::open(ctx,image.len() as u64,&mut scratch).unwrap();let m=mft_block(&v,3).unwrap();let off=m.disk as usize;let old=image[off..off+4096].to_vec();
        // Live whole MFT cluster can contain torn new bytes; only the
        // checksummed old overlay is authoritative for that exact block.
        image[off+1024..off+3072].fill(0x64);
        let o=AuditOverlay{blocks:&old,mft:[(m.disk,0),(u64::MAX,0),(u64::MAX,0)],bitmap:None,mft_bitmap:None};
        compare(&v,ctx,Some(o));compare(&v,ctx,None);
    }
    #[test]
    fn repeated_physical_mft_mapping_is_not_reused_after_usa_fixup() {
        let mut image=fs::read("images/good.img").unwrap();let ctx=(&mut image as *mut Vec<u8>).cast();let mut scratch=[0;MAX_RECORD];
        let mut v=Volume::open(ctx,image.len() as u64,&mut scratch).unwrap();let m=mft_block(&v,0).unwrap();
        v.mft.values.fill(EMPTY_RUN);v.mft.values[0]=Run{logical:0,bytes:4096,disk:m.disk};v.mft.values[1]=Run{logical:4096,bytes:4096,disk:m.disk};v.mft.count=2;v.mft.covered=8192;v.records=8;
        // The global owner proof separately rejects overlap. This unit test
        // ensures the grouped parser sees the same raw bytes on both logical
        // visits, rather than accidentally re-fixing its cached record.
        compare(&v,ctx,None);
    }
}
