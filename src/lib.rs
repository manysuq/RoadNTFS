#![cfg_attr(not(test), no_std)]
#![allow(dead_code)]
#![allow(clippy::manual_is_multiple_of, clippy::too_many_arguments)]
// Standalone shim for the future kernel-shaped persistence core. No devices.
type Res<T> = Result<T, i32>;
const EINVAL: i32 = -22;
const EUCLEAN: i32 = -117;
const EOPNOTSUPP: i32 = -95;
const OVERFLOW: i32 = -75;
const EIO: i32 = -5;
fn u16_at(b: &[u8], o: usize) -> Res<u16> {
    Ok(u16::from_le_bytes(
        b.get(o..o + 2)
            .ok_or(EINVAL)?
            .try_into()
            .map_err(|_| EINVAL)?,
    ))
}
fn u32_at(b: &[u8], o: usize) -> Res<u32> {
    Ok(u32::from_le_bytes(
        b.get(o..o + 4)
            .ok_or(EINVAL)?
            .try_into()
            .map_err(|_| EINVAL)?,
    ))
}
fn u64_at(b: &[u8], o: usize) -> Res<u64> {
    Ok(u64::from_le_bytes(
        b.get(o..o + 8)
            .ok_or(EINVAL)?
            .try_into()
            .map_err(|_| EINVAL)?,
    ))
}
mod journal {
    use super::*;
    pub(crate) const BLOCK: usize = 4096;
    pub(crate) const MAX_BLOCKS: usize = 32;
    const fn table() -> [u32; 256] {
        let mut t = [0; 256];
        let mut i = 0;
        while i < 256 {
            let mut v = i as u32;
            let mut j = 0;
            while j < 8 {
                v = if v & 1 != 0 {
                    (v >> 1) ^ 0x82f63b78
                } else {
                    v >> 1
                };
                j += 1;
            }
            t[i] = v;
            i += 1;
        }
        t
    }
    const T: [u32; 256] = table();
    pub(crate) fn crc32c(s: &[u8]) -> u32 {
        let mut c = !0u32;
        for &b in s {
            c = (c >> 8) ^ T[((c ^ u32::from(b)) & 255) as usize];
        }
        !c
    }
    pub(crate) trait Io {
        fn read(&mut self, off: u64, buf: &mut [u8]) -> Res<()>;
        fn write(&mut self, off: u64, buf: &[u8]) -> Res<()>;
        fn flush(&mut self) -> Res<()>;
        fn write_run(&mut self, off: u64, buf: &[u8]) -> Res<()> {
            if buf.is_empty() || buf.len() % BLOCK != 0 || buf.len() > MAX_BLOCKS * BLOCK {
                return Err(EINVAL);
            }
            for (i, b) in buf.chunks_exact(BLOCK).enumerate() {
                self.write(off.checked_add((i * BLOCK) as u64).ok_or(OVERFLOW)?, b)?;
            }
            Ok(())
        }
        fn write_blocks(&mut self, plan: &[u64], buf: &[u8]) -> Res<()> {
            if plan.is_empty() || plan.len() > MAX_BLOCKS || plan.len() * BLOCK != buf.len() {
                return Err(EINVAL);
            }
            for (&p, b) in plan.iter().zip(buf.chunks_exact(BLOCK)) {
                self.write(p, b)?;
            }
            Ok(())
        }
    }
}
mod arena_redo;
