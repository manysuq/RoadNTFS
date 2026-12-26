use roadntfs_redo_model::{BLOCK, Block, Device, Error, Image, Layout, Result, Transaction, Wal};
use std::collections::BTreeSet;

const SECTOR: usize = 512;
#[derive(Clone, Copy, Debug)]
enum Persist {
    None,
    All,
    EvenBlocks,
    OddBlocks,
    EvenSectors,
    OddSectors,
    FirstSector,
    LastSector,
}
const PATTERNS: [Persist; 8] = [
    Persist::None,
    Persist::All,
    Persist::EvenBlocks,
    Persist::OddBlocks,
    Persist::EvenSectors,
    Persist::OddSectors,
    Persist::FirstSector,
    Persist::LastSector,
];
#[derive(Clone, Copy, Debug)]
struct Cut {
    step: usize,
    after: bool,
    persist: Persist,
}
#[derive(Clone)]
struct Sim {
    live: Vec<Box<Block>>,
    durable: Vec<Box<Block>>,
    dirty: BTreeSet<usize>,
    step: usize,
    cut: Option<Cut>,
    read_error: Option<u64>,
    writes: usize,
    flushes: usize,
}
impl Sim {
    fn new(l: Layout) -> Self {
        let mut live = vec![Box::new([0; BLOCK]); l.blocks() as usize];
        for i in 0..l.home_blocks() {
            live[l.home(i).unwrap() as usize].fill(0x10 + i as u8);
        }
        let durable = live.clone();
        Self {
            live,
            durable,
            dirty: BTreeSet::new(),
            step: 0,
            cut: None,
            read_error: None,
            writes: 0,
            flushes: 0,
        }
    }
    fn persist(&mut self, how: Persist) {
        for &idx in &self.dirty {
            for s in 0..BLOCK / SECTOR {
                let yes = match how {
                    Persist::None => false,
                    Persist::All => true,
                    Persist::EvenBlocks => idx % 2 == 0,
                    Persist::OddBlocks => idx % 2 == 1,
                    Persist::EvenSectors => s % 2 == 0,
                    Persist::OddSectors => s % 2 == 1,
                    Persist::FirstSector => s == 0,
                    Persist::LastSector => s == BLOCK / SECTOR - 1,
                };
                if yes {
                    let at = s * SECTOR;
                    self.durable[idx][at..at + SECTOR]
                        .copy_from_slice(&self.live[idx][at..at + SECTOR]);
                }
            }
        }
        if matches!(how, Persist::All) {
            self.dirty.clear();
        }
    }
    fn fault(&mut self, after: bool) -> Result<()> {
        if let Some(c) = self.cut
            && c.step == self.step
            && c.after == after
        {
            self.persist(c.persist);
            return Err(Error::Io);
        }
        Ok(())
    }
    fn crash(mut self) -> Self {
        self.live.clone_from(&self.durable);
        self.dirty.clear();
        self.step = 0;
        self.cut = None;
        self.read_error = None;
        self.writes = 0;
        self.flushes = 0;
        self
    }
    fn arm(mut self, c: Cut) -> Self {
        self.step = 0;
        self.cut = Some(c);
        self
    }
    fn view(&self, l: Layout) -> Vec<Box<Block>> {
        (0..l.home_blocks())
            .map(|i| self.durable[l.home(i).unwrap() as usize].clone())
            .collect()
    }
}
impl Device for Sim {
    fn blocks(&self) -> u64 {
        self.live.len() as u64
    }
    fn read(&mut self, at: u64, out: &mut Block) -> Result<()> {
        if self.read_error == Some(at) {
            return Err(Error::Io);
        }
        out.copy_from_slice(self.live.get(at as usize).ok_or(Error::Io)?.as_ref());
        Ok(())
    }
    fn write(&mut self, at: u64, data: &Block) -> Result<()> {
        self.step += 1;
        self.fault(false)?;
        self.writes += 1;
        self.live
            .get_mut(at as usize)
            .ok_or(Error::Io)?
            .copy_from_slice(data);
        self.dirty.insert(at as usize);
        self.fault(true)
    }
    fn flush(&mut self) -> Result<()> {
        self.step += 1;
        self.fault(false)?;
        self.flushes += 1;
        self.persist(Persist::All);
        self.fault(true)
    }
}

