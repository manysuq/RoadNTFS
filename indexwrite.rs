// SPDX-License-Identifier: GPL-2.0-only
//! Experimental insertion into an already allocated, unsplit I30 leaf.
//! No index growth, split, balance, allocation or parent-record mutation.
use super::*;
#[path = "separator_delete.rs"]
pub(crate) mod separator_delete;
#[path = "allocated_separator.rs"]
pub(crate) mod allocated_separator;
#[path = "separator.rs"]
pub(crate) mod separator;
#[path = "crossleaf.rs"]
pub(crate) mod crossleaf;
#[path = "promotion.rs"]
pub(crate) mod promotion;

#[path = "index_nr_unlink.rs"]
pub(crate) mod index_nr_unlink;

const BLOCK: usize = 4096;
const WORK: usize = 3 * BLOCK; // INDX, audit record, bitmap/visited/name buffers
const ROOT: u64 = u64::MAX;

#[derive(Clone, Copy)]
struct Overlay<'a> {
    plan: &'a [u64],
    old: &'a [u8],
}
impl<'a> Overlay<'a> {
    fn block(&self, disk: u64) -> Res<Option<&'a [u8]>> {
        if self.plan.len() > 7 {
            return Err(EINVAL);
        }
        for i in 0..self.plan.len() {
            if *self.plan.get(i).ok_or(EIO)? == disk {
                return Ok(Some(bytes(
                    self.old,
                    i.checked_mul(BLOCK).ok_or(OVERFLOW)?,
                    BLOCK,
                )?));
            }
        }
        Ok(None)
    }
}

fn old_record<'a>(
    v: &Volume,
    ctx: *mut c_void,
    n: u64,
    scratch: &'a mut [u8],
    old: Option<Overlay<'_>>,
) -> Res<&'a [u8]> {
    if let Some(o) = old {
        let loc = mft_block(v, n)?;
        if let Some(block) = o.block(loc.disk)? {
            let rec = scratch.get_mut(..v.geometry.record_size).ok_or(EIO)?;
            rec.copy_from_slice(bytes(block, loc.inner, v.geometry.record_size)?);
            if rec.iter().all(|b| *b == 0) {
                return Err(ENOENT);
            }
            fixup(rec)?;
            if u16_at(rec, 22)? & 1 == 0 {
                return Err(ENOENT);
            }
            if u16_at(rec, 16)? == 0 {
                return Err(EIO);
            }
            return Ok(rec);
        }
    }
    v.raw_record(ctx, n, scratch)
}

// Do not instantiate the generic by-value 32-run arrays in a journal
// recovery call chain. Mount already uses several KiB of kernel stack.
// Stream mapping pairs, checking exactly the same signed deltas and bounds,
// with a bounded 32-pair cap. No dynamic Rust allocation or large stack copy.
#[derive(Clone, Copy)]
struct RunList<'a> {
    encoded: &'a [u8],
    geometry: Geometry,
    sparse: bool,
}
impl<'a> RunList<'a> {
    fn new(a: Attr<'a>, geometry: Geometry, sparse: bool) -> Res<Self> {
        if a.resident || u64_at(a.raw, 16)? != 0 {
            return Err(EOPNOTSUPP);
        }
        let at = u16_at(a.raw, 32)? as usize;
        if at < 64 {
            return Err(EIO);
        }
        Ok(Self {
            encoded: a.raw.get(at..).ok_or(EIO)?,
            geometry,
            sparse,
        })
    }
    fn each(self, mut f: impl FnMut(usize, Run) -> Res<()>) -> Res<(usize, u64)> {
        let mut at = 0usize;
        let mut lcn = 0i64;
        let mut logical = 0u64;
        let mut count = 0usize;
        loop {
            let head = *self.encoded.get(at).ok_or(EIO)?;
            if head == 0 {
                return Ok((count, logical));
            }
            if count >= MAX_RUNS {
                return Err(EOPNOTSUPP);
            }
            at = at.checked_add(1).ok_or(OVERFLOW)?;
            let nb = (head & 15) as usize;
            let ob = (head >> 4) as usize;
            let clusters = little_var(bytes(self.encoded, at, nb)?)?;
            if clusters == 0 || ob > 8 {
                return Err(EIO);
            }
            at = at.checked_add(nb).ok_or(OVERFLOW)?;
            let len = clusters
                .checked_mul(self.geometry.cluster)
                .ok_or(OVERFLOW)?;
            let disk = if ob == 0 {
                if !self.sparse {
                    return Err(EOPNOTSUPP);
                }
                SPARSE
            } else {
                lcn = lcn
                    .checked_add(signed_var(bytes(self.encoded, at, ob)?)?)
                    .ok_or(OVERFLOW)?;
                if lcn < 0 {
                    return Err(EIO);
                }
                let disk = (lcn as u64)
                    .checked_mul(self.geometry.cluster)
                    .ok_or(OVERFLOW)?;
                if disk.checked_add(len).ok_or(OVERFLOW)? > self.geometry.volume_bytes {
                    return Err(EIO);
                }
                disk
            };
            at = at.checked_add(ob).ok_or(OVERFLOW)?;
            f(
                count,
                Run {
                    logical,
                    bytes: len,
                    disk,
                },
            )?;
            count = count.checked_add(1).ok_or(OVERFLOW)?;
            logical = logical.checked_add(len).ok_or(OVERFLOW)?;
        }
    }
    fn fully_allocated(self, a: Attr<'_>) -> Res<u64> {
        let (_, covered) = self.each(|i, r| {
            if r.disk == SPARSE {
                return Err(EUCLEAN);
            }
            self.each(|j, other| {
                if j < i && overlap(r, other)? {
                    return Err(EUCLEAN);
                }
                Ok(())
            })?;
            Ok(())
        })?;
        if covered == 0
            || covered != u64_at(a.raw, 40)?
            || u64_at(a.raw, 24)?.checked_add(1).ok_or(OVERFLOW)?
                != covered.checked_div(self.geometry.cluster).ok_or(EIO)?
        {
            return Err(EUCLEAN);
        }
        Ok(covered)
    }
}
struct Tree<'a> {
    root: &'a [u8],
    allocation: RunList<'a>,
    initialized: u64,
    bitmap: &'a [u8],
}
fn leaf_physical(v: &Volume, tree: &Tree<'_>, vcn: u64) -> Res<u64> {
    let off = vcn.checked_mul(BLOCK as u64).ok_or(OVERFLOW)?;
    let end = off.checked_add(BLOCK as u64).ok_or(OVERFLOW)?;
    if end > tree.initialized {
        return Err(EUCLEAN);
    }
    let byte = usize::try_from(vcn / 8).map_err(|_| OVERFLOW)?;
    if *tree.bitmap.get(byte).ok_or(EIO)? & (1u8 << (vcn % 8)) == 0 {
        return Err(EUCLEAN);
    }
    let mut found = None;
    tree.allocation.each(|_, r| {
        if off >= r.logical && end <= r.logical.checked_add(r.bytes).ok_or(OVERFLOW)? {
            if found.is_some() || r.disk == SPARSE {
                return Err(EUCLEAN);
            }
            let disk = r
                .disk
                .checked_add(off.checked_sub(r.logical).ok_or(EIO)?)
                .ok_or(OVERFLOW)?;
            if disk < 16 * 1024
                || disk % BLOCK as u64 != 0
                || disk.checked_add(BLOCK as u64).ok_or(OVERFLOW)?
                    > v.geometry.volume_bytes.saturating_sub(v.geometry.cluster)
            {
                return Err(EUCLEAN);
            }
            found = Some(disk);
        }
        Ok(())
    })?;
    found.ok_or(EUCLEAN)
}

// Validate the exact geometry and full initialized allocation stream. We
// deliberately do not allow sparse/uninitialized index blocks or listed I30.
fn strict_tree<'a>(
    v: &Volume,
    ctx: *mut c_void,
    rec: &'a [u8],
    bitmap_buf: &'a mut [u8],
) -> Res<Tree<'a>> {
    if v.geometry.cluster != BLOCK as u64
        || v.geometry.sector != 512
        || v.mft_listed
        || v.root_listed
    {
        return Err(EOPNOTSUPP);
    }
    let mut root = None;
    let mut alloc = None;
    let mut bitmap = None;
    visit(rec, |a| {
        if a.kind == ATTR_LIST || a.kind == REPARSE_POINT {
            return Err(EOPNOTSUPP);
        }
        if matches!(a.kind, INDEX_ROOT | INDEX_ALLOCATION | BITMAP) && a.is_i30()? {
            if a.flags != 0 {
                return Err(EOPNOTSUPP);
            }
            let p = match a.kind {
                INDEX_ROOT => &mut root,
                INDEX_ALLOCATION => &mut alloc,
                BITMAP => &mut bitmap,
                _ => return Err(EIO),
            };
            if p.is_some() {
                return Err(EUCLEAN);
            }
            *p = Some(a);
        }
        Ok(())
    })?;
    let root = root.ok_or(EOPNOTSUPP)?.value()?;
    if u32_at(root, 0)? != FILE_NAME
        || u32_at(root, 4)? != 1
        || u32_at(root, 8)? != BLOCK as u32
        || root.get(12) != Some(&1)
    {
        return Err(EOPNOTSUPP);
    }
    let a = alloc.ok_or(EOPNOTSUPP)?;
    let allocation = RunList::new(a, v.geometry, false)?;
    let initialized = allocation.fully_allocated(a)?;
    if initialized != u64_at(a.raw, 48)?
        || initialized != u64_at(a.raw, 56)?
        || initialized % BLOCK as u64 != 0
        || initialized / BLOCK as u64 > (INDEX_VISITED * 8) as u64
    {
        return Err(EOPNOTSUPP);
    }
    let bm = bitmap.ok_or(EOPNOTSUPP)?;
    let bitmap = if bm.resident {
        bm.value()?
    } else {
        let list = RunList::new(bm, v.geometry, false)?;
        let alloc = list.fully_allocated(bm)?;
        let size = u64_at(bm.raw, 48)?;
        if size != u64_at(bm.raw, 56)? || size > alloc || size > INDEX_VISITED as u64 {
            return Err(EOPNOTSUPP);
        }
        let buf = bitmap_buf.get_mut(..size as usize).ok_or(EIO)?;
        let mut copied = 0usize;
        list.each(|_, r| {
            if copied >= buf.len() {
                return Ok(());
            }
            let n = (r
                .bytes
                .min(buf.len().checked_sub(copied).ok_or(EIO)? as u64))
                as usize;
            disk_read(
                ctx,
                v.geometry.volume_bytes,
                r.disk,
                buf.get_mut(copied..copied.checked_add(n).ok_or(OVERFLOW)?)
                    .ok_or(EIO)?,
            )?;
            copied = copied.checked_add(n).ok_or(OVERFLOW)?;
            Ok(())
        })?;
        if copied != buf.len() {
            return Err(EUCLEAN);
        }
        &*buf
    };
    if bitmap.len() > INDEX_VISITED
        || (bitmap.len() as u64).checked_mul(8).ok_or(OVERFLOW)? < initialized / BLOCK as u64
    {
        return Err(EOPNOTSUPP);
    }
    Ok(Tree {
        root,
        allocation,
        initialized,
        bitmap,
    })
}

