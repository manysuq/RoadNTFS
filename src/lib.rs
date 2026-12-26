//! Bounded staged POSIX DATA acceptance model. Pure in-memory logic;
//! no actual NTFS, kernel, device, file or OS access. Strict durable WAL
//! certificates are unchanged, but explicit buffered-mode write return is
//! NOT a persistence fence; only successful fsync/O_DSYNC/clean drain is.
#![no_std]
#![forbid(unsafe_code)]
extern crate alloc;
#[cfg(test)]
extern crate std;

use alloc::{collections::VecDeque, vec::Vec};
use roadntfs_group_redo_design::{
    Block, Error, FileMap, Io, Layout, Mapper, Request, Res, State, B, MAX_GROUP,
};

#[derive(Clone, Debug)]
struct FileSpec {
    owner: u64,
    generation: u64,
    size: u64,
}

/// All geometry derives from ONE checked layout + mapper construction.
/// This removes inconsistent duplicate size/count/generation configuration.
#[derive(Clone)]
pub struct Config {
    layout: Layout,
    mapper: Mapper,
    files: Vec<FileSpec>,
    slots: usize,
    max_images: usize,
    max_stage_records: usize,
    max_stage_bytes: usize,
}
impl Config {
    pub fn new(
        id: u64,
        slots: usize,
        max_images: usize,
        total: u64,
        maps: Vec<FileMap>,
        max_stage_records: usize,
        max_stage_bytes: usize,
    ) -> Res<Self> {
        if !(1..=MAX_GROUP).contains(&max_stage_records)
            || max_stage_bytes < B
            || max_stage_bytes > MAX_GROUP * 32 * B
        {
            return Err(Error::Invalid);
        }
        let layout = Layout::new(id, slots, max_images, total)?;
        let files = maps
            .iter()
            .map(|f| FileSpec {
                owner: f.owner,
                generation: f.generation,
                size: f.len,
            })
            .collect();
        let mapper = Mapper::new(layout, maps)?;
        Ok(Self {
            layout,
            mapper,
            files,
            slots,
            max_images,
            max_stage_records,
            max_stage_bytes,
        })
    }
}
struct Staged {
    seq: u64,
    request: Request,
}

