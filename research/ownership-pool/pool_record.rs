// SPDX-License-Identifier: GPL-2.0-only
// In the qualification build this is a child module of the real NTFS parser.
// It returns candidate records in private memory only; it performs no I/O.
// Trusted anchors, file identities & current slot map come from a separate
// allocation census and durable selection, NOT from the proposed changes.
use super::*;
#[path = "pool.rs"]
mod pool;
#[allow(unused_imports)]
pub(super) use pool::Error as PoolError;
use pool::{Error, Map, K, N};
pub(super) const R: usize = 1024;
type Owned = [u8; R];
#[derive(Clone, Copy)]
struct Pos {
    attr: usize,
    off: usize,
    end: usize,
    used: usize,
}
fn require(b: bool) -> Res<()> {
    if b {
        Ok(())
    } else {
        Err(EUCLEAN)
    }
}
// Validate an already fixed-up actual source or newly generated postimage
// with the production decoder. Compare every VCN, not just interval count.
fn view(
    g: Geometry,
    r: &Owned,
    id: (u64, u16),
    map: &Map,
    base: [u64; 2],
    owner: usize,
) -> Res<Pos> {
    require(
        id.0 >= 16
            && id.1 != 0
            && u64::from(u32_at(r, 44)?) == id.0
            && u16_at(r, 16)? == id.1
            && u16_at(r, 22)? == 1
            && u64_at(r, 32)? == 0
            && u16_at(r, 18)? == 1
            && record_nlink(r)? == 1,
    )?;
    let a = data_attr_observe(r, |a| {
        require(!(a.kind == DATA && a.named) && (a.resident || a.kind == DATA))
    })?
    .ok_or(EIO)?;
    require(
        !a.resident
            && !a.named
            && a.flags == 0
            && u16_at(a.raw, 34)? == 0
            && u64_at(a.raw, 16)? == 0,
    )?;
    let pages = [N, K][owner];
    let len = pages as u64 * g.cluster;
    let (runs, bytes, init) = a.nonresident(g, false)?;
    require(
        bytes == len
            && init == len
            && u64_at(a.raw, 40)? == len
            && u64_at(a.raw, 24)? == pages as u64 - 1,
    )?;
    let mut i = 0usize;
    for run in runs.all()? {
        require(
            run.logical == i as u64 * g.cluster
                && run.disk != SPARSE
                && run.disk % g.cluster == 0
                && run.bytes != 0
                && run.bytes % g.cluster == 0,
        )?;
        let n = usize::try_from(run.bytes / g.cluster).map_err(|_| OVERFLOW)?;
        require(n <= pages - i)?;
        for j in 0..n {
            require(
                map.phys(owner, i + j, base).map_err(|_| EUCLEAN)?
                    == run.disk / g.cluster + j as u64,
            )?;
        }
        i += n;
    }
    require(i == pages)?;
    let attr = (a.raw.as_ptr() as usize)
        .checked_sub(r.as_ptr() as usize)
        .ok_or(EIO)?;
    let end = attr.checked_add(a.raw.len()).ok_or(OVERFLOW)?;
    let off = usize::from(u16_at(a.raw, 32)?);
    let used = u32_at(r, 24)? as usize;
    require(
        u32_at(r, 28)? as usize == R
            && used <= R
            && end <= used
            && (4..=8).contains(&(used - end))
            && off >= 64
            && off < a.raw.len()
            && u32_at(r, end)? == END_ATTR,
    )?;
    Ok(Pos {
        attr,
        off,
        end,
        used,
    })
}
// Only an otherwise-valid new map that doesn't fit may select the independent
// fixed-WAL admission path. A stale/unsupported/unreadable baseline is Invalid.
pub(super) fn plan(
    g: Geometry,
    ids: [(u64, u16); 2],
    base: [u64; 2],
    slots: [u16; K],
    changed: &[u16],
    raw: &[Owned; 2],
    out: &mut [Owned; 2],
    enc: &mut Owned,
) -> Result<[u16; K], Error> {
    if g.sector != 512 || g.cluster != 4096 || g.record_size != R || ids[0].0 == ids[1].0 {
        return Err(Error::Invalid);
    }
    for (i, n) in [N, K].into_iter().enumerate() {
        if base[i]
            .checked_add(n as u64)
            .is_none_or(|v| v > g.volume_bytes / g.cluster)
        {
            return Err(Error::Invalid);
        }
    }
    let now = Map::new(slots)?;
    out.copy_from_slice(raw);
    let mut pos = [Pos {
        attr: 0,
        off: 0,
        end: 0,
        used: 0,
    }; 2];
    for i in 0..2 {
        fixup(&mut out[i]).map_err(|_| Error::Invalid)?;
        pos[i] = view(g, &out[i], ids[i], &now, base, i).map_err(|_| Error::Invalid)?;
    }
    let next = now.candidate(changed)?;
    for (i, r) in out.iter_mut().enumerate() {
        let Pos {
            attr,
            off,
            end,
            used,
        } = pos[i];
        let (n, _) = next.encode(i, base, enc, MAX_RUNS)?;
        let alen = (off + n + 7) & !7;
        let newend = attr + alen;
        let newused = newend + (used - end);
        if newused > R || (newused > used && r[used..newused].iter().any(|b| *b != 0)) {
            return Err(Error::Capacity);
        }
        r.copy_within(end..used, newend);
        r[attr + off..newend].fill(0);
        r[attr + off..attr + off + n].copy_from_slice(&enc[..n]);
        if newused < used {
            r[newused..used].fill(0);
        }
        r[attr + 4..attr + 8].copy_from_slice(&(alen as u32).to_le_bytes());
        r[24..28].copy_from_slice(&(newused as u32).to_le_bytes());
        view(g, r, ids[i], &next, base, i).map_err(|_| Error::Invalid)?;
        seal_usa(r).map_err(|_| Error::Invalid)?;
    }
    Ok(next.slots)
}