fn node_header(node: &[u8], root: bool) -> Res<(usize, usize, usize, bool)> {
    let h = node.get(if root { 16 } else { 24 }..).ok_or(EIO)?;
    let first = u32_at(h, 0)? as usize;
    let used = u32_at(h, 4)? as usize;
    let allocated = u32_at(h, 8)? as usize;
    let flags = *h.get(12).ok_or(EIO)?;
    if first < 16
        || first % 8 != 0
        || used < first
        || used % 8 != 0
        || used > allocated
        || allocated != h.len()
        || flags > 1
        || (root && first != 16)
        || (root && used != allocated)
    {
        return Err(EUCLEAN);
    }
    Ok((first, used, allocated, flags != 0))
}
#[derive(Clone, Copy)]
struct Entry<'a> {
    reference: u64,
    name: &'a [u8],
    key: &'a [u8],
    len: usize,
    child: Option<u64>,
    terminal: bool,
}
fn entry<'a>(
    h: &'a [u8],
    at: usize,
    used: usize,
    internal: bool,
    parent: u64,
    pseq: u16,
    records: u64,
) -> Res<Entry<'a>> {
    let e = h.get(at..used).ok_or(EIO)?;
    let reference = u64_at(e, 0)?;
    let len = u16_at(e, 8)? as usize;
    let kl = u16_at(e, 10)? as usize;
    let flags = u16_at(e, 12)?;
    if flags & !3 != 0 || internal != (flags & 1 != 0) || len < 16 || len % 8 != 0 {
        return Err(EUCLEAN);
    }
    let raw = bytes(e, 0, len)?;
    let child = if internal {
        Some(u64_at(raw, len.checked_sub(8).ok_or(EIO)?)?)
    } else {
        None
    };
    let terminal = flags & 2 != 0;
    let expected = align8(16usize.checked_add(kl).ok_or(OVERFLOW)?)?
        .checked_add(if internal { 8 } else { 0 })
        .ok_or(OVERFLOW)?;
    if len != expected || at.checked_add(len).ok_or(OVERFLOW)? > used {
        return Err(EUCLEAN);
    }
    if terminal {
        if kl != 0 || at.checked_add(len).ok_or(OVERFLOW)? != used {
            return Err(EUCLEAN);
        }
        return Ok(Entry {
            reference,
            name: &[],
            key: &[],
            len,
            child,
            terminal,
        });
    }
    if reference & REF_MASK < 16 || reference & REF_MASK >= records || reference >> 48 == 0 {
        return Err(EUCLEAN);
    }
    let key = bytes(raw, 16, kl)?;
    if u64_at(key, 0)? != parent | ((pseq as u64) << 48) {
        return Err(EUCLEAN);
    }
    let n = *key.get(64).ok_or(EIO)? as usize;
    if n == 0
        || *key.get(65).ok_or(EIO)? > 3
        || kl
            != 66usize
                .checked_add(n.checked_mul(2).ok_or(OVERFLOW)?)
                .ok_or(OVERFLOW)?
    {
        return Err(EIO);
    }
    let name = bytes(key, 66, n.checked_mul(2).ok_or(OVERFLOW)?)?;
    Ok(Entry {
        reference,
        name,
        key,
        len,
        child,
        terminal,
    })
}

fn prove_index_reference(
    v: &Volume,
    ctx: *mut c_void,
    e: Entry<'_>,
    scratch: &mut [u8],
    old: Option<Overlay<'_>>,
) -> Res<()> {
    let rec = old_record(v, ctx, e.reference & REF_MASK, scratch, old)?;
    if u16_at(rec, 16)? != (e.reference >> 48) as u16
        || u64_at(rec, 32)? != 0
        || ((u16_at(rec, 22)? & 2) != 0) != ((u32_at(e.key, 56)? & 0x10000000) != 0)
    {
        return Err(EUCLEAN);
    }
    let mut found = false;
    visit(rec, |a| {
        if a.kind == ATTR_LIST {
            return Err(EOPNOTSUPP);
        }
        if a.kind == FILE_NAME {
            let key = a.value()?;
            if key.get(65) == e.key.get(65)
                && u64_at(key, 0)? == u64_at(e.key, 0)?
                && key.get(66..) == Some(e.name)
            {
                if found || a.flags != 0 || a.named {
                    return Err(EUCLEAN);
                }
                found = true;
            }
        }
        Ok(())
    })?;
    if !found {
        return Err(EUCLEAN);
    }
    Ok(())
}

#[derive(Clone, Copy)]
struct Frame {
    id: u64,
    at: usize,
    after_child: bool,
    routed: bool,
    child_routed: bool,
    keys: usize,
}
const EMPTY: Frame = Frame {
    id: ROOT,
    at: 0,
    after_child: false,
    routed: false,
    child_routed: false,
    keys: 0,
};
#[derive(Clone, Copy)]
struct Route {
    disk: u64,
    vcn: u64,
    depth: usize,
    ancestor_vcn: u64,
    ancestor_disk: u64,
    security: u32,
}
#[derive(Clone, Copy)]
enum Search<'a> {
    Insert { fit: bool },
    Existing { reference: u64, key: &'a [u8] },
    Separator { reference: u64, key: &'a [u8], new_name: Option<&'a [u8]>, allocated: bool },
}