fn layout(slots: usize) -> Layout {
    Layout::new(*b"redo-model-tests", slots, 4, 8).unwrap()
}
fn tx(owner: u64, home_values: &[(u64, u8)]) -> Transaction {
    Transaction {
        owner,
        owner_sequence: 7,
        images: home_values
            .iter()
            .map(|&(h, v)| Image::filled(h, v))
            .collect(),
    }
}
fn apply(state: &mut [Box<Block>], t: &Transaction) {
    // Independent logical oracle, no parsing journal storage or sequence logic.
    for i in &t.images {
        state[i.home as usize].copy_from_slice(i.data.as_ref());
    }
}
fn format(l: Layout) -> Sim {
    Wal::format(Sim::new(l), l).unwrap().into_device().crash()
}
fn cuts(n: usize) -> impl Iterator<Item = Cut> {
    (1..=n).flat_map(|step| {
        [false, true].into_iter().flat_map(move |after| {
            PATTERNS.into_iter().map(move |persist| Cut {
                step,
                after,
                persist,
            })
        })
    })
}
fn visible(w: &mut Wal<Sim>, l: Layout) -> Vec<Box<Block>> {
    (0..l.home_blocks())
        .map(|i| {
            let mut b = Box::new([0; BLOCK]);
            w.read_visible(i, &mut b).unwrap();
            b
        })
        .collect()
}
fn settle(dev: Sim, l: Layout, want: &[Box<Block>]) -> Sim {
    let mut w = Wal::open(dev.crash(), l).unwrap();
    assert_eq!(visible(&mut w, l), want);
    w.checkpoint_all().unwrap();
    let dev = w.into_device().crash();
    assert_eq!(dev.view(l), want);
    let mut w = Wal::open(dev, l).unwrap();
    assert_eq!(w.pending(), 0);
    assert_eq!(visible(&mut w, l), want);
    w.into_device().crash()
}
#[test]
fn no_home_write_before_commit_and_prefix_checkpoint() {
    let l = layout(3);
    let seed = format(l);
    let mut want = seed.view(l);
    let a = tx(19, &[(1, 0x71), (2, 0x72)]);
    let b = tx(19, &[(2, 0x82), (3, 0x83)]);
    let mut w = Wal::open(seed.clone(), l).unwrap();
    assert_eq!(w.commit(a.clone()), Ok(1));
    apply(&mut want, &a);
    assert_eq!(visible(&mut w, l), want);
    assert_eq!(w.commit(b.clone()), Ok(2));
    apply(&mut want, &b);
    assert_eq!(visible(&mut w, l), want);
    let dev = w.into_device();
    assert_eq!(dev.view(l), seed.view(l));
    assert_eq!(dev.flushes, 4);
    let mut w = Wal::open(dev.crash(), l).unwrap();
    assert_eq!(w.pending(), 2);
    w.checkpoint(1).unwrap();
    assert_eq!(w.retired(), 1);
    assert_eq!(w.committed(), 2);
    assert_eq!(visible(&mut w, l), want);
    let mut mid = seed.view(l);
    apply(&mut mid, &a);
    let dev = w.into_device();
    assert_eq!(dev.view(l), mid);
    settle(dev, l, &want);
}
#[test]
fn commit_all_io_cuts_after_acknowledged_predecessor() {
    let l = layout(3);
    let seed = format(l);
    let a = tx(19, &[(1, 0xa1), (2, 0xa2)]);
    let b = tx(19, &[(2, 0xb2), (3, 0xb3), (4, 0xb4)]);
    let mut w = Wal::open(seed.clone(), l).unwrap();
    w.commit(a.clone()).unwrap();
    let base = w.into_device().crash();
    let mut old = seed.view(l);
    apply(&mut old, &a);
    let mut new = old.clone();
    apply(&mut new, &b);
    let mut reference = Wal::open(base.clone(), l).unwrap();
    reference.commit(b.clone()).unwrap();
    let n = reference.into_device().step;
    assert_eq!(n, 7); // descriptor + 3 payload + flush + marker + flush
    let mut cases = 0;
    for c in cuts(n) {
        let mut w = Wal::open(base.clone().arm(c), l).unwrap();
        assert_eq!(w.commit(b.clone()), Err(Error::Io), "{c:?}");
        assert!(w.latched());
        assert_eq!(w.checkpoint_all(), Err(Error::Latched));
        let disk = w.into_device().crash();
        assert_eq!(disk.view(l), seed.view(l), "{c:?}");
        let mut recovered = Wal::open(disk, l).unwrap();
        let actual = visible(&mut recovered, l);
        assert!(
            actual == old || actual == new,
            "mixed/lost acknowledged data {c:?}"
        );
        // After the decision, independent durable raw bytes must match same
        // complete oracle state, never a mix of the failed transaction.
        settle(recovered.into_device(), l, &actual);
        cases += 1;
    }
    assert_eq!(cases, 112);
}
#[test]
fn checkpoint_all_cuts_preserve_all_acknowledged_versions_and_repeat_recovery() {
    let l = layout(3);
    let seed = format(l);
    let mut want = seed.view(l);
    let mut w = Wal::open(seed, l).unwrap();
    for t in [
        tx(1, &[(0, 1), (2, 2)]),
        tx(1, &[(2, 3), (4, 4)]),
        tx(2, &[(1, 5), (2, 6)]),
    ] {
        w.commit(t.clone()).unwrap();
        apply(&mut want, &t);
    }
    let base = w.into_device().crash();
    let mut reference = Wal::open(base.clone(), l).unwrap();
    reference.checkpoint_all().unwrap();
    let n = reference.into_device().step;
    assert_eq!(n, 7); // 4 distinct final home blocks + flush + header + flush
    let mut cases = 0;
    for c in cuts(n) {
        let mut w = Wal::open(base.clone().arm(c), l).unwrap();
        assert_eq!(w.checkpoint_all(), Err(Error::Io), "{c:?}");
        let first = w.into_device().crash();
        let mut reopened = Wal::open(first.clone(), l).unwrap();
        assert_eq!(visible(&mut reopened, l), want, "{c:?}");
        // A second interruption during ordinary recovery, including
        // interrupted old-home vs new-home mixtures. Enumerate each stage
        // with representative sector persistence, then final clean replay.
        let mut clean = Wal::open(first.clone(), l).unwrap();
        clean.checkpoint_all().unwrap();
        let steps = clean.into_device().step;
        for step in 1..=steps {
            for persist in [Persist::None, Persist::All, Persist::EvenSectors] {
                for after in [false, true] {
                    let d = Cut {
                        step,
                        after,
                        persist,
                    };
                    let mut r = Wal::open(first.clone().arm(d), l).unwrap();
                    assert_eq!(r.checkpoint_all(), Err(Error::Io), "{c:?}/{d:?}");
                    settle(r.into_device(), l, &want);
                    cases += 1;
                }
            }
        }
        settle(first, l, &want);
        cases += 1;
    }
    println!("checkpoint and repeated recovery cuts: {cases}");
    assert!(cases > 3000);
}
#[test]
fn wrap_reuse_after_successful_retirement_and_all_cuts_on_reused_slot() {
    let l = layout(2);
    let seed = format(l);
    let mut old = seed.view(l);
    let mut w = Wal::open(seed, l).unwrap();
    for t in [
        tx(1, &[(0, 0x31), (1, 0x32)]),
        tx(1, &[(1, 0x41), (2, 0x42)]),
    ] {
        w.commit(t.clone()).unwrap();
        apply(&mut old, &t);
    }
    let c = tx(2, &[(0, 0x51), (2, 0x52), (3, 0x53)]);
    assert_eq!(w.commit(c.clone()), Err(Error::Full));
    w.checkpoint(1).unwrap();
    let base = w.into_device().crash();
    let mut new = old.clone();
    apply(&mut new, &c);
    let mut reference = Wal::open(base.clone(), l).unwrap();
    assert_eq!(reference.commit(c.clone()), Ok(3));
    let n = reference.into_device().step;
    for cut in cuts(n) {
        let mut w = Wal::open(base.clone().arm(cut), l).unwrap();
        assert_eq!(w.commit(c.clone()), Err(Error::Io));
        let mut r = Wal::open(w.into_device().crash(), l).unwrap();
        let actual = visible(&mut r, l);
        assert!(actual == old || actual == new, "{cut:?}");
        settle(r.into_device(), l, &actual);
    }
    // Multiple ordinary wrap/checkpoint rounds, exact order and latest bytes.
    let mut w = Wal::open(base, l).unwrap();
    w.commit(c).unwrap();
    for i in 4u32..=24 {
        w.checkpoint(1).unwrap();
        let t = tx(4, &[(u64::from(i % 8), i as u8)]);
        assert_eq!(w.commit(t.clone()), Ok(u64::from(i)));
        apply(&mut new, &t);
        let dev = w.into_device().crash();
        w = Wal::open(dev, l).unwrap();
        assert_eq!(visible(&mut w, l), new);
    }
    settle(w.into_device(), l, &new);
}
#[test]
fn ordinary_commit_and_tail_io_read_failures_are_not_end_of_log() {
    let l = layout(3);
    let mut w = Wal::open(format(l), l).unwrap();
    w.commit(tx(2, &[(0, 1), (4, 2)])).unwrap();
    let base = w.into_device().crash();
    // Read failures at each header, descriptor, payload and marker of
    // slot 0, plus an unused marker. No implicit formatting or success.
    for at in [0, 1, 2, 3, 4, 2 + 1 + 4, 2 + (4 + 2) + 1 + 4] {
        let mut d = base.clone();
        d.read_error = Some(at);
        let r = Wal::open(d, l);
        assert!(matches!(r, Err(Error::Io)), "at={at}");
    }
}
#[test]
fn invalid_inputs_and_full_capacity_never_mutate() {
    let l = layout(2);
    let baseline = format(l);
    let mut w = Wal::open(baseline.clone(), l).unwrap();
    assert_eq!(w.commit(tx(0, &[(1, 0x31)])), Err(Error::Invalid));
    assert_eq!(w.commit(tx(1, &[(8, 0x31)])), Err(Error::Invalid));
    assert_eq!(w.commit(tx(1, &[(1, 3), (1, 4)])), Err(Error::Invalid));
    assert_eq!(w.commit(tx(1, &[])), Err(Error::Invalid));
    assert_eq!(w.checkpoint(1), Err(Error::Invalid));
    assert_eq!(w.checkpoint(0), Ok(()));
    let dev = w.into_device();
    assert_eq!(dev.step, 0);
    assert_eq!(dev.durable, baseline.durable);
    assert!(matches!(Wal::format(dev, l), Err(Error::Incompatible)));
    let mut w = Wal::open(baseline, l).unwrap();
    w.commit(tx(1, &[(1, 0x44)])).unwrap();
    w.commit(tx(1, &[(2, 0x55)])).unwrap();
    let dev = w.into_device().crash();
    let mut w = Wal::open(dev.clone(), l).unwrap();
    assert_eq!(w.commit(tx(1, &[(3, 0x66)])), Err(Error::Full));
    assert_eq!(w.into_device().durable, dev.durable);
}
#[test]
fn coalesced_checkpoint_cost_and_long_reopen_rounds() {
    let l = layout(4);
    let seed = format(l);
    let mut want = seed.view(l);
    let mut w = Wal::open(seed, l).unwrap();
    // Two acknowledged transactions overlapping current same block.
    for t in [tx(1, &[(1, 1), (2, 2)]), tx(1, &[(2, 3), (3, 4)])] {
        w.commit(t.clone()).unwrap();
        apply(&mut want, &t);
    }
    let dev = w.into_device();
    assert_eq!(dev.flushes, 4); // two flushes per commit
    assert_eq!(dev.writes, 8); // desc, two images, marker per transaction
    let mut w = Wal::open(dev.crash(), l).unwrap();
    w.checkpoint_all().unwrap();
    let dev = w.into_device();
    assert_eq!(dev.flushes, 2); // home durable + tail durable
    assert_eq!(dev.writes, 4); // coalesced three homes and one tail
    assert_eq!(dev.view(l), want);
}
#[test]
fn successful_initialization_and_interrupted_initialization_do_not_touch_home() {
    let l = layout(2);
    let seed = Sim::new(l);
    let want = seed.view(l);
    // Format only writes two alternating tail headers with respective barriers.
    for cut in cuts(4) {
        let d = seed.clone().arm(cut);
        let result = Wal::format(d, l);
        // API transfers ownership on error; format must not claim success.
        assert!(matches!(result, Err(Error::Io)), "{cut:?}");
    }
    let d = format(l);
    assert_eq!(d.view(l), want);
}

