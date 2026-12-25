// SPDX-License-Identifier: GPL-2.0-only
//! Dedicated guest-only profiling build, not a production feature.
#[cfg(not(test))]
unsafe extern "C" {
    fn rntfs_profile_tick() -> u64;
    fn rntfs_profile_record(phase: u32, start: u64);
}
pub(crate) struct Guard {
    #[cfg(not(test))]
    phase: u32,
    #[cfg(not(test))]
    start: u64,
}
#[inline]
pub(crate) fn guard(_phase: u32) -> Guard {
    #[cfg(not(test))]
    {
        Guard {
            phase: _phase,
            start: unsafe { rntfs_profile_tick() },
        }
    }
    #[cfg(test)]
    {
        Guard {}
    }
}
impl Drop for Guard {
    #[inline]
    fn drop(&mut self) {
        #[cfg(not(test))]
        unsafe {
            rntfs_profile_record(self.phase, self.start);
        }
    }
}