// Entire index is visited in strict collation order, including internal keys
// and DOS aliases. Routing is simultaneously followed through exactly one
// child per ancestor. All bitmap-set blocks must be reachable once (and all
// leaves equally deep). IDs and old-name bounds are independent of log plan.
// A single INDX buffer is reloaded when unwinding ancestors; no recursion or
// depth-scaled stack allocation. Separate audit scratch for live MFT refs.
fn route(
    v: &Volume,
    ctx: *mut c_void,
    table: &[u8],
    parent: u64,
    pseq: u16,
    name: &[u8],
    search: Search<'_>,
    old: Option<Overlay<'_>>,
    parent_buf: &mut [u8],
    slot: &mut [u8],
    audit: &mut [u8],
    masks: &mut [u8],
) -> Res<Route> {
    valid_name(name)?;
    if parent < 16
        || parent_buf.len() != BLOCK
        || slot.len() != BLOCK
        || audit.len() != BLOCK
        || masks.len() < 2 * INDEX_VISITED + 510 + 255
    {
        return Err(EINVAL);
    }
    let mut key = [0u8; MAX_FN];
    let n = make_filename(&mut key, parent, pseq, name, 0)?;
    let wanted = bytes(&key, 66, n.checked_sub(66).ok_or(EIO)?)?;
    let rec = old_record(v, ctx, parent, parent_buf, old)?;
    let security = parent_security(rec, pseq)?;
    let (bitmap_buf, rest) = masks.split_at_mut_checked(INDEX_VISITED).ok_or(EIO)?;
    let (visited, rest) = rest.split_at_mut_checked(INDEX_VISITED).ok_or(EIO)?;
    let (previous, rest) = rest.split_at_mut_checked(510).ok_or(EIO)?;
    let utf8: &mut [u8; 255] = rest
        .get_mut(..255)
        .ok_or(EIO)?
        .try_into()
        .map_err(|_| EIO)?;
    visited.fill(0);
    let tree = strict_tree(v, ctx, rec, bitmap_buf)?;
    let blocks = tree.initialized / BLOCK as u64;
    let mut stack = [EMPTY; INDEX_DEPTH + 1];
    stack.first_mut().ok_or(EIO)?.routed = !matches!(search, Search::Separator { .. });
    let mut depth = 0usize;
    let mut loaded = ROOT;
    let mut prev_len = 0usize;
    let mut leaf_depth = None;
    let mut selected = None;
    let mut matched = false;
    let mut right_bound_checked = false;
    loop {
        let frame = *stack.get(depth).ok_or(EOPNOTSUPP)?;
        let is_root = frame.id == ROOT;
        if !is_root && loaded != frame.id {
            let disk = leaf_physical(v, &tree, frame.id)?;
            if let Some(raw) = old.map_or(Ok(None), |o| o.block(disk))? {
                slot.copy_from_slice(raw);
            } else {
                disk_read(ctx, v.geometry.volume_bytes, disk, slot)?;
            }
            fixup_indx(slot)?;
            if u64_at(slot, 16)? != frame.id {
                return Err(EUCLEAN);
            }
            loaded = frame.id;
        }
        let node = if is_root { tree.root } else { &*slot };
        let (first, used, allocated, internal) = node_header(node, is_root)?;
        if is_root && !internal {
            return Err(EOPNOTSUPP);
        }
        if frame.at == 0 && !is_root {
            let idx = usize::try_from(frame.id / 8).map_err(|_| OVERFLOW)?;
            let b = visited.get_mut(idx).ok_or(EOPNOTSUPP)?;
            let mask = 1u8 << (frame.id % 8);
            if *b & mask != 0 {
                return Err(EUCLEAN);
            }
            *b |= mask;
            if !internal {
                if leaf_depth.is_some_and(|d| d != depth) {
                    return Err(EUCLEAN);
                }
                leaf_depth = Some(depth);
                if frame.routed {
                    if selected.is_some() {
                        return Err(EUCLEAN);
                    }
                    let need = align8(16usize.checked_add(n).ok_or(OVERFLOW)?)?;
                    if matches!(search, Search::Insert { fit: true })
                        && used.checked_add(need).ok_or(OVERFLOW)? > allocated
                    {
                        return Err(ENOSPC);
                    }
                    let ancestor_vcn=stack.get(depth.checked_sub(1).ok_or(EIO)?).ok_or(EIO)?.id;
                    let ancestor_disk=if ancestor_vcn==ROOT {mft_block(v,parent)?.disk}
                        else {leaf_physical(v,&tree,ancestor_vcn)?};
                    selected = Some(Route {
                        disk: leaf_physical(v, &tree, frame.id)?,
                        vcn: frame.id,
                        depth,
                        ancestor_vcn,
                        ancestor_disk,
                        security,
                    });
                }
            }
        }
        let at = if frame.at == 0 { first } else { frame.at };
        let h = node.get(if is_root { 16 } else { 24 }..).ok_or(EIO)?;
        let e = entry(h, at, used, internal, parent, pseq, v.records)?;
        if internal && !frame.after_child {
            let cmp = if e.terminal {
                core::cmp::Ordering::Greater
            } else {
                cmp_raw(table, e.name, wanted)?
            };
            let separator_here = matches!(search,Search::Separator {allocated,..} if allocated != is_root);
            if cmp == core::cmp::Ordering::Equal && !separator_here {
                // An existing internal separator is not a leaf mutation.
                return Err(if matches!(search, Search::Insert { .. }) {
                    EEXIST
                } else {
                    EOPNOTSUPP
                });
            }
            let child = e.child.ok_or(EUCLEAN)?;
            let _ = leaf_physical(v, &tree, child)?;
            let chosen = frame.routed && !frame.child_routed && cmp == core::cmp::Ordering::Greater;
            let f = stack.get_mut(depth).ok_or(EIO)?;
            f.at = at;
            f.after_child = true;
            f.child_routed |= chosen;
            depth = depth.checked_add(1).ok_or(OVERFLOW)?;
            *stack.get_mut(depth).ok_or(EOPNOTSUPP)? = Frame {
                id: child,
                routed: chosen,
                ..EMPTY
            };
            continue;
        }
        if e.terminal {
            if frame.keys == 0 && !is_root {
                return Err(EOPNOTSUPP);
            } // do not edit malformed/empty allocated branches
            if internal && frame.routed && !frame.child_routed {
                return Err(EUCLEAN);
            }
            if depth == 0 {
                break;
            }
            depth = depth.checked_sub(1).ok_or(EIO)?;
            continue;
        }
        let _ = utf16_name(e.name, utf8)?;
        if prev_len != 0
            && cmp_raw(table, bytes(previous, 0, prev_len)?, e.name)? != core::cmp::Ordering::Less
        {
            return Err(EOPNOTSUPP);
        }
        // A separator rename must remain strictly below the immediate
        // successor in global in-order traversal, including child keys.
        // We check that successor only once, after matching the old key.
        if let Search::Separator { new_name: Some(name), .. } = search {
            if matched && !right_bound_checked {
                if cmp_raw(table,name,e.name)? != core::cmp::Ordering::Less {return Err(EOPNOTSUPP);}
                right_bound_checked=true;
            }
        }
        if cmp_raw(table, e.name, wanted)? == core::cmp::Ordering::Equal {
            match search {
                Search::Insert { .. } => return Err(EEXIST),
                Search::Existing { reference, key } => {
                    if internal
                        || !frame.routed
                        || matched
                        || e.reference != reference
                        || e.key != key
                    {
                        return Err(EUCLEAN);
                    }
                    matched = true;
                }
                Search::Separator { reference,key,new_name,allocated } => {
                    // Distinguish the existing resident-root and new
                    // allocated-internal operations: no leaf mutation here.
                    if !internal || allocated == is_root { return Err(EOPNOTSUPP); }
                    if matched || e.reference!=reference || e.key!=key { return Err(EUCLEAN); }
                    if let Some(name)=new_name {
                        // The preceding key is the maximum of the left
                        // subtree; requiring a strict gap preserves routing.
                        if prev_len==0 || cmp_raw(table,bytes(previous,0,prev_len)?,name)?!=core::cmp::Ordering::Less {
                            return Err(EOPNOTSUPP);
                        }
                    }
                    matched=true;
                    let disk=if is_root {mft_block(v,parent)?.disk}else{leaf_physical(v,&tree,frame.id)?};
                    let ancestor_vcn=if is_root{ROOT}else{stack.get(depth.checked_sub(1).ok_or(EIO)?).ok_or(EIO)?.id};
                    let ancestor_disk=if ancestor_vcn==ROOT{mft_block(v,parent)?.disk}else{leaf_physical(v,&tree,ancestor_vcn)?};
                    selected=Some(Route{disk,vcn:frame.id,depth,ancestor_vcn,ancestor_disk,security});
                }
            }
        }
        put(previous, 0, e.name)?;
        prev_len = e.name.len();
        prove_index_reference(v, ctx, e, audit, old)?;
        let f = stack.get_mut(depth).ok_or(EIO)?;
        f.at = at.checked_add(e.len).ok_or(OVERFLOW)?;
        f.after_child = false;
        f.keys = f.keys.checked_add(1).ok_or(OVERFLOW)?;
    }
    let bitmap = tree.bitmap;
    for (i, &b) in bitmap.iter().enumerate() {
        let off = (i as u64).checked_mul(8).ok_or(OVERFLOW)?;
        if off >= blocks && b != 0 {
            return Err(EUCLEAN);
        }
        if *visited.get(i).ok_or(EIO)? != b {
            return Err(EUCLEAN);
        }
        if off < blocks && blocks - off < 8 && b >> ((blocks - off) as u32) != 0 {
            return Err(EUCLEAN);
        }
    }
    if matches!(search, Search::Existing { .. } | Search::Separator { .. }) && !matched {
        return Err(EUCLEAN);
    }
    if matches!(search,Search::Separator {new_name:Some(_),..}) && !right_bound_checked {return Err(EUCLEAN);}
    selected.ok_or(EUCLEAN)
}

// Seal the validated, decoded INDX after shifting entries. Every trailer
// moved by an insertion gets its corresponding new USA saved word.
fn seal_indx(node: &mut [u8]) -> Res<()> {
    if node.len() != BLOCK || node.get(..4) != Some(b"INDX") {
        return Err(EINVAL);
    }
    let off = u16_at(node, 4)? as usize;
    let count = u16_at(node, 6)? as usize;
    let before = 24usize
        .checked_add(u32_at(node, 24)? as usize)
        .ok_or(OVERFLOW)?;
    let end = off
        .checked_add(count.checked_mul(2).ok_or(OVERFLOW)?)
        .ok_or(OVERFLOW)?;
    if off < 40 || count != 9 || end > 510 || end > before {
        return Err(EUCLEAN);
    }
    let mut marker = u16_at(node, off)?.wrapping_add(1);
    if marker == 0 || marker == 0xffff {
        marker = 1;
    }
    for i in 1usize..count {
        let trailer = i
            .checked_mul(512)
            .and_then(|x| x.checked_sub(2))
            .ok_or(EIO)?;
        let value = u16_at(node, trailer)?;
        p16(
            node,
            off.checked_add(i.checked_mul(2).ok_or(OVERFLOW)?)
                .ok_or(OVERFLOW)?,
            value,
        )?;
        p16(node, trailer, marker)?;
    }
    p16(node, off, marker)
}
fn insert_indx(
    v: &Volume,
    table: &[u8],
    spec: Spec<'_>,
    r: Route,
    node: &mut [u8],
    key: &[u8],
) -> Res<()> {
    fixup_indx(node)?;
    if u64_at(node, 16)? != r.vcn {
        return Err(EUCLEAN);
    }
    insert_indx_decoded(v, table, spec, node, key)?;
    seal_indx(node)
}
fn insert_indx_decoded(
    v: &Volume,
    table: &[u8],
    spec: Spec<'_>,
    node: &mut [u8],
    key: &[u8],
) -> Res<()> {
    let (first, used, allocated, internal) = node_header(node, false)?;
    if internal {
        return Err(EUCLEAN);
    }
    let need = align8(16usize.checked_add(key.len()).ok_or(OVERFLOW)?)?;
    let new_used = used.checked_add(need).ok_or(OVERFLOW)?;
    if new_used > allocated {
        return Err(ENOSPC);
    }
    let h = node.get_mut(24..).ok_or(EIO)?;
    let wanted = key.get(66..).ok_or(EIO)?;
    let mut at = first;
    let pos = loop {
        let e = entry(h, at, used, false, spec.parent, spec.parent_seq, v.records)?;
        if e.terminal {
            break at;
        }
        match cmp_raw(table, e.name, wanted)? {
            core::cmp::Ordering::Equal => return Err(EEXIST),
            core::cmp::Ordering::Greater => break at,
            _ => {}
        }
        at = at.checked_add(e.len).ok_or(OVERFLOW)?;
    };
    for i in (pos..used).rev() {
        let byte = *h.get(i).ok_or(EIO)?;
        *h.get_mut(i.checked_add(need).ok_or(OVERFLOW)?).ok_or(EIO)? = byte;
    }
    let target = h
        .get_mut(pos..pos.checked_add(need).ok_or(OVERFLOW)?)
        .ok_or(EIO)?;
    target.fill(0);
    p64(target, 0, spec.number | ((spec.seq as u64) << 48))?;
    p16(target, 8, u16::try_from(need).map_err(|_| OVERFLOW)?)?;
    p16(target, 10, u16::try_from(key.len()).map_err(|_| OVERFLOW)?)?;
    put(target, 16, key)?;
    p32(h, 4, u32::try_from(new_used).map_err(|_| OVERFLOW)?)?;
    Ok(())
}

fn validate_leaf_disk(v: &Volume, j: &journal::Desc, exclude: &[u64], disk: u64) -> Res<()> {
    let end = disk.checked_add(BLOCK as u64).ok_or(OVERFLOW)?;
    if disk < 16 * 1024
        || disk % BLOCK as u64 != 0
        || end > v.geometry.volume_bytes.saturating_sub(v.geometry.cluster)
        || (disk < j.base.checked_add(j.bytes).ok_or(OVERFLOW)? && j.base < end)
        || exclude.contains(&disk)
        || disk == mft_block(v, j.number)?.disk
        || disk == mft_block(v, 5)?.disk
    {
        return Err(EUCLEAN);
    }
    Ok(())
}
fn index_plan(v: &Volume, j: &journal::Desc, p: Placement, disk: u64) -> Res<[u64; 4]> {
    validate_leaf_disk(v, j, &p.plan(), disk)?;
    Ok([p.dirty.disk, p.target.disk, p.bitmap.disk, disk])
}
fn index_resize_plan(
    v: &Volume,
    j: &journal::Desc,
    p: ResizePlacement,
    disk: u64,
) -> Res<[u64; 3]> {
    validate_leaf_disk(v, j, &p.plan(), disk)?;
    Ok([p.dirty.disk, p.target.disk, disk])
}

fn mft_bitmap_byte(
    v: &Volume,
    ctx: *mut c_void,
    bm: &BitmapMap,
    byte: u64,
    old: Option<Overlay<'_>>,
) -> Res<u8> {
    if byte >= bm.initialized || byte >= bm.size {
        return Err(EUCLEAN);
    }
    let mut b = [0u8; 1];
    if let Some(o) = old {
        let loc = bitmap_block(v, bm, byte.checked_mul(8).ok_or(OVERFLOW)?)?;
        if let Some(block) = o.block(loc.disk)? {
            b[0] = *block.get(loc.inner).ok_or(EIO)?;
        } else {
            bm.runs.read(ctx, v.geometry, byte, &mut b)?;
        }
    } else {
        bm.runs.read(ctx, v.geometry, byte, &mut b)?;
    }
    Ok(b[0])
}