use roadntfs_redo_model::async_checkpoint::{AsyncWal, Policy};
use std::sync::{Barrier, Mutex};
use std::time::{Duration, Instant};

#[test]
fn actual_threaded_worker_concurrent_data_and_ordered_partial_patch() {
    let l = layout(4);
    let seed = format(l);
    let initial = seed.view(l);
    let service = AsyncWal::start(
        Wal::open(seed, l).unwrap(),
        Policy {
            batch: 4,
            max_delay: Duration::from_secs(1),
        },
    )
    .unwrap();
    let barrier = Barrier::new(4);
    let seqs = Mutex::new(Vec::new());
    std::thread::scope(|s| {
        for t in 0..4u64 {
            let service = &service;
            let barrier = &barrier;
            let seqs = &seqs;
            s.spawn(move || {
                barrier.wait();
                for i in 0..20u8 {
                    let v = (t * 32) as u8 + i;
                    let seq = service.commit(tx(t + 1, &[(t, v)])).unwrap();
                    seqs.lock().unwrap().push(seq);
                    let mut b = [0; BLOCK];
                    service.read_visible(t, &mut b).unwrap();
                    assert_eq!(b, [v; BLOCK]);
                    assert!(service.sync_ack().unwrap() >= seq);
                }
            });
        }
    });
    let mut seqs = seqs.into_inner().unwrap();
    seqs.sort_unstable();
    assert_eq!(seqs, (1..=80).collect::<Vec<_>>());
    // Actual concurrent partial RMW of distinct byte ranges in one block.
    // Both patches must survive regardless which queue admission wins.
    let pair = Barrier::new(2);
    std::thread::scope(|s| {
        let w = &service;
        let pair = &pair;
        s.spawn(move || {
            pair.wait();
            w.commit_patch(19, 1, 6, 12, &[0x91; 100]).unwrap();
        });
        s.spawn(move || {
            pair.wait();
            w.commit_patch(19, 1, 6, 512, &[0x92; 200]).unwrap();
        });
    });
    let mut want = initial;
    for (t, image) in want.iter_mut().enumerate().take(4) {
        image.fill((t * 32 + 19) as u8);
    }
    want[6][12..112].fill(0x91);
    want[6][512..712].fill(0x92);
    for (i, b) in want.iter().enumerate() {
        let mut got = [0; BLOCK];
        service.read_visible(i as u64, &mut got).unwrap();
        assert_eq!(&got, b.as_ref());
    }
    assert_eq!(service.sync_ack(), Ok(82));
    assert_eq!(service.drain(), Ok(82));
    let stopped = service.finish().unwrap();
    assert_eq!(stopped.status, Ok(()));
    assert_eq!(stopped.stats.retired, 82);
    assert_eq!(stopped.stats.pending, 0);
    assert!(stopped.stats.max_pending <= 4);
    assert!(stopped.stats.checkpoints > 0);
    settle(stopped.device, l, &want);
}
#[test]
fn worker_timed_low_traffic_drains_without_new_user_call() {
    let l = layout(4);
    let mut want = format(l).view(l);
    let service = AsyncWal::start(
        Wal::open(format(l), l).unwrap(),
        Policy {
            batch: 4,
            max_delay: Duration::from_millis(10),
        },
    )
    .unwrap();
    let t = tx(19, &[(2, 0x55)]);
    apply(&mut want, &t);
    assert_eq!(service.commit(t), Ok(1));
    let deadline = Instant::now() + Duration::from_secs(3);
    while service.stats().unwrap().retired < 1 {
        assert!(
            Instant::now() < deadline,
            "worker never progressed on low traffic"
        );
        std::thread::sleep(Duration::from_millis(5));
    }
    let stopped = service.finish().unwrap();
    assert_eq!(stopped.stats.checkpoints, 1);
    assert_eq!(stopped.status, Ok(()));
    settle(stopped.device, l, &want);
}
#[test]
fn worker_drain_races_continuing_admissions_and_finish_joins() {
    let l = layout(4);
    let service = AsyncWal::start(
        Wal::open(format(l), l).unwrap(),
        Policy {
            batch: 4,
            max_delay: Duration::from_secs(1),
        },
    )
    .unwrap();
    let ready = Barrier::new(2);
    std::thread::scope(|s| {
        let w = &service;
        let ready = &ready;
        s.spawn(move || {
            assert_eq!(w.commit(tx(2, &[(2, 1)])), Ok(1));
            ready.wait();
            for i in 2..=40u8 {
                w.commit(tx(2, &[(2, i)])).unwrap();
            }
        });
        s.spawn(move || {
            ready.wait();
            let target = w.drain().unwrap();
            assert!(target >= 1);
            assert!(w.stats().unwrap().retired >= target);
        });
    });
    let mut want = format(l).view(l);
    want[2].fill(40);
    let stopped = service.finish().unwrap();
    assert_eq!(stopped.status, Ok(()));
    assert_eq!(stopped.stats.committed, 40);
    assert_eq!(stopped.stats.retired, 40);
    assert_eq!(stopped.stats.pending, 0);
    settle(stopped.device, l, &want);
}
struct FailHome {
    sim: Sim,
    log_limit: u64,
    fail: bool,
}
impl Device for FailHome {
    fn blocks(&self) -> u64 {
        self.sim.blocks()
    }
    fn read(&mut self, at: u64, out: &mut Block) -> Result<()> {
        self.sim.read(at, out)
    }
    fn write(&mut self, at: u64, b: &Block) -> Result<()> {
        if at >= self.log_limit && self.fail {
            return Err(Error::Io);
        }
        self.sim.write(at, b)
    }
    fn flush(&mut self) -> Result<()> {
        self.sim.flush()
    }
}
#[test]
fn worker_checkpoint_failure_after_two_acknowledged_commits_is_recoverable() {
    let l = layout(4);
    let seed = format(l);
    let mut want = seed.view(l);
    let wrapped = FailHome {
        sim: seed,
        log_limit: l.log_blocks(),
        fail: true,
    };
    let service = AsyncWal::start(
        Wal::open(wrapped, l).unwrap(),
        Policy {
            batch: 2,
            max_delay: Duration::from_secs(1),
        },
    )
    .unwrap();
    for t in [tx(1, &[(0, 9), (1, 8)]), tx(1, &[(1, 7), (2, 6)])] {
        service.commit(t.clone()).unwrap();
        apply(&mut want, &t);
    }
    assert_eq!(service.drain(), Err(Error::Io));
    assert_eq!(service.sync_ack(), Err(Error::Io));
    assert_eq!(service.commit(tx(9, &[(5, 1)])), Err(Error::Io));
    let mut b = [0; BLOCK];
    assert_eq!(service.read_visible(1, &mut b), Err(Error::Io));
    let stopped = service.finish().unwrap();
    assert_eq!(stopped.status, Err(Error::Io));
    assert_eq!(stopped.stats.committed, 2);
    assert_eq!(stopped.stats.retired, 0);
    assert_eq!(stopped.stats.pending, 2);
    settle(stopped.device.sim, l, &want);
}
#[test]
fn worker_start_refuses_pending_recovery_and_commit_error_latches_all() {
    let l = layout(4);
    let seed = format(l);
    let mut w = Wal::open(seed.clone(), l).unwrap();
    w.commit(tx(1, &[(2, 1)])).unwrap();
    assert!(matches!(
        AsyncWal::start(
            w,
            Policy {
                batch: 2,
                max_delay: Duration::from_secs(1)
            }
        ),
        Err(Error::Invalid)
    ));
    // Actual append-path EIO after marker flush: no successful return may
    // be fabricated, but full unacknowledged committed write can survive.
    let d = seed.clone().arm(Cut {
        step: 5,
        after: true,
        persist: Persist::All,
    });
    let service = AsyncWal::start(
        Wal::open(d, l).unwrap(),
        Policy {
            batch: 4,
            max_delay: Duration::from_secs(1),
        },
    )
    .unwrap();
    assert_eq!(service.commit(tx(1, &[(2, 0x99)])), Err(Error::Io));
    assert_eq!(service.sync_ack(), Err(Error::Io));
    let stopped = service.finish().unwrap();
    assert_eq!(stopped.status, Err(Error::Io));
    let mut want = seed.view(l);
    want[2].fill(0x99);
    settle(stopped.device, l, &want);
}

