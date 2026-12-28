// SPDX-License-Identifier: GPL-2.0-only
// This proof is never persisted. Use only while allocation geometry cannot
// change for the lifetime of an exclusively mounted fixed-layout v4 volume.
#[repr(C)]
#[derive(Clone, Copy)]
struct PhysicalInterval {
    start: u64,
    end: u64, // exclusive
}

fn all_disjoint(intervals: &mut [PhysicalInterval]) -> bool {
    intervals.sort_unstable_by_key(|r| r.start);
    intervals.iter().all(|r| r.start < r.end)
        && intervals.windows(2).all(|pair| pair[0].end <= pair[1].start)
}

// All streams, including named streams, metadata and active extension FILEs.
// A valid volume may contain layouts outside this sufficient proof. On those
// volumes the caller keeps the original per-target admission algorithm.
fn certify_immutable_layout(
    v: &Volume, ctx: *mut c_void, scratch: &mut [u8], extents: &mut [PhysicalInterval],
) -> Res<()> {
    let mut count = 0usize;
    for n in 0..v.records {
        let rec = match v.raw_record(ctx, n, scratch) {
            Ok(rec) => rec,
            Err(ENOENT) => continue,
            Err(e) => return Err(e),
        };
        visit(rec, |a| {
            if a.kind == ATTR_LIST { return Err(EOPNOTSUPP); }
            if a.resident { return Ok(()); }
            let runs = census_runs(a, v.geometry)?;
            for run in runs.all()? {
                if run.disk == SPARSE { continue; }
                let slot = extents.get_mut(count).ok_or(E2BIG)?;
                *slot = PhysicalInterval {
                    start: run.disk,
                    end: run.disk.checked_add(run.bytes).ok_or(OVERFLOW)?,
                };
                count += 1;
            }
            Ok(())
        })?;
    }
    if count == 0 || !all_disjoint(&mut extents[..count]) {
        return Err(EOPNOTSUPP);
    }
    Ok(())
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_certify_fixed_layout(
    ctx: *mut c_void, state: *const c_void, scratch: *mut u8,
    intervals: *mut u64, capacity: usize,
) -> i32 {
    if ctx.is_null() || scratch.is_null() || intervals.is_null() || capacity == 0 || capacity > 8192 {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else { return EINVAL; };
    // SAFETY: C supplies one separate MAX_RECORD workspace and capacity pairs
    // of initialized u64 from kvcalloc; no pointers or intervals are retained.
    let rec = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let work = unsafe { slice::from_raw_parts_mut(intervals.cast::<PhysicalInterval>(), capacity) };
    match certify_immutable_layout(v, ctx, rec, work) {
        Ok(()) => 0,
        Err(e) => e,
    }
}

#[cfg(test)]
mod certificate_tests {
    use super::*;
    fn r(start:u64,end:u64)->PhysicalInterval {PhysicalInterval{start,end}}
    #[test] fn disjoint_half_open() {
        assert!(all_disjoint(&mut [r(30,40),r(10,20),r(20,30)]));
        assert!(!all_disjoint(&mut [r(0,40),r(5,7)]));
        assert!(!all_disjoint(&mut [r(8,10),r(8,9)]));
        assert!(!all_disjoint(&mut [r(1,1)]));
    }
}