// Read and compare every initialized record's in-use flag with the MFT
// bitmap. Every physical run of every live attribute, named or unnamed,
// is decoded. Each modified disk block must have exactly the expected
// owner; no overlaps with other data or metadata attributes, including
// $BadClus and $Bitmap. Refuse ATTR_LIST and extension records globally.
// This is an ownership audit, not a complete NTFS scrub.
fn prove_ownership(
    v: &Volume,
    ctx: *mut c_void,
    bm: &BitmapMap,
    parent: u64,
    plan: &[u64],
    leaf_idx: usize,
    bitmap_idx: Option<usize>,
    record: &mut [u8],
    old: Option<Overlay<'_>>,
) -> Res<()> {
    if !(3..=4).contains(&plan.len())
        || leaf_idx >= plan.len()
        || leaf_idx == 0
        || bitmap_idx.is_some_and(|i| i == 0 || i == leaf_idx || i >= plan.len())
    {
        return Err(EINVAL);
    }
    let mut roles = [Owner::MftData; 4];
    *roles.get_mut(leaf_idx).ok_or(EINVAL)? = Owner::Index(parent);
    if let Some(i) = bitmap_idx {
        *roles.get_mut(i).ok_or(EINVAL)? = Owner::MftBitmap;
    }
    audit_ownership(
        v,
        ctx,
        bm,
        None,
        plan,
        roles.get(..plan.len()).ok_or(EINVAL)?,
        record,
        old,
    )
}
#[derive(Clone, Copy, PartialEq, Eq)]
enum Owner {
    MftData,
    MftBitmap,
    VolumeBitmap,
    Index(u64),
    FileData(u64),
    Free,
}
fn audit_ownership(
    v: &Volume,
    ctx: *mut c_void,
    bm: &BitmapMap,
    volume: Option<&BitmapMap>,
    plan: &[u64],
    roles: &[Owner],
    record: &mut [u8],
    old: Option<Overlay<'_>>,
) -> Res<()> {
    if !(3..=7).contains(&plan.len())
        || roles.len() != plan.len()
        || (volume.is_none()
            && roles
                .iter()
                .any(|r| matches!(r, Owner::VolumeBitmap | Owner::Free | Owner::FileData(_))))
    {
        return Err(EINVAL);
    }
    let mut owners = [0u8; 7];
    let mut cached = u64::MAX;
    let mut bits = 0u8;
    for n in 0..v.records {
        if cached != n / 8 {
            cached = n / 8;
            bits = mft_bitmap_byte(v, ctx, bm, cached, old)?;
        }
        let active = bits & (1u8 << (n % 8)) != 0;
        let rec = match old_record(v, ctx, n, record, old) {
            Ok(r) if active => r,
            Ok(_) => return Err(EUCLEAN),
            Err(ENOENT) if !active => continue,
            Err(ENOENT) => return Err(EUCLEAN),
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
            let end = u64_at(a.raw, 24)?;
            let list = RunList::new(a, v.geometry, true)?;
            let mft = n == 0 && a.kind == DATA && !a.named;
            let bitmap = n == 0 && a.kind == BITMAP && !a.named;
            let index = a.kind == INDEX_ALLOCATION && a.is_i30()?;
            let vol_owner = n == 6 && a.kind == DATA && !a.named;
            if vol_owner
                && volume.is_some_and(|b| {
                    u64_at(a.raw, 48) != Ok(b.size) || u64_at(a.raw, 56) != Ok(b.initialized)
                })
            {
                return Err(EUCLEAN);
            }
            let exact = if mft {
                Some(&v.mft)
            } else if bitmap {
                Some(&bm.runs)
            } else if vol_owner {
                volume.map(|b| &b.runs)
            } else {
                None
            };
            if exact.is_some() && a.flags != 0 {
                return Err(EUCLEAN);
            }
            let (count, covered) = list.each(|i, run| {
                if let Some(expected) = exact {
                    if expected.values.get(i) != Some(&run) {
                        return Err(EUCLEAN);
                    }
                }
                if run.disk == SPARSE {
                    return Ok(());
                }
                let re = run.disk.checked_add(run.bytes).ok_or(OVERFLOW)?;
                for i in 0..plan.len() {
                    let disk = plan.get(i).ok_or(EIO)?;
                    let de = disk.checked_add(BLOCK as u64).ok_or(OVERFLOW)?;
                    if run.disk >= de || *disk >= re {
                        continue;
                    }
                    let expected = match roles.get(i).ok_or(EIO)? {
                        Owner::MftData => mft,
                        Owner::MftBitmap => bitmap,
                        Owner::VolumeBitmap => vol_owner,
                        Owner::Index(parent) => index && n == *parent,
                        Owner::FileData(number) => n == *number && a.kind == DATA && !a.named,
                        Owner::Free => false,
                    };
                    if !expected || a.flags != 0 || *disk < run.disk || de > re {
                        return Err(EUCLEAN);
                    }
                    let count = owners.get_mut(i).ok_or(EIO)?;
                    if *count != 0 {
                        return Err(EUCLEAN);
                    }
                    *count = 1;
                }
                Ok(())
            })?;
            let clusters = covered.checked_div(v.geometry.cluster).ok_or(EIO)?;
            if clusters != 0 && end.checked_add(1).ok_or(OVERFLOW)? != clusters {
                return Err(EUCLEAN);
            }
            if let Some(expected) = exact {
                if count != expected.count || covered != expected.covered {
                    return Err(EUCLEAN);
                }
            }
            Ok(())
        })?;
    }
    for (count, role) in owners.iter().zip(roles) {
        if *count != (*role != Owner::Free) as u8 {
            return Err(EUCLEAN);
        }
    }
    if let Some(map) = volume {
        for (disk, role) in plan.iter().zip(roles) {
            let cluster = disk.checked_div(v.geometry.cluster).ok_or(EIO)?;
            let bits = mft_bitmap_byte(v, ctx, map, cluster / 8, old)?;
            if ((bits & (1u8 << (cluster % 8))) != 0) != (*role != Owner::Free) {
                return Err(EUCLEAN);
            }
        }
        return Ok(());
    }
    // $Bitmap record 6 is outside any mutable MFT block in this design.
    let rec = v.record(ctx, 6, record)?;
    let a = data_attr(rec)?.ok_or(EIO)?;
    if a.flags != 0 {
        return Err(EOPNOTSUPP);
    }
    for disk in plan {
        let cluster = disk.checked_div(v.geometry.cluster).ok_or(EIO)?;
        let off = cluster / 8;
        let b = if a.resident {
            *a.value()?
                .get(usize::try_from(off).map_err(|_| OVERFLOW)?)
                .ok_or(EIO)?
        } else {
            let list = RunList::new(a, v.geometry, false)?;
            let alloc = list.fully_allocated(a)?;
            let size = u64_at(a.raw, 48)?;
            let init = u64_at(a.raw, 56)?;
            if off >= init || init > size || size > alloc {
                return Err(EUCLEAN);
            }
            let mut found = None;
            list.each(|_, r| {
                if off >= r.logical && off < r.logical.checked_add(r.bytes).ok_or(OVERFLOW)? {
                    if found.is_some() {
                        return Err(EUCLEAN);
                    }
                    let mut b = [0u8; 1];
                    disk_read(
                        ctx,
                        v.geometry.volume_bytes,
                        r.disk
                            .checked_add(off.checked_sub(r.logical).ok_or(EIO)?)
                            .ok_or(OVERFLOW)?,
                        &mut b,
                    )?;
                    found = Some(b[0]);
                }
                Ok(())
            })?;
            found.ok_or(EUCLEAN)?
        };
        if b & (1u8 << (cluster % 8)) == 0 {
            return Err(EUCLEAN);
        }
    }

    Ok(())
}

fn mutate(
    v: &Volume,
    table: &[u8],
    p: Placement,
    spec: Spec<'_>,
    r: Route,
    directory: bool,
    blocks: &mut [u8],
) -> Res<()> {
    if blocks.len() != CREATE_BYTES || spec.seq == 0 || spec.parent_seq == 0 {
        return Err(EINVAL);
    }
    let (dirty, rest) = blocks.split_at_mut(BLOCK);
    let (target, rest) = rest.split_at_mut(BLOCK);
    let (bitmap, leaf) = rest.split_at_mut(BLOCK);
    let mut key = [0u8; MAX_FN];
    let n = make_filename(&mut key, spec.parent, spec.parent_seq, spec.name, spec.time)?;
    if directory { p32(&mut key,56,0x10000020)?; }
    let key = bytes(&key, 0, n)?;
    let rec = block_record(v, p.target, target)?;
    let (seq, marker) = free_sequence(rec)?;
    if seq != spec.seq {
        return Err(EUCLEAN);
    }
    if directory { new_dir_record(v,rec,spec,marker,r.security,key)?; }
    else { new_file_record(rec,spec.number,seq,marker,r.security,spec.time,key)?; }
    let b = bitmap.get_mut(p.bitmap.inner).ok_or(EIO)?;
    if *b & p.bitmap.mask != 0 {
        return Err(EUCLEAN);
    }
    *b |= p.bitmap.mask;
    insert_indx(v, table, spec, r, leaf, key)?;
    set_dirty_record(v, p.dirty, dirty)
}

