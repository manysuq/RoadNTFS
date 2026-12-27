// SPDX-License-Identifier: GPL-2.0-only
// Disposable read-only guest probe. No I/O except reading the two native MFT
// records at addresses resolved from this live mount's own MFT runlist.
use super::*;
include!("pool_fixture.rs");
#[repr(C)]
struct Work {
    raw: [[u8; 1024]; 2],
    next: [[u8; 1024]; 2],
    enc: [u8; 1024],
}
const _: () = assert!(core::mem::size_of::<Work>() == 5120);
fn readcheck(ctx: *mut c_void, v: &Volume, w: &mut Work) -> Res<()> {
    for i in 0..2 {
        let at = mft_block(v, IDS[i].0)?;
        let pos = at.disk.checked_add(at.inner as u64).ok_or(OVERFLOW)?;
        disk_read(ctx, v.geometry.volume_bytes, pos, &mut w.raw[i])?;
    }
    let next = pool_record::plan(
        v.geometry,
        IDS,
        BASE,
        SLOTS,
        &EDITS,
        &w.raw,
        &mut w.next,
        &mut w.enc,
    )
    .map_err(|_| EUCLEAN)?;
    if next != EXPECT_SLOTS
        || w.next[0].as_slice() != include_bytes!("pool_post_0.bin")
        || w.next[1].as_slice() != include_bytes!("pool_post_1.bin")
    {
        return Err(EUCLEAN);
    }
    if pool_record::plan(
        v.geometry,
        IDS,
        BASE,
        SLOTS,
        &LARGE,
        &w.raw,
        &mut w.next,
        &mut w.enc,
    ) != Err(pool_record::PoolError::Capacity)
    {
        return Err(EIO);
    }
    Ok(())
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_pool_readonly_probe(
    ctx: *mut c_void,
    state: *const c_void,
    work: *mut u8,
    len: usize,
) -> i32 {
    if ctx.is_null()
        || state.is_null()
        || !state.cast::<Volume>().is_aligned()
        || work.is_null()
        || len != 5120
    {
        return EINVAL;
    }
    // SAFETY: private mount callback passes its own validated Volume and a
    // fresh, exclusive, zero-initialized scratch allocation; neither escapes.
    let v = unsafe { &*state.cast::<Volume>() };
    let w = unsafe { &mut *work.cast::<Work>() };
    match readcheck(ctx, v, w) {
        Ok(()) => 0,
        Err(e) => e,
    }
}
