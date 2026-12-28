// SPDX-License-Identifier: GPL-2.0-only
// Full DATA replacement in an already validated succeeding bank can
// discharge a prior HOME only if both describe the exact same file page.
// The old bank remains selected and immutable until the new selection is
// durable; the new bank already contains that entire postimage.
impl State {
    pub(crate) fn home_elision_policy(&mut self, enable: bool) -> Res<()> {
        self.sel.valid()?;
        if self.sel.active() || self.count != 0 || self.draft_count != 0
            || (enable && !self.pipelined) {
            return Err(EUCLEAN);
        }
        self.elide_home = enable;
        Ok(())
    }

    fn replacement(
        &self, next: usize, old: &Record, i: usize, target: u64,
    ) -> Res<bool> {
        let idx = self.index[next].get(..self.want_pages).ok_or(EUCLEAN)?;
        let Ok(at) = idx.binary_search_by_key(&target, |x| x.target) else {
            return Ok(false);
        };
        let page = idx[at].page;
        let draft = self.records[next].get(..self.want_count).ok_or(EUCLEAN)?;
        let pos = draft.partition_point(|r| r.start <= page);
        let new = draft.get(pos.checked_sub(1).ok_or(EUCLEAN)?).ok_or(EUCLEAN)?;
        let rel = page.checked_sub(new.start).ok_or(EUCLEAN)?;
        if new.plan()?.get(rel) != Some(&target) { return Err(EUCLEAN); }
        let old_logical = plus(old.off, (i * BLOCK) as u64)?;
        let new_logical = plus(new.off, (rel * BLOCK) as u64)?;
        // A disagreement in owner/sequence/logical identity for the same
        // physical address is not proof of replacement.
        if old.owner != new.owner || old.owner_seq != new.owner_seq
            || old_logical != new_logical {
            return Err(EUCLEAN);
        }
        Ok(true)
    }

    // Only called after all proposed DATA, descriptors and SI postimages
    // have completed. Every selected old DATA checksum was validated.
    // It does not publish or flush; caller retains both original barriers.
    fn preceding_home(
        &self, io: &mut impl Io, next: usize, prev: &[u8],
    ) -> Res<u64> {
        let mut skipped = 0u64;
        for r in self.pending()? {
            let plan = r.plan()?;
            let src = r.cache(prev)?;
            if !self.elide_home {
                io.write_blocks(plan,src)?;
                continue;
            }
            // One bounded old member, sorted by logical page. Emit maximal
            // surviving slices without copying data or reordering writes.
            let mut first = 0usize;
            for (i, &target) in plan.iter().enumerate() {
                if !self.replacement(next,r,i,target)? { continue; }
                if first < i {
                    io.write_blocks(&plan[first..i], &src[first*BLOCK..i*BLOCK])?;
                }
                first = i + 1;
                skipped = skipped.checked_add(1).ok_or(OVERFLOW)?;
            }
            if first < plan.len() {
                io.write_blocks(&plan[first..], &src[first*BLOCK..])?;
            }
        }
        Ok(skipped)
    }
}