#[cfg(not(test))]
pub(crate) fn recover(
    v: &Volume,
    ctx: *mut c_void,
    table: &[u8],
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<[u64; 4]> {
    let h = j.header;
    let bm = mft_bitmap(v, ctx, scratch)?;
    let p = placement(v, &j.desc, &bm, h.offset, h.target_number)?;
    let disk = h.items.get(3).ok_or(EIO)?.target;
    let plan = index_plan(v, &j.desc, p, disk)?;
    let needed = 2 * CREATE_BYTES + WORK;
    let area = work.get_mut(..needed).ok_or(EINVAL)?;
    let (payloads, extra) = area.split_at_mut(2 * CREATE_BYTES);
    load_namespace_recovery(j, io, &plan, payloads, current)?;
    let (old, new) = payloads.split_at_mut(CREATE_BYTES);
    let mut name = [0u8; MAX_NAME];
    let (len, time) = derive(v, p, h, new, scratch, &mut name)?;
    let spec = Spec {
        parent: h.offset,
        parent_seq: h.length as u16,
        number: h.target_number,
        seq: h.target_sequence,
        name: bytes(&name, 0, len)?,
        time,
    };
    let overlay = Some(Overlay { plan: &plan, old });
    let (slot, rest) = extra.split_at_mut(BLOCK);
    let (audit, mask) = rest.split_at_mut(BLOCK);
    let r = route(
        v,
        ctx,
        table,
        spec.parent,
        spec.parent_seq,
        spec.name,
        Search::Insert { fit: true },
        overlay,
        scratch,
        slot,
        audit,
        mask,
    )?;
    if r.disk != disk {
        return Err(EUCLEAN);
    }
    prove_ownership(
        v,
        ctx,
        &bm,
        spec.parent,
        &plan,
        3,
        Some(2),
        scratch,
        overlay,
    )?;
    mutate(v, table, p, spec, r, h.kind==journal::KIND_INDEX_MKDIR, old)?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok(plan)
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) extern "C" fn rntfs_index_create_workspace_size() -> usize {
    WORK
}

// C owns all scratch and holds the mount journal mutex. attempted is only
// set immediately before the first transaction call; errors during pure
// validation must not latch the mount into the failed-I/O state.
#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_index_create(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    table: *const u8,
    parent: u64,
    pseq: u16,
    name: *const u8,
    len: usize,
    time: u64,
    retired: *const u8,
    directory: u8,
    blocks: *mut u8,
    scratch: *mut u8,
    work: *mut u8,
    number: *mut u64,
    sequence: *mut u16,
    attempted: *mut u8,
) -> i32 {
    if ctx.is_null()
        || table.is_null()
        || name.is_null()
        || retired.is_null()
        || blocks.is_null()
        || scratch.is_null()
        || work.is_null()
        || number.is_null()
        || sequence.is_null()
        || attempted.is_null()
        || directory>1
        || len == 0
        || len > MAX_NAME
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
    let t = unsafe { slice::from_raw_parts(table, UPCASE_BYTES) };
    let n = unsafe { slice::from_raw_parts(name, len) };
    let retired = unsafe { slice::from_raw_parts(retired, RETIRED_BYTES) };
    let b = unsafe { slice::from_raw_parts_mut(blocks, CREATE_BYTES) };
    // C create_entry allocates metadata_workspace_size(4) for all creates.
    // Only regular allocated-leaf creation opts into the larger old-image
    // payload workspace in this change; mkdir remains legacy serial.
    let scratch_len = if directory == 0 {
        match journal::metadata_workspace_bytes(4) {
            Ok(n) => n,
            Err(e) => return e,
        }
    } else {
        BLOCK
    };
    let workspace = unsafe { slice::from_raw_parts_mut(scratch, scratch_len) };
    let w = unsafe { slice::from_raw_parts_mut(work, WORK) };
    let (slot, rest) = w.split_at_mut(BLOCK);
    let (audit, mask) = rest.split_at_mut(BLOCK);
    let mut exec = || -> Res<(u64, u16)> {
        let s = workspace.get_mut(..BLOCK).ok_or(EINVAL)?;
        let r = route(
            v,
            ctx,
            t,
            parent,
            pseq,
            n,
            Search::Insert { fit: true },
            None,
            s,
            slot,
            audit,
            mask,
        )?;
        let bm = mft_bitmap(v, ctx, s)?;
        let (num, seq, p) = select_free(v, ctx, &j.desc, &bm, parent, retired, s)?;
        let plan = index_plan(v, &j.desc, p, r.disk)?;
        for (disk, dst) in plan.iter().zip(b.chunks_exact_mut(BLOCK)) {
            disk_read(ctx, v.geometry.volume_bytes, *disk, dst)?;
        }
        let overlay = Some(Overlay {
            plan: &plan,
            old: b,
        });
        prove_ownership(v, ctx, &bm, parent, &plan, 3, Some(2), s, overlay)?;
        mutate(
            v,
            t,
            p,
            Spec {
                parent,
                parent_seq: pseq,
                number: num,
                seq,
                name: n,
                time,
            },
            r,
            directory!=0,
            b,
        )?;
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        unsafe {
            attempted.write(1);
        }
        j.transact_namespace(
            &mut io,
            if directory!=0 {journal::KIND_INDEX_MKDIR}else{journal::KIND_INDEX_CREATE},
            num,
            seq,
            parent,
            pseq,
            0,
            0,
            0,
            &plan,
            b,
            workspace,
        )?;
        Ok((num, seq))
    };
    match exec() {
        Ok((num, seq)) => {
            unsafe {
                number.write(num);
                sequence.write(seq);
            }
            0
        }
        Err(e) => e,
    }
}

#[derive(Clone, Copy)]
struct Existing {
    parent: u64,
    pseq: u16,
    key: [u8; MAX_FN],
    key_len: usize,
    name: [u8; MAX_NAME],
    name_len: usize,
}
impl Existing {
    fn name(&self) -> Res<&[u8]> {
        bytes(&self.name, 0, self.name_len)
    }
    fn key(&self) -> Res<&[u8]> {
        bytes(&self.key, 0, self.key_len)
    }
}
fn existing_kind(
    v: &Volume,
    ctx: *mut c_void,
    number: u64,
    seq: u16,
    scratch: &mut [u8],
    old: Option<Overlay<'_>>,
    directory: bool,
) -> Res<Existing> {
    let rec = old_record(v, ctx, number, scratch, old)?;
    let id = if directory {identity_common(rec,seq,true,false)?}else{identity(rec,seq)?};
    let mut key = [0; MAX_FN];
    let mut name = [0; MAX_NAME];
    let k = bytes(rec, id.key_at, id.key_len)?;
    put(&mut key, 0, k)?;
    let n = *k.get(64).ok_or(EIO)? as usize;
    for (dst, word) in name.iter_mut().zip(k.get(66..).ok_or(EIO)?.chunks_exact(2)) {
        *dst = u8::try_from(u16_at(word, 0)?).map_err(|_| EUCLEAN)?;
    }
    valid_name(bytes(&name, 0, n)?)?;
    Ok(Existing {
        parent: id.parent,
        pseq: id.parent_seq,
        key,
        key_len: id.key_len,
        name,
        name_len: n,
    })
}

fn existing(v:&Volume,ctx:*mut c_void,number:u64,seq:u16,scratch:&mut [u8],old:Option<Overlay<'_>>)->Res<Existing>{
    existing_kind(v,ctx,number,seq,scratch,old,false)
}

fn replace_indx_key(
    v: &Volume,
    spec: ResizeSpec<'_>,
    r: Route,
    node: &mut [u8],
    old: &[u8],
    new: &[u8],
) -> Res<()> {
    if old.len() != new.len() {
        return Err(EINVAL);
    }
    fixup_indx(node)?;
    if u64_at(node, 16)? != r.vcn {
        return Err(EUCLEAN);
    }
    let (mut at, used, _, internal) = node_header(node, false)?;
    if internal {
        return Err(EUCLEAN);
    }
    let h = node.get_mut(24..).ok_or(EIO)?;
    let mut found = None;
    loop {
        let e = entry(h, at, used, false, spec.parent, spec.parent_seq, v.records)?;
        if e.terminal {
            break;
        }
        if e.reference == spec.number | ((spec.seq as u64) << 48) {
            if found.is_some() || e.key != old {
                return Err(EUCLEAN);
            }
            found = Some(at.checked_add(16).ok_or(OVERFLOW)?);
        }
        at = at.checked_add(e.len).ok_or(OVERFLOW)?;
    }
    put(h, found.ok_or(EUCLEAN)?, new)?;
    seal_indx(node)
}

fn mutate_resize_leaf(
    v: &Volume,
    p: ResizePlacement,
    spec: ResizeSpec<'_>,
    r: Route,
    blocks: &mut [u8],
    scratch: &mut [u8],
) -> Res<()> {
    if blocks.len() != RESIZE_BYTES
        || scratch.len() != MAX_RECORD
        || spec.new_size > MAX_RESIDENT_SIZE
    {
        return Err(EOPNOTSUPP);
    }
    let (dirty, rest) = blocks.split_at_mut(BLOCK);
    let (target, leaf) = rest.split_at_mut(BLOCK);
    let record = block_record(v, p.target, target)?;
    fixup(record)?;
    let id = identity(record, spec.seq)?;
    if id.parent != spec.parent || id.parent_seq != spec.parent_seq {
        return Err(EUCLEAN);
    }
    let (old_at, old_size) = resident_value(record, spec.seq)?;
    let end = spec
        .off
        .checked_add(spec.input.len() as u64)
        .ok_or(OVERFLOW)?;
    if spec.input.is_empty() {
        if spec.off != 0 {
            return Err(EINVAL);
        }
    } else if end > spec.new_size || spec.new_size != (old_size as u64).max(end) {
        return Err(EOPNOTSUPP);
    }
    let size = usize::try_from(spec.new_size).map_err(|_| OVERFLOW)?;
    let payload = scratch.get_mut(..size).ok_or(EIO)?;
    payload.fill(0);
    put(payload, 0, bytes(record, old_at, old_size.min(size))?)?;
    put(
        payload,
        usize::try_from(spec.off).map_err(|_| OVERFLOW)?,
        spec.input,
    )?;
    let mut old_key = [0; MAX_FN];
    let mut new_key = [0; MAX_FN];
    let key = bytes(record, id.key_at, id.key_len)?;
    put(&mut old_key, 0, key)?;
    put(&mut new_key, 0, key)?;
    p64(&mut new_key, 16, spec.time)?;
    p64(&mut new_key, 24, spec.time)?;
    p64(&mut new_key, 40, spec.new_size)?;
    p64(&mut new_key, 48, spec.new_size)?;
    let new_key = bytes(&new_key, 0, id.key_len)?;
    put(record, id.key_at, new_key)?;
    p64(record, id.si_at.checked_add(8).ok_or(OVERFLOW)?, spec.time)?;
    p64(record, id.si_at.checked_add(16).ok_or(OVERFLOW)?, spec.time)?;
    let a = data_attr(record)?.ok_or(EIO)?;
    let at = (a.raw.as_ptr() as usize)
        .checked_sub(record.as_ptr() as usize)
        .ok_or(EIO)?;
    let len = a.raw.len();
    replace_resident(record, at, len, payload)?;
    seal_usa(record)?;
    replace_indx_key(v, spec, r, leaf, bytes(&old_key, 0, id.key_len)?, new_key)?;
    set_dirty_record(v, p.dirty, dirty)
}