#[test]
fn span_fragmented_edges_and_full_middle_atomic_without_old_full_read() {
    let l = layout(4);
    let mut base = format(l);
    let mut want = base.view(l);
    // Full block in the middle must not be read for this ordinary overwrite.
    base.read_error = Some(l.home(1).unwrap());
    let service = AsyncWal::start(
        Wal::open(base, l).unwrap(),
        Policy {
            batch: 4,
            max_delay: Duration::from_secs(60),
        },
    )
    .unwrap();
    let mut bytes = vec![0; 6 + BLOCK + 17];
    for (i, b) in bytes.iter_mut().enumerate() {
        *b = (i * 17 % 251) as u8;
    }
    assert_eq!(
        service.commit_span(11, 7, &[5, 1, 7], BLOCK - 6, &bytes),
        Ok(1)
    );
    want[5][BLOCK - 6..].copy_from_slice(&bytes[..6]);
    want[1].copy_from_slice(&bytes[6..6 + BLOCK]);
    want[7][..17].copy_from_slice(&bytes[6 + BLOCK..]);
    for &home in &[5, 1, 7] {
        let mut got = [0; BLOCK];
        service.read_visible(home, &mut got).unwrap();
        assert_eq!(&got, want[home as usize].as_ref());
    }
    let stopped = service.finish().unwrap();
    assert_eq!(stopped.status, Ok(()));
    assert_eq!(stopped.stats.committed, 1);
    settle(stopped.device, l, &want);
}
#[test]
fn span_invalid_complete_plan_and_partial_read_error_no_commit() {
    let l = layout(4);
    let mut base = format(l);
    let want = base.view(l);
    base.read_error = Some(l.home(5).unwrap());
    let service = AsyncWal::start(
        Wal::open(base, l).unwrap(),
        Policy {
            batch: 4,
            max_delay: Duration::from_secs(60),
        },
    )
    .unwrap();
    let bytes = vec![0xaa; BLOCK + 1];
    // Even though first home read would fail, validate complete plan first.
    assert_eq!(
        service.commit_span(1, 1, &[5, 5], 1, &bytes),
        Err(Error::Invalid)
    );
    assert_eq!(
        service.commit_span(1, 1, &[5, 9], 1, &bytes),
        Err(Error::Invalid)
    );
    assert_eq!(
        service.commit_span(1, 1, &[5], 1, &bytes),
        Err(Error::Invalid)
    );
    assert_eq!(
        service.commit_span(1, 1, &[5, 1], BLOCK, &bytes),
        Err(Error::Invalid)
    );
    assert_eq!(
        service.commit_span(1, 1, &[5, 1], 1, &bytes),
        Err(Error::Io)
    );
    assert_eq!(service.sync_ack(), Ok(0));
    let stopped = service.finish().unwrap();
    assert_eq!(stopped.status, Ok(()));
    assert_eq!(stopped.stats.committed, 0);
    assert_eq!(stopped.device.writes, 0);
    assert_eq!(stopped.device.flushes, 0);
    settle(stopped.device, l, &want);
}
#[test]
fn span_maximum_32_blocks_one_transaction_and_exact_slack() {
    let l = Layout::new(*b"redo-model-tests", 2, 32, 40).unwrap();
    let base = format(l);
    let mut want = base.view(l);
    let service = AsyncWal::start(
        Wal::open(base, l).unwrap(),
        Policy {
            batch: 2,
            max_delay: Duration::from_secs(60),
        },
    )
    .unwrap();
    let plan: Vec<_> = (0..32u64).map(|i| (i * 7) % 37).collect();
    let mut bytes = vec![0; 32 * BLOCK - 2];
    for (i, b) in bytes.iter_mut().enumerate() {
        *b = ((i * 19 + i / 127) % 251) as u8;
    }
    assert_eq!(service.commit_span(1, 1, &plan, 1, &bytes), Ok(1));
    for (i, &home) in plan.iter().enumerate() {
        let a = if i == 0 { 1 } else { 0 };
        let b = if i == 31 { BLOCK - 1 } else { BLOCK };
        let lo = i * BLOCK + a - 1;
        let hi = lo + b - a;
        want[home as usize][a..b].copy_from_slice(&bytes[lo..hi]);
    }
    let stopped = service.finish().unwrap();
    assert_eq!(stopped.status, Ok(()));
    assert_eq!(stopped.stats.committed, 1);
    settle(stopped.device, l, &want);
}
#[test]
fn concurrent_cross_block_spans_preserve_disjoint_bytes() {
    let l = layout(4);
    let base = format(l);
    let mut want = base.view(l);
    let service = AsyncWal::start(
        Wal::open(base, l).unwrap(),
        Policy {
            batch: 4,
            max_delay: Duration::from_secs(60),
        },
    )
    .unwrap();
    let barrier = Barrier::new(2);
    std::thread::scope(|s| {
        let w = &service;
        let b = &barrier;
        s.spawn(move || {
            b.wait();
            w.commit_span(1, 1, &[5, 1], BLOCK - 64, &[0x91; 128])
                .unwrap();
        });
        s.spawn(move || {
            b.wait();
            w.commit_span(1, 1, &[1, 6], BLOCK - 64, &[0x92; 128])
                .unwrap();
        });
    });
    want[5][BLOCK - 64..].fill(0x91);
    want[1][..64].fill(0x91);
    want[1][BLOCK - 64..].fill(0x92);
    want[6][..64].fill(0x92);
    let stopped = service.finish().unwrap();
    assert_eq!(stopped.status, Ok(()));
    assert_eq!(stopped.stats.committed, 2);
    settle(stopped.device, l, &want);
}

