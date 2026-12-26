//! Bounded off-thread checkpoint wrapper for the standalone synthetic WAL.
//! All commit, read, and checkpoint I/O still serialize on one mutex. The
//! worker shifts home persistence out of individual acknowledgements;
//! it does not claim parallel I/O or native NTFS integration.
use crate::{BLOCK, Block, Device, Error, Image, Layout, Result, Transaction, Wal};
use std::sync::{Arc, Condvar, Mutex, MutexGuard};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

#[derive(Clone, Copy, Debug)]
pub struct Policy {
    pub batch: usize,
    /// Best effort scheduling bound for low traffic, not a real-time deadline.
    pub max_delay: Duration,
}
#[derive(Clone, Copy, Debug, Default)]
pub struct Stats {
    pub committed: u64,
    pub retired: u64,
    pub pending: usize,
    pub max_pending: usize,
    pub checkpoints: u64,
    pub admission_waits: u64,
    pub failure: Option<Error>,
}
struct State<D: Device> {
    wal: Option<Wal<D>>,
    closing: bool,
    failure: Option<Error>,
    force_target: u64,
    since: Option<Instant>,
    checkpoints: u64,
    waits: u64,
    max_pending: usize,
}
impl<D: Device> State<D> {
    fn wal(&self) -> &Wal<D> {
        self.wal
            .as_ref()
            .expect("worker state retains WAL until join")
    }
    fn wal_mut(&mut self) -> &mut Wal<D> {
        self.wal
            .as_mut()
            .expect("worker state retains WAL until join")
    }
    fn stats(&self) -> Stats {
        Stats {
            committed: self.wal().committed(),
            retired: self.wal().retired(),
            pending: self.wal().pending(),
            max_pending: self.max_pending,
            checkpoints: self.checkpoints,
            admission_waits: self.waits,
            failure: self.failure,
        }
    }
    fn check(&self) -> Result<()> {
        if let Some(e) = self.failure {
            return Err(e);
        }
        if self.closing || self.wal().latched() {
            return Err(Error::Latched);
        }
        Ok(())
    }
}
struct Shared<D: Device> {
    state: Mutex<State<D>>,
    wake: Condvar,
    policy: Policy,
    capacity: usize,
    layout: Layout,
}
/// Normal checkpoint worker errors are surfaced to every later operation.
/// The device remains recoverable even after an already acknowledged commit.
pub struct Stopped<D> {
    pub device: D,
    pub status: Result<()>,
    pub stats: Stats,
}
pub struct AsyncWal<D: Device + Send + 'static> {
    shared: Arc<Shared<D>>,
    worker: Option<JoinHandle<()>>,
}
fn run_worker<D: Device + Send + 'static>(shared: Arc<Shared<D>>) {
    let Ok(mut state) = shared.state.lock() else {
        return;
    };
    loop {
        if state.failure.is_some() {
            shared.wake.notify_all();
            return;
        }
        let pending = state.wal().pending();
        if pending == 0 {
            if state.closing {
                shared.wake.notify_all();
                return;
            }
            let Ok(next) = shared.wake.wait(state) else {
                return;
            };
            state = next;
            continue;
        }
        // since installed when first pending commit becomes visible.
        let elapsed = state
            .since
            .map_or(shared.policy.max_delay, |at| at.elapsed());
        let force = state.closing
            || state.force_target > state.wal().retired()
            || pending >= shared.policy.batch
            || elapsed >= shared.policy.max_delay;
        if !force {
            let time = shared.policy.max_delay.saturating_sub(elapsed);
            let Ok((next, _)) = shared.wake.wait_timeout(state, time) else {
                return;
            };
            state = next;
            continue;
        }
        match state.wal_mut().checkpoint_all() {
            Ok(()) => {
                state.checkpoints = state.checkpoints.saturating_add(1);
                state.since = None;
                shared.wake.notify_all();
            }
            Err(e) => {
                // Never discard/retry an ambiguous durable operation.
                // Keep all acknowledged records reachable on persistent log.
                state.failure = Some(e);
                shared.wake.notify_all();
                return;
            }
        }
    }
}
impl<D: Device + Send + 'static> AsyncWal<D> {
    /// Mount analogue: callers must explicitly recover/checkpoint any pending
    /// previous committed prefix before starting fresh worker service.
    pub fn start(wal: Wal<D>, policy: Policy) -> Result<Self> {
        let layout = wal.layout;
        let capacity = layout.capacity();
        if wal.pending() != 0
            || wal.latched()
            || policy.batch == 0
            || policy.batch > capacity
            || policy.max_delay.is_zero()
            || policy.max_delay > Duration::from_secs(60)
        {
            return Err(Error::Invalid);
        }
        let shared = Arc::new(Shared {
            state: Mutex::new(State {
                wal: Some(wal),
                closing: false,
                failure: None,
                force_target: 0,
                since: None,
                checkpoints: 0,
                waits: 0,
                max_pending: 0,
            }),
            wake: Condvar::new(),
            policy,
            capacity,
            layout,
        });
        let copy = Arc::clone(&shared);
        let worker = thread::Builder::new()
            .name("redo-checkpoint".into())
            .spawn(move || run_worker(copy))
            .map_err(|_| Error::Io)?;
        Ok(Self {
            shared,
            worker: Some(worker),
        })
    }
    pub(crate) fn layout(&self) -> Layout {
        self.shared.layout
    }
    fn lock(&self) -> Result<MutexGuard<'_, State<D>>> {
        self.shared.state.lock().map_err(|_| Error::Io)
    }
    /// Stop at bounded admitted WAL capacity. Waiting bodies are caller-owned
    /// (the caller's thread stack/argument); no engine queue of request
    /// buffers. A future kernel caller needs admission *before* copying
    /// potentially unbounded user buffers. Condvar wait releases writer lock
    /// so the worker can retire records even when all slots are occupied.
    fn admit(&self) -> Result<MutexGuard<'_, State<D>>> {
        let mut state = self.lock()?;
        let mut waited = false;
        loop {
            state.check()?;
            if state.wal().pending() < self.shared.capacity {
                return Ok(state);
            }
            if !waited {
                state.waits = state.waits.saturating_add(1);
                waited = true;
            }
            self.shared.wake.notify_all();
            state = self.shared.wake.wait(state).map_err(|_| Error::Io)?;
        }
    }
    fn commit_locked(&self, mut state: MutexGuard<'_, State<D>>, tx: Transaction) -> Result<u64> {
        let empty = state.wal().pending() == 0;
        match state.wal_mut().commit(tx) {
            Ok(seq) => {
                if empty {
                    state.since = Some(Instant::now());
                }
                state.max_pending = state.max_pending.max(state.wal().pending());
                self.shared.wake.notify_all();
                // Both commit flushes already completed. Do not wait for
                // home checkpoint here; return only this acknowledged seq.
                Ok(seq)
            }
            Err(e) => {
                if state.wal().latched() {
                    state.failure = Some(e);
                    self.shared.wake.notify_all();
                }
                Err(e)
            }
        }
    }
    /// Complete postimage overwrite. Concurrent callers supplying full
    /// images intentionally have ordered last-writer-wins semantics.
    pub fn commit(&self, tx: Transaction) -> Result<u64> {
        let state = self.admit()?;
        self.commit_locked(state, tx)
    }
    /// One-block convenience guard, retaining the same strict atomicity.
    pub fn commit_patch(
        &self,
        owner: u64,
        owner_sequence: u64,
        home: u64,
        offset: usize,
        bytes: &[u8],
    ) -> Result<u64> {
        if offset
            .checked_add(bytes.len())
            .is_none_or(|end| end > BLOCK)
        {
            return Err(Error::Invalid);
        }
        self.commit_span(owner, owner_sequence, &[home], offset, bytes)
    }
    /// Atomic ordinary byte span over an ordered synthetic home plan.
    /// The caller must independently prove this plan corresponds to its
    /// logical file range; no actual NTFS mapping/ownership checks here.
    /// All edge RMW and the single commit occur under the *same* admitted
    /// writer lock; fully overwritten blocks do not require a raw read.
    /// Refuse oversized/non-exact plans, never split into multiple commits.
    pub fn commit_span(
        &self,
        owner: u64,
        owner_sequence: u64,
        plan: &[u64],
        first_offset: usize,
        bytes: &[u8],
    ) -> Result<u64> {
        if owner == 0 || owner_sequence == 0 || bytes.is_empty() || first_offset >= BLOCK {
            return Err(Error::Invalid);
        }
        let span = first_offset
            .checked_add(bytes.len())
            .ok_or(Error::Invalid)?;
        if span.div_ceil(BLOCK) != plan.len() {
            return Err(Error::Invalid);
        }
        let mut state = self.admit()?;
        let layout = state.wal().layout;
        if plan.is_empty() || plan.len() > layout.max_images() {
            return Err(Error::Invalid);
        }
        // Validate every planned home before any edge RMW or transaction.
        for (i, &home) in plan.iter().enumerate() {
            layout.home(home)?;
            if plan[..i].contains(&home) {
                return Err(Error::Invalid);
            }
        }
        let mut cursor = 0usize;
        let mut images = Vec::with_capacity(plan.len());
        for (i, &home) in plan.iter().enumerate() {
            let at = if i == 0 { first_offset } else { 0 };
            let n = (bytes.len() - cursor).min(BLOCK - at);
            let mut data = Box::new([0; BLOCK]);
            if at != 0 || n != BLOCK {
                state.wal_mut().read_visible(home, &mut data)?;
            }
            data[at..at + n].copy_from_slice(&bytes[cursor..cursor + n]);
            cursor += n;
            images.push(Image { home, data });
        }
        debug_assert_eq!(cursor, bytes.len());
        self.commit_locked(
            state,
            Transaction {
                owner,
                owner_sequence,
                images,
            },
        )
    }
    pub fn read_visible(&self, home: u64, out: &mut Block) -> Result<()> {
        let mut state = self.lock()?;
        state.check()?;
        state.wal_mut().read_visible(home, out)
    }
    /// Synthetic durability fence: every prior acknowledged commit is
    /// already flushed. This is NOT a VFS fsync implementation, and does
    /// not imply clean native handoff. Reports subsequent checkpoint errors.
    pub fn sync_ack(&self) -> Result<u64> {
        let state = self.lock()?;
        state.check()?;
        Ok(state.wal().committed())
    }
    /// Durable home drain for all commits preceding this call's lock.
    /// Later commits may also be included, but cannot move target backward.
    pub fn drain(&self) -> Result<u64> {
        let mut state = self.lock()?;
        state.check()?;
        let target = state.wal().committed();
        state.force_target = state.force_target.max(target);
        self.shared.wake.notify_all();
        loop {
            state.check()?;
            if state.wal().retired() >= target {
                return Ok(target);
            }
            state = self.shared.wake.wait(state).map_err(|_| Error::Io)?;
        }
    }
    pub fn stats(&self) -> Result<Stats> {
        Ok(self.lock()?.stats())
    }
    fn stop_worker(&mut self) -> Result<()> {
        if let Some(worker) = self.worker.take() {
            let poisoned = {
                // In the unexpected panic case still signal and join; never
                // drop a live JoinHandle merely because the lock is poisoned.
                let (mut state, poisoned) = match self.shared.state.lock() {
                    Ok(state) => (state, false),
                    Err(poison) => (poison.into_inner(), true),
                };
                state.closing = true;
                self.shared.wake.notify_all();
                poisoned
            };
            let joined = worker.join().map_err(|_| Error::Io);
            if poisoned {
                return Err(Error::Io);
            }
            joined?;
        }
        Ok(())
    }
    /// Explicit shutdown: admission closed before wait; join worker before
    /// returning device, report normal checkpoint/write failures while
    /// preserving device for reopen/replay. No cloneable handles; Rust's
    /// borrowed-call lifetime ensures no caller can outlive finish(self).
    pub fn finish(mut self) -> Result<Stopped<D>> {
        self.stop_worker()?;
        let mut state = self.lock()?;
        let stats = state.stats();
        let status = if let Some(e) = stats.failure {
            Err(e)
        } else if stats.pending != 0 {
            Err(Error::Io)
        } else {
            Ok(())
        };
        let wal = state.wal.take().ok_or(Error::Io)?;
        Ok(Stopped {
            device: wal.into_device(),
            status,
            stats,
        })
    }
}
impl<D: Device + Send + 'static> Drop for AsyncWal<D> {
    fn drop(&mut self) {
        // Only finish reports ordinary errors; Drop cannot return one.
        // On failed checkpoint durable log remains for later replay.
        let _ = self.stop_worker();
    }
}
