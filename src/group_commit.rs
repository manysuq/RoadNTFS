//! Optional ordinary group admission over the unchanged redo protocol.
//! Only two already outstanding full postimage writes with identical
//! owner/sequence and disjoint home indexes may share one transaction.
//! No artificial rendezvous delay, no cross-owner or partial-write group.
use crate::async_checkpoint::{AsyncWal, Stats, Stopped};
use crate::{Block, Device, Error, Layout, Result, Transaction};
use std::collections::VecDeque;
use std::sync::{Arc, Condvar, Mutex, MutexGuard};

const QUEUE_LIMIT: usize = 4;
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Ack {
    pub seq: u64,
    pub grouped: bool,
}
#[derive(Clone, Copy, Debug, Default)]
pub struct GroupStats {
    pub admitted: u64,
    pub solo: u64,
    pub pairs_attempted: u64,
    pub pairs_committed: u64,
    pub max_queue: usize,
    pub queued: usize,
    pub busy: bool,
    pub terminal: Option<Error>,
}
struct Completion(Mutex<Option<Result<Ack>>>);
struct Request {
    tx: Transaction,
    done: Arc<Completion>,
}
struct State {
    busy: bool,
    queue: VecDeque<Request>,
    stats: GroupStats,
}
pub struct GroupWal<D: Device + Send + 'static> {
    inner: AsyncWal<D>,
    layout: Layout,
    state: Mutex<State>,
    wake: Condvar,
}
impl<D: Device + Send + 'static> GroupWal<D> {
    pub fn new(inner: AsyncWal<D>) -> Self {
        let layout = inner.layout();
        Self {
            inner,
            layout,
            state: Mutex::new(State {
                busy: false,
                queue: VecDeque::with_capacity(QUEUE_LIMIT),
                stats: GroupStats::default(),
            }),
            wake: Condvar::new(),
        }
    }
    fn lock(&self) -> Result<MutexGuard<'_, State>> {
        self.state.lock().map_err(|_| Error::Io)
    }
    fn compatible(&self, a: &Transaction, b: &Transaction) -> bool {
        a.owner == b.owner
            && a.owner_sequence == b.owner_sequence
            && a.images
                .len()
                .checked_add(b.images.len())
                .is_some_and(|n| n <= self.layout.max_images())
            && !a
                .images
                .iter()
                .any(|a| b.images.iter().any(|b| a.home == b.home))
    }
    /// Individual caller bodies validated before admission. Normalize excess
    /// Vec capacity and reserve enough for at most one combined record before
    /// taking any queue lock. Accepted queue holds <=4 bounded bodies;
    /// active <=2. Caller-owned waiting buffers/threads remain outside this
    /// bound, as in AsyncWal; no artificial gathering timer.
    pub fn commit(&self, mut tx: Transaction) -> Result<Ack> {
        tx.validate(self.layout)?;
        tx.images = tx.images.into_boxed_slice().into_vec();
        tx.images
            .try_reserve_exact(self.layout.max_images() - tx.images.len())
            .map_err(|_| Error::Io)?;
        let mut state = self.lock()?;
        while state.queue.len() >= QUEUE_LIMIT {
            if let Some(e) = state.stats.terminal {
                return Err(e);
            }
            state = self.wake.wait(state).map_err(|_| Error::Io)?;
        }
        if let Some(e) = state.stats.terminal {
            return Err(e);
        }
        state.stats.admitted = state.stats.admitted.saturating_add(1);
        if !state.busy && state.queue.is_empty() {
            state.busy = true;
            state.stats.solo = state.stats.solo.saturating_add(1);
            drop(state);
            // Empty queue / singleton immediate path, no artificial wait.
            return self.execute(tx, None);
        }
        let done = Arc::new(Completion(Mutex::new(None)));
        state.queue.push_back(Request {
            tx,
            done: Arc::clone(&done),
        });
        state.stats.max_queue = state.stats.max_queue.max(state.queue.len());
        self.wake.notify_all();
        loop {
            // Observe own published result BEFORE terminal state: an
            // acknowledged completed group cannot be rewritten to error by a
            // later independent transaction or asynchronous checkpoint error.
            if let Some(result) = *done.0.lock().map_err(|_| Error::Io)? {
                return result;
            }
            if let Some(e) = state.stats.terminal {
                return Err(e);
            }
            let head = state
                .queue
                .front()
                .is_some_and(|r| Arc::ptr_eq(&r.done, &done));
            if !state.busy && head {
                state.busy = true;
                let mut first = state.queue.pop_front().ok_or(Error::Io)?;
                // Strict FIFO: only immediate next request; never skip an
                // incompatible predecessor or wait for future arrivals.
                let peer = if state
                    .queue
                    .front()
                    .is_some_and(|r| self.compatible(&first.tx, &r.tx))
                {
                    let second = state.queue.pop_front().ok_or(Error::Io)?;
                    // Each leader's capacity reserved at pre-admission.
                    // Independent disjoint images combine into one existing
                    // record, never separate commit markers in one flush.
                    first.tx.images.extend(second.tx.images);
                    state.stats.pairs_attempted = state.stats.pairs_attempted.saturating_add(1);
                    Some(second.done)
                } else {
                    state.stats.solo = state.stats.solo.saturating_add(1);
                    None
                };
                self.wake.notify_all();
                drop(state);
                return self.execute(first.tx, peer);
            }
            state = self.wake.wait(state).map_err(|_| Error::Io)?;
        }
    }
    fn execute(&self, tx: Transaction, peer: Option<Arc<Completion>>) -> Result<Ack> {
        let grouped = peer.is_some();
        // Queue lock not held. A combined attempt is never split or retried.
        let result = self.inner.commit(tx).map(|seq| Ack { seq, grouped });
        let mut state = self.lock()?;
        if grouped && result.is_ok() {
            state.stats.pairs_committed = state.stats.pairs_committed.saturating_add(1);
        }
        if let Some(peer) = peer {
            *peer.0.lock().map_err(|_| Error::Io)? = Some(result);
        }
        if let Err(e) = result {
            // All admitted records prevalidated; this is a terminal core
            // commit failure (including exhaustion); wake every waiter.
            // Neither earlier ACK nor successful peer result is revised.
            state.stats.terminal = Some(e);
            for r in state.queue.drain(..) {
                *r.done.0.lock().map_err(|_| Error::Io)? = Some(Err(e));
            }
        }
        state.busy = false;
        self.wake.notify_all();
        result
    }
    pub fn group_stats(&self) -> Result<GroupStats> {
        let state = self.lock()?;
        let mut stats = state.stats;
        stats.queued = state.queue.len();
        stats.busy = state.busy;
        Ok(stats)
    }
    pub fn wal_stats(&self) -> Result<Stats> {
        self.inner.stats()
    }
    pub fn read_visible(&self, home: u64, out: &mut Block) -> Result<()> {
        self.inner.read_visible(home, out)
    }
    /// These fences apply to already committed, acknowledged requests, not
    /// requests still waiting admission/linearization in the group queue.
    pub fn sync_ack(&self) -> Result<u64> {
        self.inner.sync_ack()
    }
    pub fn drain(&self) -> Result<u64> {
        self.inner.drain()
    }
    /// Borrowed callers cannot outlive this consuming finish; no exposed
    /// inner writer which could bypass coordinator FIFO.
    pub fn finish(self) -> Result<Stopped<D>> {
        {
            let state = self.lock()?;
            if state.busy || !state.queue.is_empty() {
                return Err(Error::Io);
            }
        }
        self.inner.finish()
    }
}