use roadntfs_redo_model::group_commit::{Ack, GroupWal};
use std::sync::mpsc::{self, Receiver, Sender};

struct Gate {
    sim: Sim,
    first: bool,
    started: Sender<()>,
    release: Receiver<()>,
}
impl Device for Gate {
    fn blocks(&self) -> u64 {
        self.sim.blocks()
    }
    fn read(&mut self, at: u64, out: &mut Block) -> Result<()> {
        self.sim.read(at, out)
    }
    fn write(&mut self, at: u64, b: &Block) -> Result<()> {
        if self.first {
            self.first = false;
            self.started.send(()).map_err(|_| Error::Io)?;
            self.release
                .recv_timeout(Duration::from_secs(5))
                .map_err(|_| Error::Io)?;
        }
        self.sim.write(at, b)
    }
    fn flush(&mut self) -> Result<()> {
        self.sim.flush()
    }
}
fn gated(l: Layout, sim: Sim) -> (GroupWal<Gate>, Receiver<()>, Sender<()>) {
    let (a, b) = mpsc::channel();
    let (c, d) = mpsc::channel();
    let w = Wal::open(
        Gate {
            sim,
            first: true,
            started: a,
            release: d,
        },
        l,
    )
    .unwrap();
    let worker = AsyncWal::start(
        w,
        Policy {
            batch: l.capacity(),
            max_delay: Duration::from_secs(60),
        },
    )
    .unwrap();
    (GroupWal::new(worker), b, c)
}
fn wait_queue(w: &GroupWal<Gate>, n: usize) {
    let until = Instant::now() + Duration::from_secs(3);
    while w.group_stats().unwrap().queued != n {
        assert!(Instant::now() < until, "queue handshake timed out for {n}");
        std::thread::yield_now();
    }
}

