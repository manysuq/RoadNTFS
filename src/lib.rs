//! Independent admission/lifetime model for a *proposed* strict cross-process
//! queue. This is not a kernel implementation or authorization mechanism.
#![forbid(unsafe_code)]
use std::collections::{BTreeMap, BTreeSet, VecDeque};
pub const B: u64 = 4096;
pub const TICKETS: usize = 16;
pub const MEMBERS: usize = 8;
pub const MAX: u64 = 32;
pub type Id = u64;
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Error {
    Denied,
    Limit,
    Range,
    DirectOnly,
    Busy,
    Full,
    Corrupt,
    Latched,
    Io,
    Invalid,
    UnboundAccounting,
}
pub type Res<T> = Result<T, Error>;
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Context {
    pub tgid: Id,
    pub cred_token: Id,
    pub cohort: Id,
    pub user_ns: Id,
    pub root_accounting: bool,
    pub css: Id,
    pub css_generation: Id,
}
#[derive(Clone, Debug)]
pub struct Origin {
    pub context: Context,
    pub rlimit: u64,
    pub live: bool,
    pub writable_files: BTreeSet<Id>,
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Mapping {
    pub generation: Id,
    pub blocks: Vec<u64>,
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Request {
    pub id: Id,
    pub origin: Id,
    pub owner: Id,
    pub generation: Id,
    pub file_cred: Id,
    pub off: u64,
    pub len: u64,
    pub ioprio: u16,
    pub flags: u8,
    pub captured: Vec<u8>,
}
#[derive(Clone, Debug)]
struct Admitted {
    req: Request,
    ctx: Context,
    plan: Vec<u64>,
    start: u64,
    end: u64,
    rounded: u64,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Phase {
    Selected,
    Payload,
    PayloadStable,
    Marker,
    Durable,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ResultState {
    Ack,
    Fallback,
    Failed,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AccountingProof {
    /// A snapshot comparison is NOT enough to promise correct cross-cgroup charging.
    SnapshotOnly,
    /// Abstract proof supplied by environment: all selected original callers
    /// and submitter remain unrestricted root accounting for entire I/O, or
    /// actual I/O explicitly bound to proven equivalent accounting context.
    StableRootBound,
}
#[derive(Default)]
pub struct Queue {
    pub tasks: BTreeMap<Id, Origin>,
    pub mappings: BTreeMap<Id, Mapping>,
    active: BTreeMap<Id, Admitted>,
    ready: VecDeque<Id>,
    selected: Vec<Id>,
    phase: Option<Phase>,
    failed: bool,
    pub outcomes: BTreeMap<Id, ResultState>,
    pub payload_attempts: u64,
    pub marker_attempts: u64,
    pub persistence_edges: u64,
}
fn bounds(off: u64, len: u64) -> Res<(u64, u64, u64)> {
    if len == 0 || len > MAX * B {
        return Err(Error::Range);
    }
    let end = off.checked_add(len).ok_or(Error::Range)?;
    let start = off / B * B;
    let rounded = end.checked_add(B - 1).ok_or(Error::Range)? / B * B;
    if rounded <= start || rounded - start > MAX * B {
        return Err(Error::Range);
    }
    Ok((start, end, rounded))
}
impl Queue {
    fn live(&self) -> Res<()> {
        if self.failed {
            Err(Error::Latched)
        } else {
            Ok(())
        }
    }
    pub fn tickets(&self) -> usize {
        self.active.len()
    }
    pub fn selected(&self) -> &[Id] {
        &self.selected
    }
    pub fn phase(&self) -> Option<Phase> {
        self.phase
    }
    fn map(&self, r: &Request) -> Res<(u64, u64, u64, Vec<u64>)> {
        let (start, end, rounded) = bounds(r.off, r.len)?;
        let m = self.mappings.get(&r.owner).ok_or(Error::Corrupt)?;
        if m.generation != r.generation {
            return Err(Error::Corrupt);
        }
        let plan = m
            .blocks
            .get(
                usize::try_from(start / B).map_err(|_| Error::Range)?
                    ..usize::try_from(rounded / B).map_err(|_| Error::Range)?,
            )
            .ok_or(Error::Range)?;
        if plan.iter().collect::<BTreeSet<_>>().len() != plan.len() {
            return Err(Error::Corrupt);
        }
        Ok((start, end, rounded, plan.to_vec()))
    }
    /// Called only by the original process, after VFS permission/LSM and FD
    /// validation, before FIFO admission. User input is captured in original
    /// context and held until result. No permission is inferred from leader.
    pub fn admit(&mut self, caller: Id, r: Request) -> Res<()> {
        self.live()?;
        if caller != r.origin
            || self.active.contains_key(&r.id)
            || self.outcomes.contains_key(&r.id)
            || r.flags != 1
        {
            return Err(Error::Denied);
        }
        if self.active.len() >= TICKETS {
            return Err(Error::Full);
        }
        let t = self.tasks.get(&caller).ok_or(Error::Denied)?;
        if !t.live || !t.writable_files.contains(&r.owner) {
            return Err(Error::Denied);
        }
        let (start, end, rounded, plan) = self.map(&r)?;
        if end > t.rlimit {
            return Err(Error::Limit);
        }
        if !t.context.root_accounting {
            return Err(Error::DirectOnly);
        }
        if r.captured.len() as u64 != r.len {
            return Err(Error::Range);
        }
        let id = r.id;
        self.active.insert(
            id,
            Admitted {
                req: r,
                ctx: t.context,
                plan,
                start,
                end,
                rounded,
            },
        );
        self.ready.push_back(id);
        Ok(())
    }
    fn cohort(a: &Admitted, b: &Admitted) -> bool {
        a.ctx.root_accounting
            && b.ctx.root_accounting
            && a.ctx.user_ns == b.ctx.user_ns
            && a.ctx.cohort == b.ctx.cohort
            && a.ctx.css == b.ctx.css
            && a.ctx.css_generation == b.ctx.css_generation
            && a.req.file_cred == b.req.file_cred
            && a.req.ioprio == b.req.ioprio
            && a.req.flags == b.req.flags
    }
    fn compatible(a: &Admitted, b: &Admitted) -> bool {
        Self::cohort(a, b)
            && (a.req.owner != b.req.owner || a.rounded <= b.start || b.rounded <= a.start)
            && a.plan.iter().all(|p| !b.plan.contains(p))
    }
    /// FIFO compatible prefix, never skip head. Original leader selected
    /// from live ready requests, not a new unrelated privileged task.
    pub fn select(&mut self, leader: Id) -> Res<usize> {
        self.live()?;
        if self.phase.is_some() {
            return Err(Error::Busy);
        }
        let Some(&id) = self.ready.front() else {
            return Err(Error::Invalid);
        };
        if self.active[&id].req.origin != leader {
            return Err(Error::Denied);
        }
        while self.selected.len() < MEMBERS {
            let Some(&id) = self.ready.front() else {
                break;
            };
            if !self
                .selected
                .iter()
                .all(|p| Self::compatible(&self.active[p], &self.active[&id]))
            {
                break;
            }
            self.ready.pop_front();
            self.selected.push(id);
        }
        if self.selected.is_empty() {
            return Err(Error::Invalid);
        }
        self.phase = Some(Phase::Selected);
        Ok(self.selected.len())
    }
    fn complete_selected(&mut self, result: ResultState) {
        for id in self.selected.drain(..) {
            self.active.remove(&id);
            self.outcomes.insert(id, result);
        }
        self.phase = None;
    }
    fn latch(&mut self) {
        self.failed = true;
        self.complete_selected(ResultState::Failed);
        for id in self.ready.drain(..) {
            self.active.remove(&id);
            self.outcomes.insert(id, ResultState::Failed);
        }
    }
    /// Repeat at each capacity wait and immediately before payload. Read
    /// *each* original live task's own current RLIMIT, even when it differs
    /// from leader. Context change => only original callers may retry.
    pub fn recheck(&mut self, leader: Id, accounting: AccountingProof) -> Res<()> {
        self.live()?;
        if self.phase != Some(Phase::Selected)
            || self.active[&self.selected[0]].req.origin != leader
        {
            return Err(Error::Denied);
        }
        if self.selected.len() > 1 && accounting != AccountingProof::StableRootBound {
            self.complete_selected(ResultState::Fallback);
            return Err(Error::UnboundAccounting);
        }
        let check = (|| {
            let mut all = BTreeSet::new();
            for id in &self.selected {
                let a = &self.active[id];
                let t = self.tasks.get(&a.req.origin).ok_or(Error::Corrupt)?;
                if !t.live {
                    return Err(Error::Corrupt);
                }
                if t.context != a.ctx
                    || !t.context.root_accounting
                    || !t.writable_files.contains(&a.req.owner)
                {
                    return Err(Error::Denied);
                }
                if a.end > t.rlimit {
                    return Err(Error::Limit);
                }
                let (start, end, rounded, plan) = self.map(&a.req)?;
                if (start, end, rounded) != (a.start, a.end, a.rounded)
                    || plan != a.plan
                    || plan.iter().any(|p| !all.insert(*p))
                {
                    return Err(Error::Corrupt);
                }
            }
            Ok(())
        })();
        match check {
            Ok(()) => Ok(()),
            Err(Error::Corrupt | Error::Range) => {
                self.latch();
                Err(Error::Corrupt)
            }
            Err(e) => {
                self.complete_selected(ResultState::Fallback);
                Err(e)
            }
        }
    }
    pub fn begin_payload(&mut self, leader: Id, proof: AccountingProof) -> Res<()> {
        self.recheck(leader, proof)?;
        self.phase = Some(Phase::Payload);
        self.payload_attempts += 1;
        Ok(())
    }
    /// The already-proven strict packed WAL has these durable edges. Here
    /// we model only original-caller completion/admission, not disk format.
    pub fn payload_flush(&mut self) -> Res<()> {
        self.live()?;
        if self.phase != Some(Phase::Payload) {
            return Err(Error::Invalid);
        }
        self.persistence_edges += 1;
        self.phase = Some(Phase::PayloadStable);
        Ok(())
    }
    pub fn marker(&mut self) -> Res<()> {
        self.live()?;
        if self.phase != Some(Phase::PayloadStable) {
            return Err(Error::Invalid);
        }
        self.marker_attempts += 1;
        self.phase = Some(Phase::Marker);
        Ok(())
    }
    pub fn marker_flush(&mut self) -> Res<()> {
        self.live()?;
        if self.phase != Some(Phase::Marker) {
            return Err(Error::Invalid);
        }
        self.persistence_edges += 1;
        self.phase = Some(Phase::Durable);
        Ok(())
    }
    pub fn acknowledge(&mut self) -> Res<()> {
        self.live()?;
        if self.phase != Some(Phase::Durable) {
            return Err(Error::Invalid);
        }
        self.complete_selected(ResultState::Ack);
        Ok(())
    }
    pub fn io_error(&mut self) -> Res<()> {
        if !matches!(
            self.phase,
            Some(Phase::Payload | Phase::PayloadStable | Phase::Marker | Phase::Durable)
        ) {
            return Err(Error::Invalid);
        }
        self.latch();
        Err(Error::Io)
    }
    /// A synchronous origin cannot disappear while queue/leader can access
    /// its stack, file ref, captured data or task signal. Real kernel must
    /// maintain this invariant even for signal/exit requests.
    pub fn exit(&mut self, id: Id) -> Res<()> {
        if self.active.values().any(|a| a.req.origin == id) {
            return Err(Error::Busy);
        }
        self.tasks.get_mut(&id).ok_or(Error::Invalid)?.live = false;
        Ok(())
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    fn ctx(tgid: Id) -> Context {
        Context {
            tgid,
            cred_token: tgid * 10,
            cohort: 1,
            user_ns: 1,
            root_accounting: true,
            css: 1,
            css_generation: 1,
        }
    }
    fn fixture() -> Queue {
        let mut q = Queue::default();
        for i in 1..=24 {
            q.tasks.insert(
                i,
                Origin {
                    context: ctx(i),
                    rlimit: 64 * B,
                    live: true,
                    writable_files: BTreeSet::from([1, 2]),
                },
            );
        }
        q.mappings.insert(
            1,
            Mapping {
                generation: 10,
                blocks: (100..164).collect(),
            },
        );
        q.mappings.insert(
            2,
            Mapping {
                generation: 11,
                blocks: (200..264).collect(),
            },
        );
        q
    }
    fn req(id: Id, origin: Id, owner: Id, off: u64, len: u64) -> Request {
        Request {
            id,
            origin,
            owner,
            generation: owner + 9,
            file_cred: 9,
            off,
            len,
            ioprio: 4,
            flags: 1,
            captured: vec![id as u8; len as usize],
        }
    }
    fn finish(q: &mut Queue) {
        q.payload_flush().unwrap();
        q.marker().unwrap();
        q.marker_flush().unwrap();
        assert_eq!(q.phase(), Some(Phase::Durable));
        q.acknowledge().unwrap();
    }
    #[test]
    fn original_permission_and_limits_not_leader() {
        let mut q = fixture();
        q.tasks.get_mut(&2).unwrap().writable_files.remove(&1);
        assert_eq!(q.admit(1, req(1, 2, 1, B, B)), Err(Error::Denied));
        assert_eq!(q.admit(2, req(1, 2, 1, B, B)), Err(Error::Denied));
        q.tasks.get_mut(&2).unwrap().writable_files.insert(1);
        q.tasks.get_mut(&1).unwrap().rlimit = B;
        q.admit(1, req(1, 1, 1, 0, B)).unwrap();
        q.admit(2, req(2, 2, 1, 4 * B, B)).unwrap();
        assert_eq!(q.select(1), Ok(2));
        q.begin_payload(1, AccountingProof::StableRootBound)
            .unwrap();
        assert_eq!(q.acknowledge(), Err(Error::Invalid));
        finish(&mut q);
        assert_eq!(
            q.outcomes,
            BTreeMap::from([(1, ResultState::Ack), (2, ResultState::Ack)])
        );
        assert_eq!(q.persistence_edges, 2);
    }
    #[test]
    fn live_origin_limit_rechecked_after_capacity_wait() {
        let mut q = fixture();
        q.admit(1, req(1, 1, 1, 0, B)).unwrap();
        q.admit(2, req(2, 2, 1, 4 * B, B)).unwrap();
        q.select(1).unwrap();
        q.recheck(1, AccountingProof::StableRootBound).unwrap();
        q.tasks.get_mut(&2).unwrap().rlimit = 4 * B;
        assert_eq!(
            q.begin_payload(1, AccountingProof::StableRootBound),
            Err(Error::Limit)
        );
        assert_eq!(q.payload_attempts, 0);
        assert_eq!(
            q.outcomes,
            BTreeMap::from([(1, ResultState::Fallback), (2, ResultState::Fallback)])
        );
        assert_eq!(q.admit(2, req(9, 2, 1, 4 * B, B)), Err(Error::Limit));
        q.admit(1, req(10, 1, 1, 0, B)).unwrap();
    }
    #[test]
    fn accounting_snapshot_is_not_authority_and_observed_migration_fallback() {
        let mut q = fixture();
        q.tasks.get_mut(&3).unwrap().context.root_accounting = false;
        assert_eq!(q.admit(3, req(3, 3, 1, 2 * B, B)), Err(Error::DirectOnly));
        q.admit(1, req(1, 1, 1, 0, B)).unwrap();
        q.admit(2, req(2, 2, 1, B, B)).unwrap();
        q.select(1).unwrap();
        assert_eq!(
            q.begin_payload(1, AccountingProof::SnapshotOnly),
            Err(Error::UnboundAccounting)
        );
        assert_eq!(q.payload_attempts, 0);
        let mut q = fixture();
        q.admit(1, req(1, 1, 1, 0, B)).unwrap();
        q.admit(2, req(2, 2, 1, B, B)).unwrap();
        q.select(1).unwrap();
        q.tasks.get_mut(&2).unwrap().context.css_generation += 1;
        assert_eq!(
            q.begin_payload(1, AccountingProof::StableRootBound),
            Err(Error::Denied)
        );
        assert_eq!(q.outcomes[&2], ResultState::Fallback);
    }
    #[test]
    fn rounded_alias_fifo_and_crossowner_independent_ranges() {
        let mut q = fixture();
        q.admit(1, req(1, 1, 1, 10, 5)).unwrap();
        q.admit(2, req(2, 2, 1, 100, 5)).unwrap();
        q.admit(3, req(3, 3, 2, 10, 5)).unwrap();
        assert_eq!(q.select(1), Ok(1));
        q.begin_payload(1, AccountingProof::StableRootBound)
            .unwrap();
        finish(&mut q);
        assert_eq!(q.select(2), Ok(2));
        q.begin_payload(2, AccountingProof::StableRootBound)
            .unwrap();
        finish(&mut q);
        assert_eq!(q.outcomes.len(), 3);
    }
    #[test]
    fn mapping_changed_latches_before_first_payload() {
        let mut q = fixture();
        q.admit(1, req(1, 1, 1, 0, B)).unwrap();
        q.admit(2, req(2, 2, 2, 0, B)).unwrap();
        q.select(1).unwrap();
        q.mappings.get_mut(&2).unwrap().blocks[0] = 100;
        assert_eq!(
            q.begin_payload(1, AccountingProof::StableRootBound),
            Err(Error::Corrupt)
        );
        assert_eq!(q.payload_attempts, 0);
        assert_eq!(q.outcomes[&1], ResultState::Failed);
        assert_eq!(q.admit(3, req(3, 3, 1, B, B)), Err(Error::Latched));
    }
    #[test]
    fn bounded_tickets_and_all_selected_ready_error_no_split() {
        let mut q = fixture();
        for i in 1..=16 {
            q.admit(i, req(i, i, 1, (i - 1) * B, B)).unwrap();
        }
        assert_eq!(q.tickets(), 16);
        assert_eq!(q.admit(17, req(17, 17, 1, 16 * B, B)), Err(Error::Full));
        assert_eq!(q.select(1), Ok(8));
        assert_eq!(q.exit(2), Err(Error::Busy));
        q.begin_payload(1, AccountingProof::StableRootBound)
            .unwrap();
        assert_eq!(q.io_error(), Err(Error::Io));
        assert_eq!(q.tickets(), 0);
        assert!(q.outcomes.values().all(|v| *v == ResultState::Failed));
        assert_eq!(q.outcomes.len(), 16);
        q.exit(2).unwrap();
    }
    #[test]
    fn all_phases_no_early_ack_and_prior_durable_ack_preserved() {
        for cut in 0..4 {
            let mut q = fixture();
            q.admit(1, req(1, 1, 1, 0, B)).unwrap();
            q.select(1).unwrap();
            q.begin_payload(1, AccountingProof::StableRootBound)
                .unwrap();
            finish(&mut q);
            for i in 2..=9 {
                q.admit(i, req(i, i, 1, i * B, B)).unwrap();
            }
            assert_eq!(q.select(2), Ok(8));
            q.begin_payload(2, AccountingProof::StableRootBound)
                .unwrap();
            if cut > 0 {
                q.payload_flush().unwrap();
            }
            if cut > 1 {
                q.marker().unwrap();
            }
            if cut > 2 {
                q.marker_flush().unwrap();
            }
            if cut < 3 {
                assert_eq!(q.acknowledge(), Err(Error::Invalid));
            }
            assert!(q.outcomes.values().all(|v| *v == ResultState::Ack));
            assert_eq!(q.outcomes.len(), 1);
            assert_eq!(q.io_error(), Err(Error::Io));
            assert_eq!(q.outcomes[&1], ResultState::Ack);
            assert!((2..=9).all(|i| q.outcomes[&i] == ResultState::Failed));
        }
    }
    #[test]
    fn credentials_file_context_and_ioprio_cohort_do_not_skip_fifo() {
        let mut q = fixture();
        q.admit(1, req(1, 1, 1, 0, B)).unwrap();
        let mut b = req(2, 2, 1, B, B);
        b.file_cred = 10;
        q.admit(2, b).unwrap();
        q.admit(3, req(3, 3, 1, 2 * B, B)).unwrap();
        assert_eq!(q.select(1), Ok(1));
        q.begin_payload(1, AccountingProof::StableRootBound)
            .unwrap();
        finish(&mut q);
        assert_eq!(q.select(2), Ok(1));
    }
}