#[cfg(not(test))]
pub(crate) fn recover_resize(
    v: &Volume,
    ctx: *mut c_void,
    table: &[u8],
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<[u64; 3]> {
    let h = &j.header;
    let p = resize_placement(v, &j.desc, h.offset, h.target_number)?;
    let disk = h.items.get(2).ok_or(EIO)?.target;
    let plan = index_resize_plan(v, &j.desc, p, disk)?;
    let area = work.get_mut(..2 * RESIZE_BYTES + WORK).ok_or(EINVAL)?;
    let (payloads, extra) = area.split_at_mut(2 * RESIZE_BYTES);
    load_namespace_recovery(j, io, &plan, payloads, current)?;
    let (old, new) = payloads.split_at_mut(RESIZE_BYTES);
    let overlay = Some(Overlay { plan: &plan, old });
    let e = existing(v, ctx, h.target_number, h.target_sequence, scratch, overlay)?;
    if e.parent != h.offset || e.pseq as u64 != h.length {
        return Err(EUCLEAN);
    }
    let (slot, rest) = extra.split_at_mut(BLOCK);
    let (audit, mask) = rest.split_at_mut(BLOCK);
    let r = route(
        v,
        ctx,
        table,
        e.parent,
        e.pseq,
        e.name()?,
        Search::Existing {
            reference: h.target_number | ((h.target_sequence as u64) << 48),
            key: e.key()?,
        },
        overlay,
        scratch,
        slot,
        audit,
        mask,
    )?;
    if r.disk != disk {
        return Err(EUCLEAN);
    }
    let bm = mft_bitmap(v, ctx, scratch)?;
    prove_ownership(v, ctx, &bm, e.parent, &plan, 2, None, scratch, overlay)?;
    if scratch.len() != BLOCK || current.len() != BLOCK {
        return Err(EINVAL);
    }
    scratch.copy_from_slice(bytes(new, BLOCK, BLOCK)?);
    let rec = block_record(v, p.target, scratch)?;
    fixup(rec)?;
    let id = identity(rec, h.target_sequence)?;
    if id.parent != e.parent || id.parent_seq != e.pseq {
        return Err(EUCLEAN);
    }
    let time = u64_at(rec, id.si_at.checked_add(8).ok_or(OVERFLOW)?)?;
    let (at, size) = resident_value(rec, h.target_sequence)?;
    if size as u64 != h.argument {
        return Err(EUCLEAN);
    }
    let off = usize::try_from(h.write_offset).map_err(|_| OVERFLOW)?;
    let n = h.write_length as usize;
    if off.checked_add(n).ok_or(OVERFLOW)? > size {
        return Err(EUCLEAN);
    }
    let input = current.get_mut(..n).ok_or(EIO)?;
    input.copy_from_slice(bytes(rec, at.checked_add(off).ok_or(OVERFLOW)?, n)?);
    mutate_resize_leaf(
        v,
        p,
        ResizeSpec {
            number: h.target_number,
            seq: h.target_sequence,
            parent: e.parent,
            parent_seq: e.pseq,
            new_size: h.argument,
            off: h.write_offset,
            input,
            time,
        },
        r,
        old,
        scratch,
    )?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok(plan)
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_index_resize(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    table: *const u8,
    number: u64,
    seq: u16,
    new_size: u64,
    off: u64,
    len: usize,
    input: *const u8,
    time: u64,
    blocks: *mut u8,
    scratch: *mut u8,
    work: *mut u8,
    attempted: *mut u8,
) -> i32 {
    if ctx.is_null()
        || table.is_null()
        || blocks.is_null()
        || scratch.is_null()
        || work.is_null()
        || attempted.is_null()
        || len > MAX_RESIDENT_SIZE as usize
        || (len != 0 && input.is_null())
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
    let t = unsafe { slice::from_raw_parts(table, UPCASE_BYTES) };
    let b = unsafe { slice::from_raw_parts_mut(blocks, RESIZE_BYTES) };
    let s = unsafe { slice::from_raw_parts_mut(scratch, BLOCK) };
    let w = unsafe { slice::from_raw_parts_mut(work, WORK) };
    let data = if len == 0 {
        &[]
    } else {
        unsafe { slice::from_raw_parts(input, len) }
    };
    let mut exec = || -> Res<()> {
        let e = existing(v, ctx, number, seq, s, None)?;
        let (slot, rest) = w.split_at_mut(BLOCK);
        let (audit, mask) = rest.split_at_mut(BLOCK);
        let r = route(
            v,
            ctx,
            t,
            e.parent,
            e.pseq,
            e.name()?,
            Search::Existing {
                reference: number | ((seq as u64) << 48),
                key: e.key()?,
            },
            None,
            s,
            slot,
            audit,
            mask,
        )?;
        let p = resize_placement(v, &j.desc, e.parent, number)?;
        let plan = index_resize_plan(v, &j.desc, p, r.disk)?;
        for (disk, dst) in plan.iter().zip(b.chunks_exact_mut(BLOCK)) {
            disk_read(ctx, v.geometry.volume_bytes, *disk, dst)?;
        }
        let bm = mft_bitmap(v, ctx, s)?;
        let overlay = Some(Overlay {
            plan: &plan,
            old: b,
        });
        prove_ownership(v, ctx, &bm, e.parent, &plan, 2, None, s, overlay)?;
        mutate_resize_leaf(
            v,
            p,
            ResizeSpec {
                number,
                seq,
                parent: e.parent,
                parent_seq: e.pseq,
                new_size,
                off,
                input: data,
                time,
            },
            r,
            b,
            s,
        )?;
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        unsafe {
            attempted.write(1);
        }
        j.transact_namespace(
            &mut io,
            journal::KIND_INDEX_RESIZE,
            number,
            seq,
            e.parent,
            e.pseq,
            new_size,
            off,
            len as u32,
            &plan,
            b,
            s,
        )
    };
    match exec() {
        Ok(()) => 0,
        Err(e) => e,
    }
}

// A leaf-local deletion never changes ancestor separators, allocated
// bitmap or runlists. Refuse removing the last key from a nonroot leaf;
// node removal/rebalancing is a separate, unsupported operation.
fn remove_indx_decoded(
    v: &Volume,
    spec: Spec<'_>,
    node: &mut [u8],
    key: &[u8],
    keep_nonempty: bool,
) -> Res<()> {
    let (mut at, used, _, internal) = node_header(node, false)?;
    if internal {
        return Err(EUCLEAN);
    }
    let h = node.get_mut(24..).ok_or(EIO)?;
    let mut found = None;
    let mut count = 0usize;
    loop {
        let e = entry(h, at, used, false, spec.parent, spec.parent_seq, v.records)?;
        if e.terminal {
            break;
        }
        count = count.checked_add(1).ok_or(OVERFLOW)?;
        if e.reference == spec.number | ((spec.seq as u64) << 48) {
            if found.is_some() || e.key != key {
                return Err(EUCLEAN);
            }
            found = Some((at, e.len));
        }
        at = at.checked_add(e.len).ok_or(OVERFLOW)?;
    }
    let (pos, len) = found.ok_or(EUCLEAN)?;
    if keep_nonempty && count <= 1 {
        return Err(EOPNOTSUPP);
    }
    let end = pos.checked_add(len).ok_or(OVERFLOW)?;
    let new_used = used.checked_sub(len).ok_or(EIO)?;
    for i in end..used {
        let b = *h.get(i).ok_or(EIO)?;
        *h.get_mut(i.checked_sub(len).ok_or(EIO)?).ok_or(EIO)? = b;
    }
    h.get_mut(new_used..used).ok_or(EIO)?.fill(0);
    p32(h, 4, u32::try_from(new_used).map_err(|_| OVERFLOW)?)
}

fn mutate_rename_leaf(
    v: &Volume,
    table: &[u8],
    p: ResizePlacement,
    spec: Spec<'_>,
    r: Route,
    directory: bool,
    blocks: &mut [u8],
) -> Res<()> {
    if blocks.len() != RESIZE_BYTES || spec.number < 24 {
        return Err(EINVAL);
    }
    valid_name(spec.name)?;
    let (dirty, rest) = blocks.split_at_mut(BLOCK);
    let (target, leaf) = rest.split_at_mut(BLOCK);
    let rec = block_record(v, p.target, target)?;
    fixup(rec)?;
    let id=if directory {identity_common(rec,spec.seq,true,false)?}else{identity(rec,spec.seq)?};
    if id.parent != spec.parent || id.parent_seq != spec.parent_seq {
        return Err(EUCLEAN);
    }
    let mut old_key = [0; MAX_FN];
    let mut new_key = [0; MAX_FN];
    put(&mut old_key, 0, bytes(rec, id.key_at, id.key_len)?)?;
    put(&mut new_key, 0, bytes(rec, id.key_at, 66)?)?;
    p64(&mut new_key, 24, spec.time)?;
    *new_key.get_mut(64).ok_or(EIO)? = spec.name.len() as u8;
    for (i, c) in spec.name.iter().enumerate() {
        p16(
            &mut new_key,
            66usize
                .checked_add(i.checked_mul(2).ok_or(OVERFLOW)?)
                .ok_or(OVERFLOW)?,
            *c as u16,
        )?;
    }
    let key = bytes(
        &new_key,
        0,
        66usize
            .checked_add(spec.name.len().checked_mul(2).ok_or(OVERFLOW)?)
            .ok_or(OVERFLOW)?,
    )?;
    let mut attr = None;
    visit(rec, |a| {
        if a.kind == FILE_NAME {
            attr = Some((
                (a.raw.as_ptr() as usize)
                    .checked_sub(rec.as_ptr() as usize)
                    .ok_or(EIO)?,
                a.raw.len(),
            ));
        }
        Ok(())
    })?;
    let (at, len) = attr.ok_or(EIO)?;
    p64(rec, id.si_at.checked_add(16).ok_or(OVERFLOW)?, spec.time)?;
    replace_resident(rec, at, len, key)?;
    seal_usa(rec)?;
    fixup_indx(leaf)?;
    if u64_at(leaf, 16)? != r.vcn {
        return Err(EUCLEAN);
    }
    remove_indx_decoded(v, spec, leaf, bytes(&old_key, 0, id.key_len)?, false)?;
    insert_indx_decoded(v, table, spec, leaf, key)?;
    seal_indx(leaf)?;
    set_dirty_record(v, p.dirty, dirty)
}

fn index_unlink_plan(v: &Volume, j: &journal::Desc, p: Placement, disk: u64) -> Res<[u64; 4]> {
    validate_leaf_disk(v, j, &p.plan(), disk)?;
    // Remove index reference before clearing target MFT/bitmap; dirty marker
    // is durable before all changes and cleared only after durable COMMITTED.
    Ok([p.dirty.disk, disk, p.target.disk, p.bitmap.disk])
}
fn mutate_unlink_leaf(
    v: &Volume,
    p: Placement,
    spec: Spec<'_>,
    r: Route,
    directory: bool,
    blocks: &mut [u8],
) -> Res<()> {
    if blocks.len() != CREATE_BYTES || spec.number < 24 {
        return Err(EINVAL);
    }
    let (dirty, rest) = blocks.split_at_mut(BLOCK);
    let (leaf, rest) = rest.split_at_mut(BLOCK);
    let (target, bitmap) = rest.split_at_mut(BLOCK);
    let rec = block_record(v, p.target, target)?;
    fixup(rec)?;
    let id=if directory {empty_directory_identity(v,rec,spec.seq)?}else{identity(rec,spec.seq)?};
    if id.parent != spec.parent || id.parent_seq != spec.parent_seq {
        return Err(EUCLEAN);
    }
    fixup_indx(leaf)?;
    if u64_at(leaf, 16)? != r.vcn {
        return Err(EUCLEAN);
    }
    remove_indx_decoded(v, spec, leaf, bytes(rec, id.key_at, id.key_len)?, true)?;
    seal_indx(leaf)?;
    if u16_at(rec, 22)? != if directory {3}else{1} {
        return Err(EOPNOTSUPP);
    }
    p16(rec, 22, 0)?;
    p16(rec, 18, 0)?;
    let next = spec.seq.wrapping_add(1);
    p16(rec, 16, if next == 0 || next == 0xffff { 1 } else { next })?;
    seal_usa(rec)?;
    let b = bitmap.get_mut(p.bitmap.inner).ok_or(EIO)?;
    if *b & p.bitmap.mask == 0 {
        return Err(EUCLEAN);
    }
    *b &= !p.bitmap.mask;
    set_dirty_record(v, p.dirty, dirty)
}

// Both source and destination must independently route to the same existing
// leaf in the old snapshot. Do not edit an internal separator, cross-leaf
// rename, split, or rebalance; check fit after removing old entry in scratch.
fn rename_route(
    v: &Volume,
    ctx: *mut c_void,
    table: &[u8],
    e: &Existing,
    number: u64,
    seq: u16,
    dest: &[u8],
    old: Option<Overlay<'_>>,
    scratch: &mut [u8],
    work: &mut [u8],
) -> Res<Route> {
    let (slot, rest) = work.split_at_mut_checked(BLOCK).ok_or(EIO)?;
    let (audit, mask) = rest.split_at_mut_checked(BLOCK).ok_or(EIO)?;
    let source = route(
        v,
        ctx,
        table,
        e.parent,
        e.pseq,
        e.name()?,
        Search::Existing {
            reference: number | ((seq as u64) << 48),
            key: e.key()?,
        },
        old,
        scratch,
        slot,
        audit,
        mask,
    )?;
    let target = route(
        v,
        ctx,
        table,
        e.parent,
        e.pseq,
        dest,
        Search::Insert { fit: false },
        old,
        scratch,
        slot,
        audit,
        mask,
    )?;
    if source.disk != target.disk || source.vcn != target.vcn {
        return Err(EOPNOTSUPP);
    }
    Ok(source)
}
fn existing_route(
    v: &Volume,
    ctx: *mut c_void,
    table: &[u8],
    e: &Existing,
    number: u64,
    seq: u16,
    old: Option<Overlay<'_>>,
    scratch: &mut [u8],
    work: &mut [u8],
) -> Res<Route> {
    let (slot, rest) = work.split_at_mut_checked(BLOCK).ok_or(EIO)?;
    let (audit, mask) = rest.split_at_mut_checked(BLOCK).ok_or(EIO)?;
    route(
        v,
        ctx,
        table,
        e.parent,
        e.pseq,
        e.name()?,
        Search::Existing {
            reference: number | ((seq as u64) << 48),
            key: e.key()?,
        },
        old,
        scratch,
        slot,
        audit,
        mask,
    )
}

#[cfg(not(test))]
pub(crate) fn recover_rename(
    v: &Volume,
    ctx: *mut c_void,
    table: &[u8],
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<[u64; 3]> {
    let h = &j.header;
    let directory=h.kind==journal::KIND_INDEX_DIR_RENAME;
    let p = resize_placement(v, &j.desc, h.offset, h.target_number)?;
    let disk = h.items.get(2).ok_or(EIO)?.target;
    let plan = index_resize_plan(v, &j.desc, p, disk)?;
    let area = work.get_mut(..2 * RESIZE_BYTES + WORK).ok_or(EINVAL)?;
    let (payloads, extra) = area.split_at_mut(2 * RESIZE_BYTES);
    load_namespace_recovery(j, io, &plan, payloads, current)?;
    let (old, new) = payloads.split_at_mut(RESIZE_BYTES);
    let overlay = Some(Overlay { plan: &plan, old });
    let e = existing_kind(v,ctx,h.target_number,h.target_sequence,scratch,overlay,directory)?;
    if e.parent != h.offset || e.pseq as u64 != h.length {
        return Err(EUCLEAN);
    }
    let new_overlay = Some(Overlay {
        plan: &plan,
        old: new,
    });
    let dest = existing_kind(
        v,
        ctx,
        h.target_number,
        h.target_sequence,
        scratch,
        new_overlay,
        directory,
    )?;
    if dest.parent != e.parent || dest.pseq != e.pseq {
        return Err(EUCLEAN);
    }
    let rec = old_record(v, ctx, h.target_number, scratch, new_overlay)?;
    let id=if directory {identity_common(rec,h.target_sequence,true,false)?}else{identity(rec,h.target_sequence)?};
    let time = u64_at(rec, id.si_at.checked_add(16).ok_or(OVERFLOW)?)?;
    let r = rename_route(
        v,
        ctx,
        table,
        &e,
        h.target_number,
        h.target_sequence,
        dest.name()?,
        overlay,
        scratch,
        extra,
    )?;
    if r.disk != disk {
        return Err(EUCLEAN);
    }
    let bm = mft_bitmap(v, ctx, scratch)?;
    prove_ownership(v, ctx, &bm, e.parent, &plan, 2, None, scratch, overlay)?;
    mutate_rename_leaf(
        v,
        table,
        p,
        Spec {
            parent: e.parent,
            parent_seq: e.pseq,
            number: h.target_number,
            seq: h.target_sequence,
            name: dest.name()?,
            time,
        },
        r,
        directory,
        old,
    )?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok(plan)
}

#[cfg(not(test))]
pub(crate) fn recover_unlink(
    v: &Volume,
    ctx: *mut c_void,
    table: &[u8],
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<[u64; 4]> {
    let h = &j.header;
    let directory=h.kind==journal::KIND_INDEX_RMDIR;
    let bm = mft_bitmap(v, ctx, scratch)?;
    let p = placement(v, &j.desc, &bm, h.offset, h.target_number)?;
    let disk = h.items.get(1).ok_or(EIO)?.target;
    let plan = index_unlink_plan(v, &j.desc, p, disk)?;
    let area = work.get_mut(..2 * CREATE_BYTES + WORK).ok_or(EINVAL)?;
    let (payloads, extra) = area.split_at_mut(2 * CREATE_BYTES);
    load_namespace_recovery(j, io, &plan, payloads, current)?;
    let (old, new) = payloads.split_at_mut(CREATE_BYTES);
    let overlay = Some(Overlay { plan: &plan, old });
    let e=existing_kind(v,ctx,h.target_number,h.target_sequence,scratch,overlay,directory)?;
    if e.parent != h.offset || e.pseq as u64 != h.length {
        return Err(EUCLEAN);
    }
    let r = existing_route(
        v,
        ctx,
        table,
        &e,
        h.target_number,
        h.target_sequence,
        overlay,
        scratch,
        extra,
    )?;
    if r.disk != disk {
        return Err(EUCLEAN);
    }
    prove_ownership(v, ctx, &bm, e.parent, &plan, 1, Some(3), scratch, overlay)?;
    mutate_unlink_leaf(
        v,
        p,
        Spec {
            parent: e.parent,
            parent_seq: e.pseq,
            number: h.target_number,
            seq: h.target_sequence,
            name: &[],
            time: 0,
        },
        r,
        directory,
        old,
    )?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok(plan)
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_index_name_edit(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    table: *const u8,
    parent: u64,
    pseq: u16,
    number: u64,
    seq: u16,
    name: *const u8,
    len: usize,
    time: u64,
    unlink: u8,
    directory: u8,
    blocks: *mut u8,
    scratch: *mut u8,
    work: *mut u8,
    attempted: *mut u8,
) -> i32 {
    if ctx.is_null()
        || table.is_null()
        || blocks.is_null()
        || scratch.is_null()
        || work.is_null()
        || attempted.is_null()
        || unlink > 1 || directory > 1
        || (unlink == 0 && (name.is_null() || len == 0 || len > MAX_NAME))
        || (unlink == 1 && len != 0)
        || number < 24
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
    let t = unsafe { slice::from_raw_parts(table, UPCASE_BYTES) };
    let b = unsafe {
        slice::from_raw_parts_mut(
            blocks,
            if unlink == 1 {
                CREATE_BYTES
            } else {
                RESIZE_BYTES
            },
        )
    };
    let s = unsafe { slice::from_raw_parts_mut(scratch, BLOCK) };
    let w = unsafe { slice::from_raw_parts_mut(work, WORK) };
    let dest = if unlink == 1 {
        &[]
    } else {
        unsafe { slice::from_raw_parts(name, len) }
    };
    let mut exec = || -> Res<()> {
        let e=existing_kind(v,ctx,number,seq,s,None,directory!=0)?;
        if e.parent != parent || e.pseq != pseq {
            return Err(EUCLEAN);
        }
        let spec = Spec {
            parent,
            parent_seq: pseq,
            number,
            seq,
            name: dest,
            time,
        };
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        if unlink == 1 {
            let r = existing_route(v, ctx, t, &e, number, seq, None, s, w)?;
            let bm = mft_bitmap(v, ctx, s)?;
            let p = placement(v, &j.desc, &bm, parent, number)?;
            let plan = index_unlink_plan(v, &j.desc, p, r.disk)?;
            for (disk, dst) in plan.iter().zip(b.chunks_exact_mut(BLOCK)) {
                disk_read(ctx, v.geometry.volume_bytes, *disk, dst)?;
            }
            let overlay = Some(Overlay {
                plan: &plan,
                old: b,
            });
            prove_ownership(v, ctx, &bm, parent, &plan, 1, Some(3), s, overlay)?;
            mutate_unlink_leaf(v,p,spec,r,directory!=0,b)?;
            unsafe {
                attempted.write(1);
            }
            j.transact_namespace(
                &mut io,
                if directory!=0 {journal::KIND_INDEX_RMDIR}else{journal::KIND_INDEX_UNLINK},
                number,
                seq,
                parent,
                pseq,
                0,
                0,
                0,
                &plan,
                b,
                s,
            )
        } else {
            let r = rename_route(v, ctx, t, &e, number, seq, dest, None, s, w)?;
            let p = resize_placement(v, &j.desc, parent, number)?;
            let plan = index_resize_plan(v, &j.desc, p, r.disk)?;
            for (disk, dst) in plan.iter().zip(b.chunks_exact_mut(BLOCK)) {
                disk_read(ctx, v.geometry.volume_bytes, *disk, dst)?;
            }
            let bm = mft_bitmap(v, ctx, s)?;
            let overlay = Some(Overlay {
                plan: &plan,
                old: b,
            });
            prove_ownership(v, ctx, &bm, parent, &plan, 2, None, s, overlay)?;
            mutate_rename_leaf(v,t,p,spec,r,directory!=0,b)?;
            unsafe {
                attempted.write(1);
            }
            j.transact_namespace(
                &mut io,
                if directory!=0 {journal::KIND_INDEX_DIR_RENAME}else{journal::KIND_INDEX_RENAME},
                number,
                seq,
                parent,
                pseq,
                0,
                0,
                0,
                &plan,
                b,
                s,
            )
        }
    };
    match exec() {
        Ok(()) => 0,
        Err(e) => e,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{vec, vec::Vec};
    fn v() -> Volume {
        Volume {
            geometry: Geometry {
                volume_bytes: 64 * 1024 * 1024,
                sector: 512,
                cluster: 4096,
                record_size: 1024,
                mft_offset: 16384,
                serial: 9,
            },
            mft: Runs {
                values: [EMPTY_RUN; MAX_RUNS],
                count: 0,
                covered: 0,
            },
            records: 256,
            mft_listed: false,
            root_listed: false,
            large_boot_index: false,
            bootstrap_mirror: false,
        }
    }
    fn table() -> Vec<u8> {
        let mut a = vec![0; UPCASE_BYTES];
        for (i, b) in a.chunks_exact_mut(2).enumerate() {
            let mut x = i as u16;
            if (97..=122).contains(&x) {
                x -= 32;
            }
            b.copy_from_slice(&x.to_le_bytes());
        }
        a
    }
    fn leaf(v: &Volume, n: usize, long: bool) -> [u8; BLOCK] {
        let mut r = [0; BLOCK];
        put(&mut r, 0, b"INDX").unwrap();
        p16(&mut r, 4, 40).unwrap();
        p16(&mut r, 6, 9).unwrap();
        p64(&mut r, 16, 2).unwrap();
        p16(&mut r, 40, 9).unwrap();
        p32(&mut r, 24, 40).unwrap();
        p32(&mut r, 32, (BLOCK - 24) as u32).unwrap();
        let mut at = 40usize;
        for i in 0..n {
            let name = if long {
                format!("item-{i:03}-abcdefghijklmnopqrstuvw")
            } else {
                format!("item-{i:03}")
            };
            let mut k = [0; MAX_FN];
            let kl = make_filename(&mut k, 40, 3, name.as_bytes(), 13).unwrap();
            let len = align8(16 + kl).unwrap();
            let h = &mut r[24..];
            p64(h, at, (50 + i as u64) | (1u64 << 48)).unwrap();
            p16(h, at + 8, len as u16).unwrap();
            p16(h, at + 10, kl as u16).unwrap();
            put(h, at + 16, &k[..kl]).unwrap();
            at += len;
        }
        let h = &mut r[24..];
        p16(h, at + 8, 16).unwrap();
        p16(h, at + 12, 2).unwrap();
        p32(h, 4, (at + 16) as u32).unwrap();
        seal_indx(&mut r).unwrap();
        assert!(v.records > 50 + n as u64);
        r
    }
    #[test]
    fn stream_pairs_match_existing_checked_runs_and_malformed() {
        let g = v().geometry;
        for input in [
            &[0x11, 2, 4, 0x11, 3, 0xfe, 0x01, 4, 0][..],
            &[0x21, 5, 0xff, 0x00, 0][..],
            &[0x11, 1, 1, 0][..],
        ] {
            let a = Runs::decode(input, g, true).unwrap();
            let mut b = Vec::new();
            let (count, covered) = RunList {
                encoded: input,
                geometry: g,
                sparse: true,
            }
            .each(|i, r| {
                assert_eq!(i, b.len());
                b.push(r);
                Ok(())
            })
            .unwrap();
            assert_eq!(count, a.count);
            assert_eq!(covered, a.covered);
            assert!(a.values.get(..count) == Some(&b));
        }
        for input in [
            &[][..],
            &[0x11, 1][..],
            &[0x11, 0, 1, 0][..],
            &[0x11, 1, 0xff, 0][..],
            &[0x91, 1, 0][..],
            &[0x10, 1, 0][..],
        ] {
            assert!(
                RunList {
                    encoded: input,
                    geometry: g,
                    sparse: true
                }
                .each(|_, _| Ok(()))
                .is_err()
            );
        }
        let mut many = Vec::new();
        for _ in 0..33 {
            many.extend([0x11, 1, 1]);
        }
        many.push(0);
        assert_eq!(
            RunList {
                encoded: &many,
                geometry: g,
                sparse: true
            }
            .each(|_, _| Ok(())),
            Err(EOPNOTSUPP)
        );
        let mut state = 0xcebaf00du32;
        for n in 0..5000 {
            let mut malformed = [0; 130];
            let len = n % malformed.len();
            for b in &mut malformed[..len] {
                state = state.wrapping_mul(1664525).wrapping_add(1013904223);
                *b = (state >> 24) as u8;
            }
            let _ = RunList {
                encoded: &malformed[..len],
                geometry: g,
                sparse: true,
            }
            .each(|_, _| Ok(()));
        }
    }
    #[test]
    fn index_insert_crosses_usa_and_preserves_exact_order() {
        let v = v();
        let t = table();
        let mut node = leaf(&v, 20, false);
        let mut key = [0; MAX_FN];
        let name = b"item-007-extra";
        let n = make_filename(&mut key, 40, 3, name, 55).unwrap();
        let spec = Spec {
            parent: 40,
            parent_seq: 3,
            number: 100,
            seq: 7,
            name,
            time: 55,
        };
        let r = Route {
            depth: 1,
            ancestor_vcn: ROOT,
            ancestor_disk: 0,
            disk: 81920,
            vcn: 2,
            security: 257,
        };
        insert_indx(&v, &t, spec, r, &mut node, &key[..n]).unwrap();
        fixup_indx(&mut node).unwrap();
        let (mut at, used, _, internal) = node_header(&node, false).unwrap();
        assert!(!internal);
        let h = &node[24..];
        let mut names = Vec::new();
        let mut saw = false;
        loop {
            let e = entry(h, at, used, false, 40, 3, v.records).unwrap();
            if e.terminal {
                break;
            }
            if e.reference == 100 | (7u64 << 48) {
                assert_eq!(e.key, &key[..n]);
                saw = true;
            }
            names.push(e.name.to_vec());
            at += e.len;
        }
        assert!(saw);
        assert_eq!(names.len(), 21);
        assert!(
            names
                .windows(2)
                .all(|p| cmp_raw(&t, &p[0], &p[1]) == Ok(core::cmp::Ordering::Less))
        );
    }
    #[test]
    fn index_insert_refuses_full_duplicate_or_bad_usa() {
        let v = v();
        let t = table();
        let r = Route {
            depth: 1,
            ancestor_vcn: ROOT,
            ancestor_disk: 0,
            disk: 81920,
            vcn: 2,
            security: 257,
        };
        let name = b"item-025-abcdefghijklmnopqrstuvz";
        let mut key = [0; MAX_FN];
        let n = make_filename(&mut key, 40, 3, name, 55).unwrap();
        let spec = Spec {
            parent: 40,
            parent_seq: 3,
            number: 100,
            seq: 7,
            name,
            time: 55,
        };
        let mut full = leaf(&v, 26, true);
        assert_eq!(
            insert_indx(&v, &t, spec, r, &mut full, &key[..n]),
            Err(ENOSPC)
        );
        let mut node = leaf(&v, 20, false);
        node[510] ^= 1;
        assert!(insert_indx(&v, &t, spec, r, &mut node, &key[..n]).is_err());
        let mut node = leaf(&v, 20, false);
        let name = b"ITEM-007";
        let n = make_filename(&mut key, 40, 3, name, 55).unwrap();
        assert_eq!(
            insert_indx(&v, &t, Spec { name, ..spec }, r, &mut node, &key[..n]),
            Err(EEXIST)
        );
    }
    #[test]
    fn refuse_last_leaf_key_unlink_and_keep_same_leaf_sorted_rename() {
        let v = v();
        let t = table();
        let mut node = leaf(&v, 1, false);
        fixup_indx(&mut node).unwrap();
        let mut key = [0; MAX_FN];
        let n = make_filename(&mut key, 40, 3, b"item-000", 13).unwrap();
        let spec = Spec {
            parent: 40,
            parent_seq: 3,
            number: 50,
            seq: 1,
            name: b"item-000",
            time: 13,
        };
        let before = node;
        assert_eq!(
            remove_indx_decoded(&v, spec, &mut node, &key[..n], true),
            Err(EOPNOTSUPP)
        );
        assert_eq!(node, before);
        let mut node = leaf(&v, 20, false);
        fixup_indx(&mut node).unwrap();
        let n = make_filename(&mut key, 40, 3, b"item-007", 13).unwrap();
        let spec = Spec {
            number: 57,
            name: b"item-007-extra",
            ..spec
        };
        remove_indx_decoded(&v, spec, &mut node, &key[..n], false).unwrap();
        let n = make_filename(&mut key, 40, 3, spec.name, 55).unwrap();
        insert_indx_decoded(&v, &t, spec, &mut node, &key[..n]).unwrap();
        seal_indx(&mut node).unwrap();
        fixup_indx(&mut node).unwrap();
        let (mut at, used, _, internal) = node_header(&node, false).unwrap();
        assert!(!internal);
        let h = &node[24..];
        let mut names = Vec::new();
        loop {
            let e = entry(h, at, used, false, 40, 3, v.records).unwrap();
            if e.terminal {
                break;
            }
            names.push(e.name.to_vec());
            at += e.len;
        }
        assert_eq!(names.len(), 20);
        assert!(
            names
                .windows(2)
                .all(|p| cmp_raw(&t, &p[0], &p[1]) == Ok(core::cmp::Ordering::Less))
        );
        assert!(!names.contains(&b"item-007".iter().flat_map(|b| [*b, 0]).collect()));
    }
}