/// A serialized model. Stage admission is bounded by both records and
/// actual Vec capacity; live WAL and checkpoint workspace are separate.
/// Caller-owned request memory before admission is outside the bound.
pub struct Buffered {
    core: State,
    files: Vec<FileSpec>,
    max_images: usize,
    slots: usize,
    max_stage_records: usize,
    max_stage_bytes: usize,
    stage: VecDeque<Staged>,
    stage_bytes: usize,
    accepted: u64,
    durable: u64,
    failed: bool,
    closed: bool,
}
impl Buffered {
    pub fn format<D: Io>(io: &mut D, c: Config) -> Res<Self> {
        let core = State::format(io, c.layout, c.mapper.clone())?;
        Ok(Self::new(core, c))
    }
    pub fn open<D: Io>(io: &mut D, c: Config) -> Res<Self> {
        let core = State::open(io, c.layout, c.mapper.clone())?;
        // A warm reopen after ambiguous marker-flush failure may observe
        // complete but still volatile certificate bytes. Stabilize the
        // whole independently verified pending prefix BEFORE exposing a
        // durable frontier or permitting any subsequent home replay.
        if core.pending_records() != 0 {
            io.flush()?;
        }
        Ok(Self::new(core, c))
    }
    fn new(core: State, c: Config) -> Self {
        let durable = core.committed();
        Self {
            core,
            files: c.files,
            slots: c.slots,
            max_images: c.max_images,
            max_stage_records: c.max_stage_records,
            max_stage_bytes: c.max_stage_bytes,
            stage: VecDeque::new(),
            stage_bytes: 0,
            accepted: durable,
            durable,
            failed: false,
            closed: false,
        }
    }
    fn active(&self) -> Res<()> {
        if self.failed || self.closed || self.core.poisoned() {
            Err(Error::Latched)
        } else {
            Ok(())
        }
    }
    fn file(&self, owner: u64) -> Res<&FileSpec> {
        self.files
            .iter()
            .find(|f| f.owner == owner)
            .ok_or(Error::Invalid)
    }
    fn validate(&self, q: &Request) -> Res<()> {
        let f = self.file(q.owner)?;
        if q.generation != f.generation
            || q.bytes.is_empty()
            || q.bytes.capacity() > self.max_stage_bytes
        {
            return Err(Error::Invalid);
        }
        let end = q
            .offset
            .checked_add(q.bytes.len() as u64)
            .ok_or(Error::Overflow)?;
        if end > f.size {
            return Err(Error::Invalid);
        }
        let images = (end - 1) / B as u64 - q.offset / B as u64 + 1;
        if images > self.max_images as u64 {
            return Err(Error::Invalid);
        }
        Ok(())
    }
    // A real kernel integration must own the fixed-map proof at admission
    // and revalidate it at writeback. Here FileSpecs are derived directly
    // from the same immutable checked Mapper configuration.
    pub fn stage_write<D: Io>(&mut self, io: &mut D, q: Request) -> Res<u64> {
        self.active()?;
        self.validate(&q)?;
        let next = self.accepted.checked_add(1).ok_or(Error::Overflow)?;
        while self.stage.len() >= self.max_stage_records
            || self
                .stage_bytes
                .checked_add(q.bytes.capacity())
                .ok_or(Error::Overflow)?
                > self.max_stage_bytes
        {
            // Backpressure MUST make actual progress or return EIO, never
            // discard older accepted writes nor exceed the memory bound.
            if self.stage.is_empty() {
                return Err(Error::Invalid);
            }
            self.writeback_one(io)?;
        }
        self.stage_bytes += q.bytes.capacity();
        self.stage.push_back(Staged {
            seq: next,
            request: q,
        });
        self.accepted = next;
        Ok(next) // visibility only; this return is NOT a durable ACK
    }
    pub fn sync_write<D: Io>(&mut self, io: &mut D, q: Request) -> Res<u64> {
        let target = self.stage_write(io, q)?;
        self.fence_to(io, target)?;
        Ok(target)
    }
    pub fn read_block<D: Io>(&self, io: &mut D, owner: u64, index: usize) -> Res<Block> {
        self.active()?;
        let f = self.file(owner)?;
        let at = (index as u64)
            .checked_mul(B as u64)
            .ok_or(Error::Overflow)?;
        if at >= f.size {
            return Err(Error::Invalid);
        }
        let end = at.checked_add(B as u64).ok_or(Error::Overflow)?.min(f.size);
        let mut block = self.core.read_block(io, owner, index)?;
        for s in &self.stage {
            let q = &s.request;
            if q.owner != owner {
                continue;
            }
            let qend = q
                .offset
                .checked_add(q.bytes.len() as u64)
                .ok_or(Error::Overflow)?;
            let lo = at.max(q.offset);
            let hi = end.min(qend);
            if lo < hi {
                block[(lo - at) as usize..(hi - at) as usize]
                    .copy_from_slice(&q.bytes[(lo - q.offset) as usize..(hi - q.offset) as usize]);
            }
        }
        // EOF slack is not returned by the real read; retain raw slack in
        // the core WAL postimage. This helper returns zero slack only.
        block[(end - at) as usize..].fill(0);
        Ok(block)
    }
    fn checkpoint_one<D: Io>(&mut self, io: &mut D) -> Res<()> {
        if self.core.pending_groups() == 0 {
            return Err(Error::Full);
        }
        let snap = self.core.capture(1)?;
        let applied = self.core.apply(io, snap)?;
        self.core.retire(io, applied)?;
        Ok(())
    }
    fn writeback_inner<D: Io>(&mut self, io: &mut D) -> Res<usize> {
        if self.stage.is_empty() {
            return Ok(0);
        }
        // Choose actual pending contiguous admission prefix; NEVER bypass
        // a conflicting earlier write. One group marker covers all members.
        // Old committed groups may drain to create space; new stage bytes
        // remain visible and owned until successful marker completion.
        let count = self.stage.len().min(MAX_GROUP).min(self.slots);
        while self.slots.saturating_sub(self.core.pending_records()) < count {
            self.checkpoint_one(io)?;
        }
        let mut reqs = Vec::with_capacity(count);
        for s in self.stage.iter().take(count) {
            let q = &s.request;
            reqs.push(Request {
                owner: q.owner,
                generation: q.generation,
                offset: q.offset,
                bytes: q.bytes.clone(),
            });
        }
        // This temporary duplicates at most one bounded prefix. Production
        // can pass borrowed checked descriptors instead; not a zero-copy claim.
        let (first, last) = self.core.append_group(io, &reqs)?;
        if first != self.durable.checked_add(1).ok_or(Error::Overflow)?
            || last != self.stage[count - 1].seq
            || first != self.stage[0].seq
        {
            return Err(Error::Corrupt);
        }
        for _ in 0..count {
            let s = self.stage.pop_front().ok_or(Error::Corrupt)?;
            self.stage_bytes = self
                .stage_bytes
                .checked_sub(s.request.bytes.capacity())
                .ok_or(Error::Corrupt)?;
        }
        self.durable = last;
        Ok(count)
    }
    pub fn writeback_one<D: Io>(&mut self, io: &mut D) -> Res<usize> {
        self.active()?;
        // Preserve the actual error for the first observing operation;
        // every later fence fails closed. Ambiguous committed whole group
        // is discovered by recovery, never split retried here.
        match self.writeback_inner(io) {
            Ok(n) => Ok(n),
            Err(e) => {
                self.failed = true;
                Err(e)
            }
        }
    }
    fn fence_to<D: Io>(&mut self, io: &mut D, target: u64) -> Res<()> {
        self.active()?;
        if target > self.accepted {
            return Err(Error::Invalid);
        }
        while self.durable < target {
            if self.writeback_one(io)? == 0 {
                self.failed = true;
                return Err(Error::Corrupt);
            }
        }
        Ok(())
    }
    pub fn fsync<D: Io>(&mut self, io: &mut D, owner: u64) -> Res<u64> {
        self.active()?;
        self.file(owner)?;
        // Conservative initial design: fence GLOBAL admission prefix;
        // equivalent or stronger than per-inode fsync, possibly slower.
        // Capture at entry under serializer, no wait on future operations.
        let target = self.accepted;
        self.fence_to(io, target)?;
        Ok(target)
    }
    pub fn syncfs<D: Io>(&mut self, io: &mut D) -> Res<u64> {
        self.active()?;
        let target = self.accepted;
        self.fence_to(io, target)?;
        Ok(target)
    }
    pub fn checkpoint_committed<D: Io>(&mut self, io: &mut D) -> Res<()> {
        self.active()?;
        // Checkpoint ONLY already durable WAL prefix. Stage is still
        // volatile and must never leak to raw home.
        let result = (|| {
            if self.core.pending_groups() != 0 {
                let s = self.core.capture(self.core.pending_groups())?;
                let a = self.core.apply(io, s)?;
                self.core.retire(io, a)?;
            }
            Ok(())
        })();
        if result.is_err() {
            self.failed = true;
        }
        result
    }
    pub fn close_clean<D: Io>(&mut self, io: &mut D) -> Res<()> {
        self.active()?;
        let target = self.accepted;
        self.fence_to(io, target)?;
        self.checkpoint_committed(io)?;
        if self.durable != target || self.core.retired() != target || !self.stage.is_empty() {
            self.failed = true;
            return Err(Error::Corrupt);
        }
        self.closed = true;
        Ok(())
    }
    pub fn accepted(&self) -> u64 {
        self.accepted
    }
    pub fn durable(&self) -> u64 {
        self.durable
    }
    pub fn retired(&self) -> u64 {
        self.core.retired()
    }
    pub fn stage_records(&self) -> usize {
        self.stage.len()
    }
    pub fn stage_bytes(&self) -> usize {
        self.stage_bytes
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{collections::BTreeMap, println, vec};

    #[derive(Clone, Copy, Debug)]
    enum Cut {
        Before,
        VolatileAfter,
        DurableAfter,
        Torn,
    }
    #[derive(Clone)]
    struct Sim {
        durable: BTreeMap<u64, Block>,
        dirty: BTreeMap<u64, Block>,
        eager: bool,
        step: usize,
        writes: usize,
        flushes: usize,
        fault: Option<(usize, Cut)>,
    }
    impl Sim {
        fn new(eager: bool) -> Self {
            Self {
                durable: BTreeMap::new(),
                dirty: BTreeMap::new(),
                eager,
                step: 0,
                writes: 0,
                flushes: 0,
                fault: None,
            }
        }
        fn next(&mut self) -> Option<Cut> {
            self.step += 1;
            self.fault.and_then(|(n, c)| (self.step == n).then_some(c))
        }
        fn raw(&self, p: u64) -> Block {
            self.durable.get(&p).copied().unwrap_or([0; B])
        }
        fn torn(&mut self, p: u64, b: &Block) {
            let mut old = self.raw(p);
            old[..B / 2].copy_from_slice(&b[..B / 2]);
            self.durable.insert(p, old);
        }
        fn persist(&mut self) {
            self.durable.extend(std::mem::take(&mut self.dirty));
        }
        fn crash(mut self) -> Self {
            self.dirty.clear();
            self.fault = None;
            self.step = 0;
            self
        }
        fn arm(&mut self, n: usize, c: Cut) {
            self.step = 0;
            self.fault = Some((n, c));
        }
        fn reset(&mut self) {
            self.step = 0;
            self.writes = 0;
            self.flushes = 0;
            self.fault = None;
        }
    }
    impl Io for Sim {
        fn read(&mut self, p: u64) -> Res<Block> {
            Ok(self.dirty.get(&p).copied().unwrap_or_else(|| self.raw(p)))
        }
        fn write(&mut self, p: u64, b: &Block) -> Res<()> {
            self.writes += 1;
            match self.next() {
                Some(Cut::Before) => Err(Error::Io),
                Some(Cut::Torn) => {
                    self.torn(p, b);
                    Err(Error::Io)
                }
                Some(Cut::DurableAfter) => {
                    self.durable.insert(p, *b);
                    Err(Error::Io)
                }
                Some(Cut::VolatileAfter) => {
                    self.dirty.insert(p, *b);
                    Err(Error::Io)
                }
                None => {
                    if self.eager {
                        self.durable.insert(p, *b);
                    } else {
                        self.dirty.insert(p, *b);
                    }
                    Ok(())
                }
            }
        }
        fn flush(&mut self) -> Res<()> {
            self.flushes += 1;
            match self.next() {
                Some(Cut::Before) => Err(Error::Io),
                Some(Cut::Torn) => {
                    let mut all = std::mem::take(&mut self.dirty).into_iter();
                    if let Some((p, b)) = all.next() {
                        self.torn(p, &b);
                    }
                    for (p, b) in all.take(2) {
                        self.durable.insert(p, b);
                    }
                    Err(Error::Io)
                }
                Some(Cut::DurableAfter) => {
                    self.persist();
                    Err(Error::Io)
                }
                Some(Cut::VolatileAfter) => {
                    self.persist();
                    Err(Error::Io)
                }
                None => {
                    self.persist();
                    Ok(())
                }
            }
        }
    }

    type Oracle = BTreeMap<u64, Vec<u8>>;
    fn fixture(
        slots: usize,
        stage_records: usize,
        stage_bytes: usize,
        eager: bool,
    ) -> (Config, Sim, Buffered, Oracle, u64) {
        let l = Layout::new(0x44, slots, 4, 1024).unwrap();
        let home = l.home_base().unwrap();
        let maps = vec![
            FileMap {
                owner: 1,
                generation: 11,
                len: (3 * B) as u64,
                blocks: vec![home + 1, home + 7, home + 2],
            },
            FileMap {
                owner: 2,
                generation: 22,
                len: (2 * B - 13) as u64,
                blocks: vec![home + 3, home + 9],
            },
        ];
        let c = Config::new(
            0x44,
            slots,
            4,
            1024,
            maps.clone(),
            stage_records,
            stage_bytes,
        )
        .unwrap();
        let mut io = Sim::new(eager);
        let mut oracle = Oracle::new();
        for f in maps {
            let mut bytes = Vec::new();
            for (i, p) in f.blocks.into_iter().enumerate() {
                let b = [f.owner as u8 * 13 + i as u8; B];
                io.durable.insert(p, b);
                bytes.extend(b);
            }
            oracle.insert(f.owner, bytes);
        }
        let guard = home + 21;
        io.durable.insert(guard, [0xbd; B]);
        let s = Buffered::format(&mut io, c.clone()).unwrap();
        io.reset();
        (c, io, s, oracle, guard)
    }
    fn q(owner: u64, off: usize, len: usize, value: u8) -> Request {
        Request {
            owner,
            generation: owner * 11,
            offset: off as u64,
            bytes: vec![value; len],
        }
    }
    fn apply(o: &mut Oracle, qs: &[Request]) {
        for q in qs {
            let at = q.offset as usize;
            o.get_mut(&q.owner).unwrap()[at..at + q.bytes.len()].copy_from_slice(&q.bytes);
        }
    }
    fn check_visible(s: &Buffered, io: &mut Sim, c: &Config, o: &Oracle, guard: u64) {
        assert_eq!(io.raw(guard), [0xbd; B]);
        for f in &c.files {
            for i in 0..(f.size as usize).div_ceil(B) {
                let mut expected = o[&f.owner][i * B..(i + 1) * B].to_vec();
                if (i + 1) * B > f.size as usize {
                    expected[f.size as usize - i * B..].fill(0);
                }
                assert_eq!(s.read_block(io, f.owner, i).unwrap(), expected[..]);
            }
        }
    }
    fn check_raw(io: &Sim, c: &Config, o: &Oracle, guard: u64) {
        assert_eq!(io.raw(guard), [0xbd; B]);
        for f in &c.files {
            for i in 0..(f.size as usize).div_ceil(B) {
                let p = c.mapper.physical(f.owner, i).unwrap();
                // Native raw slack unchanged, visible API zeroes it.
                assert_eq!(io.raw(p), o[&f.owner][i * B..(i + 1) * B]);
            }
        }
    }
    fn stage(s: &mut Buffered, io: &mut Sim, q: &[Request]) {
        for r in q {
            s.stage_write(io, r.clone()).unwrap();
        }
    }
    fn accepted_batch() -> Vec<Request> {
        vec![
            q(1, B - 11, 49, 71),
            q(2, 2 * B - 37, 24, 83),
            q(1, B + 5, 59, 97),
        ]
    }

    #[test]
    fn unsynced_write_visible_and_can_be_lost_without_any_home_io() {
        let (c, mut io, mut s, old, g) = fixture(8, 8, 8 * B, false);
        let qs = accepted_batch();
        let mut visible = old.clone();
        apply(&mut visible, &qs);
        stage(&mut s, &mut io, &qs);
        assert_eq!(s.accepted(), 3);
        assert_eq!(s.durable(), 0);
        assert_eq!(s.stage_records(), 3);
        assert_eq!((io.writes, io.flushes), (0, 0));
        check_visible(&s, &mut io, &c, &visible, g);
        check_raw(&io, &c, &old, g);
        s.checkpoint_committed(&mut io).unwrap();
        assert_eq!((io.writes, io.flushes), (0, 0)); // volatile stage isn't raw checkpoint
        let mut io = io.crash();
        let r = Buffered::open(&mut io, c.clone()).unwrap();
        assert_eq!((r.accepted(), r.durable()), (0, 0));
        check_visible(&r, &mut io, &c, &old, g);
    }

    #[test]
    fn fsync_commits_entire_preceding_prefix_and_preserves_partial_overlap() {
        let (c, mut io, mut s, old, g) = fixture(8, 8, 8 * B, false);
        let qs = accepted_batch();
        let mut visible = old.clone();
        apply(&mut visible, &qs);
        stage(&mut s, &mut io, &qs);
        assert_eq!(s.fsync(&mut io, 1).unwrap(), 3);
        assert_eq!(
            (s.stage_records(), s.stage_bytes(), s.durable(), s.retired()),
            (0, 0, 3, 0)
        );
        assert_eq!(io.flushes, 2); // one durable group cert
        check_visible(&s, &mut io, &c, &visible, g);
        check_raw(&io, &c, &old, g);
        let mut io = io.crash();
        let mut r = Buffered::open(&mut io, c.clone()).unwrap();
        assert_eq!(r.durable(), 3);
        check_visible(&r, &mut io, &c, &visible, g);
        r.close_clean(&mut io).unwrap();
        check_raw(&io, &c, &visible, g);
        assert_eq!(r.read_block(&mut io, 1, 0), Err(Error::Latched));
    }

    #[test]
    fn warm_reopen_stabilizes_verified_certificate_before_exposing_or_replay() {
        let (c, mut io, mut s, old, g) = fixture(8, 8, 8 * B, false);
        let qs = accepted_batch();
        let mut next = old.clone();
        apply(&mut next, &qs);
        stage(&mut s, &mut io, &qs);
        let mut control = io.clone();
        let mut ref_state = Buffered::open(&mut control, c.clone()).unwrap();
        assert_eq!(control.flushes, 0); // clean open is unchanged
        stage(&mut ref_state, &mut control, &qs);
        ref_state.syncfs(&mut control).unwrap();
        // Final fence failed before persisting a fully visible certificate.
        io.arm(control.step, Cut::Before);
        assert_eq!(s.syncfs(&mut io), Err(Error::Io));
        assert_eq!(io.dirty.len(), 1);
        check_raw(&io, &c, &old, g);
        // Warm reopen observes that complete certificate but its first
        // persistence barrier can fail; then no home mutation/frontier.
        let mut failed = io.clone();
        failed.reset();
        failed.arm(1, Cut::Before);
        assert!(matches!(Buffered::open(&mut failed, c.clone()), Err(Error::Io)));
        assert_eq!((failed.writes, failed.flushes), (0, 1));
        check_raw(&failed, &c, &old, g);
        let mut failed = failed.crash();
        let r = Buffered::open(&mut failed, c.clone()).unwrap();
        assert_eq!(r.durable(), 0);
        check_visible(&r, &mut failed, &c, &old, g);
        // Successful warm guard makes the full pending epoch genuinely
        // durable even if a second power cut occurs before home writes.
        io.reset();
        let r = Buffered::open(&mut io, c.clone()).unwrap();
        assert_eq!((r.durable(), r.retired(), io.writes, io.flushes), (3, 0, 0, 1));
        check_raw(&io, &c, &old, g);
        check_visible(&r, &mut io, &c, &next, g);
        let mut io = io.crash();
        let mut r = Buffered::open(&mut io, c.clone()).unwrap();
        assert_eq!(r.fsync(&mut io, 1).unwrap(), 3);
        r.close_clean(&mut io).unwrap();
        check_raw(&io, &c, &next, g);
    }

    #[test]
    fn bounded_memory_backpressure_flushes_oldest_prefix_not_newest() {
        let (c, mut io, mut s, old, g) = fixture(4, 3, 2 * B, false);
        let qs = vec![q(1, 0, B, 41), q(1, B, B, 51), q(2, 0, B, 61)];
        stage(&mut s, &mut io, &qs);
        assert_eq!(
            (
                s.accepted(),
                s.durable(),
                s.stage_records(),
                s.stage_bytes()
            ),
            (3, 2, 1, B)
        );
        assert_eq!(io.flushes, 2);
        let mut all = old.clone();
        apply(&mut all, &qs);
        check_visible(&s, &mut io, &c, &all, g);
        let mut durable = old.clone();
        apply(&mut durable, &qs[..2]);
        let mut io = io.crash();
        let r = Buffered::open(&mut io, c.clone()).unwrap();
        assert_eq!(r.durable(), 2);
        check_visible(&r, &mut io, &c, &durable, g);
    }

    #[test]
    fn strict_sync_write_fences_earlier_buffered_operations_across_owners() {
        let (c, mut io, mut s, old, g) = fixture(8, 8, 8 * B, false);
        let qs = accepted_batch();
        stage(&mut s, &mut io, &qs[..2]);
        assert_eq!(s.sync_write(&mut io, qs[2].clone()).unwrap(), 3);
        assert_eq!(s.durable(), 3);
        let later = q(2, 0, 19, 17);
        s.stage_write(&mut io, later).unwrap();
        assert_eq!((s.accepted(), s.durable()), (4, 3));
        let mut expected = old.clone();
        apply(&mut expected, &qs);
        let mut io = io.crash();
        let r = Buffered::open(&mut io, c.clone()).unwrap();
        check_visible(&r, &mut io, &c, &expected, g);
    }

    #[test]
    fn invalid_stage_request_never_forces_writeback_or_mutates_queue() {
        let (c, mut io, mut s, old, g) = fixture(2, 1, B, false);
        let valid = q(1, 0, B, 77);
        s.stage_write(&mut io, valid.clone()).unwrap();
        let mut wrong = q(2, 0, 1, 75);
        wrong.generation = 99;
        let mut cap = q(1, 0, 1, 81);
        cap.bytes.reserve(2 * B);
        for bad in [
            wrong,
            cap,
            q(1, 3 * B, 1, 1),
            q(1, 0, 2 * B, 1),
            q(1, 0, 0, 1),
        ] {
            assert_eq!(s.stage_write(&mut io, bad), Err(Error::Invalid));
            assert_eq!(
                (
                    s.accepted(),
                    s.durable(),
                    s.stage_records(),
                    io.flushes,
                    io.writes
                ),
                (1, 0, 1, 0, 0)
            );
        }
        let mut expected = old;
        apply(&mut expected, &[valid]);
        check_visible(&s, &mut io, &c, &expected, g);
    }

    #[test]
    fn cut_every_fence_phase_old_or_whole_epoch_and_preserve_prior_fence() {
        let mut cuts = 0;
        for eager in [false, true] {
            let (c, mut base, mut seed, old, g) = fixture(8, 8, 8 * B, eager);
            let earlier = q(1, 0, 41, 12);
            seed.sync_write(&mut base, earlier.clone()).unwrap();
            let mut prior = old.clone();
            apply(&mut prior, &[earlier]);
            let qs = accepted_batch();
            let mut next = prior.clone();
            apply(&mut next, &qs);
            let mut control = base.clone().crash();
            let mut s = Buffered::open(&mut control, c.clone()).unwrap();
            control.reset();
            stage(&mut s, &mut control, &qs);
            s.fsync(&mut control, 1).unwrap();
            let steps = control.step;
            for step in 1..=steps {
                for cut in [
                    Cut::Before,
                    Cut::VolatileAfter,
                    Cut::DurableAfter,
                    Cut::Torn,
                ] {
                    cuts += 1;
                    let mut io = base.clone().crash();
                    let mut s = Buffered::open(&mut io, c.clone()).unwrap();
                    io.arm(step, cut);
                    stage(&mut s, &mut io, &qs);
                    assert_eq!(s.fsync(&mut io, 1), Err(Error::Io));
                    assert_eq!(s.syncfs(&mut io), Err(Error::Latched));
                    let mut io = io.crash();
                    let mut r = Buffered::open(&mut io, c.clone()).unwrap();
                    let expected = match r.durable() {
                        1 => &prior,
                        4 => &next,
                        k => panic!("partial epoch {k}"),
                    };
                    check_visible(&r, &mut io, &c, expected, g);
                    r.close_clean(&mut io).unwrap();
                    check_raw(&io, &c, expected, g);
                }
            }
        }
        println!("buffered single-fence persistence cuts={cuts}");
    }

    #[test]
    fn multi_epoch_fence_with_ring_pressure_failure_recovers_group_boundary() {
        let mut cuts = 0;
        for eager in [false, true] {
            let (c, mut base, mut seed, old, g) = fixture(2, 8, 8 * B, eager);
            let earlier = q(2, 0, 30, 7);
            seed.sync_write(&mut base, earlier.clone()).unwrap();
            seed.checkpoint_committed(&mut base).unwrap();
            let mut prefix = old;
            apply(&mut prefix, &[earlier]);
            let qs = vec![
                q(1, 0, 25, 11),
                q(2, 7, 30, 22),
                q(1, 17, 60, 33),
                q(1, B, 8, 44),
                q(2, 4, 17, 55),
            ];
            let mut control = base.clone().crash();
            let mut s = Buffered::open(&mut control, c.clone()).unwrap();
            stage(&mut s, &mut control, &qs);
            control.reset();
            s.syncfs(&mut control).unwrap();
            let steps = control.step;
            for step in 1..=steps {
                for cut in [
                    Cut::Before,
                    Cut::VolatileAfter,
                    Cut::DurableAfter,
                    Cut::Torn,
                ] {
                    cuts += 1;
                    let mut io = base.clone().crash();
                    let mut s = Buffered::open(&mut io, c.clone()).unwrap();
                    stage(&mut s, &mut io, &qs);
                    io.arm(step, cut);
                    assert_eq!(s.syncfs(&mut io), Err(Error::Io));
                    let mut io = io.crash();
                    let mut r = Buffered::open(&mut io, c.clone()).unwrap();
                    let count = (r.durable() - 1) as usize;
                    assert!(
                        [0, 2, 4, 5].contains(&count),
                        "partial multi-epoch prefix {count}"
                    );
                    let mut expected = prefix.clone();
                    apply(&mut expected, &qs[..count]);
                    check_visible(&r, &mut io, &c, &expected, g);
                    r.close_clean(&mut io).unwrap();
                    check_raw(&io, &c, &expected, g);
                }
            }
        }
        println!("buffered multi-epoch/group-pressure persistence cuts={cuts}");
    }

    #[test]
    fn post_fence_home_failure_latches_and_recovers_durable_not_volatile_suffix() {
        let (c, mut io, mut s, old, g) = fixture(8, 8, 8 * B, false);
        let qs = accepted_batch();
        stage(&mut s, &mut io, &qs);
        s.syncfs(&mut io).unwrap();
        s.stage_write(&mut io, q(2, 0, 100, 11)).unwrap();
        let mut fenced = old;
        apply(&mut fenced, &qs);
        io.arm(1, Cut::Torn);
        assert_eq!(s.checkpoint_committed(&mut io), Err(Error::Io));
        assert_eq!(s.fsync(&mut io, 2), Err(Error::Latched));
        let mut io = io.crash();
        let mut r = Buffered::open(&mut io, c.clone()).unwrap();
        assert_eq!(r.durable(), 3);
        check_visible(&r, &mut io, &c, &fenced, g);
        r.close_clean(&mut io).unwrap();
        check_raw(&io, &c, &fenced, g);
    }

    #[test]
    fn exact_io_cost_matched_64_requests_and_final_clean_drain() {
        let mut stats = Vec::new();
        for mode in ["strict", "buffered", "buffered_each_fsync"] {
            let (c, mut io, mut s, old, g) = fixture(64, 8, 8 * B, false);
            let mut expected = old;
            for i in 0..64 {
                let owner = 1 + (i % 2) as u64;
                let req = q(owner, (i % 7) * 113, 129, (i + 81) as u8);
                apply(&mut expected, std::slice::from_ref(&req));
                if mode == "strict" {
                    s.sync_write(&mut io, req).unwrap();
                } else {
                    s.stage_write(&mut io, req).unwrap();
                    if mode == "buffered_each_fsync" {
                        s.fsync(&mut io, owner).unwrap();
                    }
                }
            }
            s.syncfs(&mut io).unwrap();
            check_visible(&s, &mut io, &c, &expected, g);
            s.close_clean(&mut io).unwrap();
            check_raw(&io, &c, &expected, g);
            println!("{mode}: writes={} flushes={}", io.writes, io.flushes);
            stats.push((io.writes, io.flushes));
        }
        assert_eq!(stats[0], stats[2]);
        assert_eq!((stats[0].1, stats[1].1), (130, 18));
    }
}