#[test]
fn actual_queued_pair_commits_once_no_wait_for_first_single() {
    let l = layout(4);
    let seed = format(l);
    let mut want = seed.view(l);
    let (w, started, release) = gated(l, seed);
    let (a, b, c) = std::thread::scope(|s| {
        let w = &w;
        let a = s.spawn(move || w.commit(tx(11, &[(0, 1)])));
        started.recv_timeout(Duration::from_secs(3)).unwrap();
        let b = s.spawn(move || w.commit(tx(12, &[(1, 2), (2, 3)])));
        wait_queue(w, 1);
        let c = s.spawn(move || w.commit(tx(12, &[(3, 4), (4, 5)])));
        wait_queue(w, 2);
        release.send(()).unwrap();
        (
            a.join().unwrap().unwrap(),
            b.join().unwrap().unwrap(),
            c.join().unwrap().unwrap(),
        )
    });
    assert_eq!(
        a,
        Ack {
            seq: 1,
            grouped: false
        }
    );
    assert_eq!(
        b,
        Ack {
            seq: 2,
            grouped: true
        }
    );
    assert_eq!(c, b);
    let stats = w.group_stats().unwrap();
    assert_eq!(
        (
            stats.admitted,
            stats.solo,
            stats.pairs_attempted,
            stats.pairs_committed
        ),
        (3, 1, 1, 1)
    );
    for (i, p) in [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5)] {
        want[i].fill(p);
    }
    for (i, b) in want.iter().enumerate() {
        let mut got = [0; BLOCK];
        w.read_visible(i as u64, &mut got).unwrap();
        assert_eq!(&got, b.as_ref());
    }
    assert_eq!(w.sync_ack(), Ok(2));
    let stopped = w.finish().unwrap();
    assert_eq!(stopped.status, Ok(()));
    assert_eq!(stopped.stats.committed, 2);
    assert_eq!(stopped.stats.retired, 2);
    assert_eq!(stopped.device.sim.flushes, 6); // two tx + one checkpoint
    settle(stopped.device.sim, l, &want);
}
#[test]
fn queued_fifo_never_skips_incompatible_or_groups_overlap() {
    let l = layout(4);
    let seed = format(l);
    let mut want = seed.view(l);
    let (w, started, release) = gated(l, seed);
    let acks = std::thread::scope(|s| {
        let w = &w;
        let a = s.spawn(move || w.commit(tx(11, &[(0, 1)])));
        started.recv_timeout(Duration::from_secs(3)).unwrap();
        // This malformed candidate doesn't enter the FIFO or hurt a valid caller.
        assert_eq!(w.commit(tx(12, &[(2, 3), (2, 4)])), Err(Error::Invalid));
        let b = s.spawn(move || w.commit(tx(12, &[(1, 2)])));
        wait_queue(w, 1);
        let c = s.spawn(move || w.commit(tx(13, &[(2, 3)])));
        wait_queue(w, 2);
        let d = s.spawn(move || w.commit(tx(12, &[(1, 4)])));
        wait_queue(w, 3);
        let e = s.spawn(move || w.commit(tx(12, &[(1, 5)])));
        wait_queue(w, 4);
        release.send(()).unwrap();
        [a, b, c, d, e].map(|h| h.join().unwrap().unwrap())
    });
    for (i, ack) in acks.into_iter().enumerate() {
        assert_eq!(
            ack,
            Ack {
                seq: (i + 1) as u64,
                grouped: false
            }
        );
    }
    let stats = w.group_stats().unwrap();
    assert_eq!(stats.admitted, 5);
    assert_eq!(stats.solo, 5);
    assert_eq!(stats.pairs_attempted, 0);
    assert_eq!(stats.max_queue, 4);
    want[0].fill(1);
    want[1].fill(5);
    want[2].fill(3);
    let stopped = w.finish().unwrap();
    assert_eq!(stopped.status, Ok(()));
    settle(stopped.device.sim, l, &want);
}
#[test]
fn actual_combined_error_no_split_retry_prior_ack_and_ambiguous_marker_live() {
    let l = layout(4);
    for (cut, committed_pair) in [
        (
            Cut {
                step: 7,
                after: false,
                persist: Persist::None,
            },
            false,
        ),
        (
            Cut {
                step: 11,
                after: true,
                persist: Persist::All,
            },
            true,
        ),
    ] {
        let seed = format(l);
        let mut want = seed.view(l);
        let (w, started, release) = gated(l, seed.arm(cut));
        let (a, b, c) = std::thread::scope(|s| {
            let w = &w;
            let a = s.spawn(move || w.commit(tx(11, &[(0, 1)])));
            started.recv_timeout(Duration::from_secs(3)).unwrap();
            let b = s.spawn(move || w.commit(tx(12, &[(1, 2)])));
            wait_queue(w, 1);
            let c = s.spawn(move || w.commit(tx(12, &[(2, 3)])));
            wait_queue(w, 2);
            release.send(()).unwrap();
            (a.join().unwrap(), b.join().unwrap(), c.join().unwrap())
        });
        assert_eq!(
            a,
            Ok(Ack {
                seq: 1,
                grouped: false
            }),
            "{cut:?}"
        );
        assert_eq!(b, Err(Error::Io));
        assert_eq!(c, Err(Error::Io));
        let st = w.group_stats().unwrap();
        assert_eq!(st.pairs_attempted, 1);
        assert_eq!(st.pairs_committed, 0);
        assert_eq!(st.terminal, Some(Error::Io));
        assert_eq!(w.commit(tx(1, &[(3, 4)])), Err(Error::Io));
        let stopped = w.finish().unwrap();
        assert_eq!(stopped.status, Err(Error::Io));
        want[0].fill(1);
        if committed_pair {
            want[1].fill(2);
            want[2].fill(3);
        }
        settle(stopped.device.sim, l, &want);
    }
}
