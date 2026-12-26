//! Black-box cross-check of the other agent's ACTUAL Wal<Device>, not the small model.
#![forbid(unsafe_code)]
use roadntfs_redo_model::{BLOCK, Block, Device, Error, Image, Layout, Result, Transaction, Wal};
use std::cell::RefCell;
use std::rc::Rc;
type Picture = Vec<Block>;
type Writes = Vec<(usize, Block)>;
struct Trace {
    durable: Picture,
    writes: Writes,
    epochs: Vec<(Picture, Writes)>,
    capture: bool,
    failed_read: Option<usize>,
    accesses: usize,
}
#[derive(Clone)]
struct Memory(Rc<RefCell<Trace>>);
impl Memory {
    fn new(d: Picture, capture: bool) -> Self {
        Self(Rc::new(RefCell::new(Trace {
            durable: d,
            writes: vec![],
            epochs: vec![],
            capture,
            failed_read: None,
            accesses: 0,
        })))
    }
    fn disk(&self) -> Picture {
        self.0.borrow().durable.clone()
    }
    fn epochs(&self) -> Vec<(Picture, Writes)> {
        std::mem::take(&mut self.0.borrow_mut().epochs)
    }
}
impl Device for Memory {
    fn blocks(&self) -> u64 {
        self.0.borrow().durable.len() as u64
    }
    fn read(&mut self, i: u64, out: &mut Block) -> Result<()> {
        let mut t = self.0.borrow_mut();
        t.accesses += 1;
        let i = i as usize;
        if t.failed_read == Some(i) {
            return Err(Error::Io);
        }
        *out = t
            .writes
            .iter()
            .rev()
            .find(|x| x.0 == i)
            .map_or_else(|| t.durable[i], |x| x.1);
        Ok(())
    }
    fn write(&mut self, i: u64, b: &Block) -> Result<()> {
        self.0.borrow_mut().writes.push((i as usize, *b));
        Ok(())
    }
    fn flush(&mut self) -> Result<()> {
        let mut t = self.0.borrow_mut();
        let w = std::mem::take(&mut t.writes);
        if t.capture {
            let snapshot = t.durable.clone();
            t.epochs.push((snapshot, w.clone()));
        }
        for (i, b) in w {
            t.durable[i] = b
        }
        Ok(())
    }
}
const HOMES: usize = 4; // block 3 is a guard: never requested for write.
fn layout() -> Layout {
    Layout::new(*b"external-review!", 2, 2, HOMES as u64).unwrap()
}
fn contents(tag: u8, addr: usize) -> Block {
    std::array::from_fn(|i| {
        tag.wrapping_mul(37) ^ ((addr as u8) * 21) ^ ((i as u8).wrapping_mul(13))
    })
}
fn request(seq: u8, targets: [usize; 2]) -> Transaction {
    Transaction {
        owner: 7,
        owner_sequence: 12,
        images: targets
            .into_iter()
            .map(|a| Image {
                home: a as u64,
                data: Box::new(contents(seq, a)),
            })
            .collect(),
    }
}
fn start() -> (Memory, Wal<Memory>) {
    let l = layout();
    let mut d = vec![[0; BLOCK]; l.blocks() as usize];
    for a in 0..HOMES {
        d[l.home(a as u64).unwrap() as usize] = contents(0, a);
    }
    let mem = Memory::new(d, true);
    let wal = Wal::format(mem.clone(), l).unwrap();
    mem.epochs();
    (mem, wal)
}
fn logical(w: &mut Wal<Memory>) -> Picture {
    (0..HOMES as u64)
        .map(|a| {
            let mut b = [0; BLOCK];
            w.read_visible(a, &mut b).unwrap();
            b
        })
        .collect()
}
fn raw(d: &Picture, l: Layout) -> Picture {
    (0..HOMES as u64)
        .map(|a| d[l.home(a).unwrap() as usize])
        .collect()
}
// In-flight, unflushed independent pieces per actual block (first sector/rest). Each previous barrier persists.
fn powercuts(d: &Picture, w: &Writes, mut check: impl FnMut(Picture)) -> usize {
    assert!(w.len() <= 3);
    let n = 1usize << (2 * w.len());
    for mask in 0..n {
        let mut cut = d.clone();
        for (i, (a, b)) in w.iter().enumerate() {
            if mask & (1 << (2 * i)) != 0 {
                cut[*a][..512].copy_from_slice(&b[..512]);
            }
            if mask & (2 << (2 * i)) != 0 {
                cut[*a][512..].copy_from_slice(&b[512..]);
            }
        }
        check(cut)
    }
    n
}
fn reopen_check(d: Picture, before: &Picture, maybe_new: Option<&Picture>) {
    let l = layout();
    let m = Memory::new(d, false);
    let mut recovered = Wal::open(m.clone(), l).unwrap();
    let state = logical(&mut recovered);
    assert!(&state == before || maybe_new == Some(&state));
    assert!(
        m.0.borrow().writes.is_empty(),
        "open must not write while validating"
    );
    recovered.checkpoint_all().unwrap();
    let dur = m.disk();
    assert_eq!(raw(&dur, l), state);
    let mut again = Wal::open(Memory::new(dur, false), l).unwrap();
    assert_eq!(again.pending(), 0);
    assert_eq!(logical(&mut again), state);
}
#[test]
fn actual_implementation_cut_at_every_flush_under_wrap_overlap_and_prefix_checkpoint() {
    let (m, mut wal) = start();
    let mut expected = raw(&m.disk(), layout());
    let mut cuts = 0;
    for (s, targets) in [
        (1, [0, 1]),
        (2, [1, 2]),
        (3, [0, 2]),
        (4, [1, 0]),
        (5, [1, 2]),
        (6, [2, 0]),
    ] {
        if wal.pending() == 2 {
            let full = m.disk();
            assert_eq!(wal.commit(request(s, targets)), Err(Error::Full));
            assert!(m.epochs().is_empty());
            assert!(m.0.borrow().writes.is_empty());
            assert_eq!(m.disk(), full);
            wal.checkpoint(if s == 5 { 2 } else { 1 }).unwrap();
            let epochs = m.epochs();
            assert_eq!(epochs.len(), 2);
            for (d, w) in epochs {
                cuts += powercuts(&d, &w, |cut| reopen_check(cut, &expected, None));
            }
        }
        let old = expected.clone();
        let mut r = request(s, targets);
        if s == 3 {
            // Independent overlapping partial overwrite composed through read_visible before commit.
            let a = targets[1];
            let mut block = [0; BLOCK];
            wal.read_visible(a as u64, &mut block).unwrap();
            block[4091] ^= 81;
            *r.images[1].data = block;
            expected[a][4091] ^= 81;
            expected[targets[0]] = contents(s, targets[0]);
        } else {
            for a in targets {
                expected[a] = contents(s, a);
            }
        }
        assert_eq!(wal.commit(r), Ok(s as u64));
        assert_eq!(logical(&mut wal), expected);
        let epochs = m.epochs();
        assert_eq!(epochs.len(), 2);
        // ACK after return must survive; ambiguous unacknowledged writes alone may survive in the second epoch.
        for (i, (d, w)) in epochs.into_iter().enumerate() {
            cuts += powercuts(&d, &w, |cut| {
                reopen_check(cut, &old, if i == 0 { None } else { Some(&expected) })
            });
        }
        reopen_check(m.disk(), &expected, None);
    }
    println!("black-box actual Wal: {cuts} independently reopened power cuts");
}
#[test]
fn separate_io_error_from_log_end() {
    let (m, _w) = start();
    let d = m.disk();
    for cut in 0..layout().log_blocks() as usize {
        let q = Memory::new(d.clone(), false);
        q.0.borrow_mut().failed_read = Some(cut);
        let opened = Wal::open(q, layout());
        if cut == 0 || cut == 1 || cut == 5 || cut == 9 {
            assert!(matches!(opened, Err(Error::Io)));
        }
    }
}
// Re-seal two synthetically old but coherent headers immediately before generation exhaustion.
// Both scalars could arise through single-transaction checkpoints, no enormous runtime required.
fn stamp(b: &mut Block, generation: u64, retired: u64) {
    b[32..40].copy_from_slice(&generation.to_le_bytes());
    b[40..48].copy_from_slice(&retired.to_le_bytes());
    let crc = roadntfs_redo_model::crc32c(&b[..BLOCK - 4]);
    b[BLOCK - 4..].copy_from_slice(&crc.to_le_bytes());
}
#[test]
fn acknowledged_commit_must_remain_drainable_at_generation_limit() {
    let (mem, _) = start();
    let mut d = mem.disk();
    let m = u64::MAX;
    stamp(&mut d[0], m - 2, m - 4);
    stamp(&mut d[1], m - 1, m - 3);
    let q = Memory::new(d, false);
    let mut w = Wal::open(q.clone(), layout()).unwrap();
    assert_eq!(w.commit(request(1, [0, 1])), Ok(m - 2));
    let expected = match w.commit(request(2, [1, 2])) {
        // A conservative reservation scheme may refuse admission up front.
        Err(Error::Exhausted) => 1,
        Ok(s) => {
            assert_eq!(s, m - 1);
            let before = q.disk();
            assert!(
                matches!(w.checkpoint(1), Err(Error::Exhausted)),
                "partial retirement spent final generation: committed suffix can never drain"
            );
            assert_eq!(q.disk(), before, "refusal must precede I/O");
            2
        }
        v => panic!("unexpected {v:?}"),
    };
    assert_eq!(w.pending(), expected);
    assert_eq!(w.checkpoint_all(), Ok(()));
    assert_eq!(w.pending(), 0);
    assert_eq!(Wal::open(q, layout()).unwrap().pending(), 0);
}

#[test]
fn actual_flush_and_write_counts_match_batching_contract() {
    // Money can't be saved by dropping commit durability. This counts actual
    // calls made into Device (not physical flush requests). No throughput claim.
    let mut cases = 0;
    for &overlap in &[false, true] {
        for &batch in &[1usize, 4, 8, 16] {
            let txs = 35; // not a multiple of 4/8/16: final drain is required.
            let homes = if overlap { 5 } else { 2 * txs + 1 };
            let l = Layout::new(*b"external-review!", 16, 2, homes as u64).unwrap();
            let m = Memory::new(vec![[0; BLOCK]; l.blocks() as usize], true);
            let mut wal = Wal::format(m.clone(), l).unwrap();
            m.epochs();
            let mut expected = vec![[0; BLOCK]; homes];
            let mut block_writes = 0;
            let mut barriers = 0;
            let mut home_writes = 0;
            for k in 0..txs {
                let targets = if overlap { [0, 1] } else { [k * 2, k * 2 + 1] };
                let req = Transaction {
                    owner: 1,
                    owner_sequence: 1,
                    images: targets
                        .into_iter()
                        .map(|home| {
                            let data = Box::new([(k + 1) as u8; BLOCK]);
                            expected[home] = *data;
                            Image {
                                home: home as u64,
                                data,
                            }
                        })
                        .collect(),
                };
                wal.commit(req).unwrap();
                // Every ACK must have issued the protocol's two distinct barriers;
                // checking just final total would let one group compensate for another.
                let epochs = m.epochs();
                assert_eq!(epochs.len(), 2);
                assert_eq!((epochs[0].1.len(), epochs[1].1.len()), (3, 1));
                barriers += epochs.len();
                block_writes += 4;
                if wal.pending() == batch || k + 1 == txs {
                    let before = wal.pending();
                    wal.checkpoint_all().unwrap();
                    let epochs = m.epochs();
                    assert_eq!(epochs.len(), 2);
                    let n = if overlap { 2 } else { 2 * before };
                    assert_eq!((epochs[0].1.len(), epochs[1].1.len()), (n, 1));
                    barriers += 2;
                    block_writes += n + 1;
                    home_writes += n;
                }
            }
            assert_eq!(barriers, 2 * txs + 2 * txs.div_ceil(batch));
            let complete = m.disk();
            assert_eq!(raw(&complete, l), expected[..HOMES]);
            for (a, e) in expected.iter().enumerate() {
                assert_eq!(complete[l.home(a as u64).unwrap() as usize], *e);
            }
            assert_eq!(
                Wal::open(Memory::new(complete, false), l)
                    .unwrap()
                    .pending(),
                0
            );
            println!(
                "mechanics hot={overlap}, batch={batch}, txs={txs}, barriers={barriers}, home_blocks={home_writes}, total_blocks={block_writes}"
            );
            cases += 1;
        }
    }
    assert_eq!(cases, 8);
}

#[test]
fn negative_control_unordered_individual_commit_markers_are_not_a_group_commit() {
    let l = Layout::new(*b"external-review!", 3, 2, HOMES as u64).unwrap();
    let mem = Memory::new(vec![[0; BLOCK]; l.blocks() as usize], true);
    let mut w = Wal::format(mem.clone(), l).unwrap();
    mem.epochs();
    w.commit(request(1, [0, 1])).unwrap();
    mem.epochs();
    // A client has already received a durable ACK for T1. T2/T3 are NOT
    // acknowledged in the hypothetical group. Capture the observable serialized
    // core's frames, then simulate a *broken alternative protocol*: T2 and T3
    // markers issued together, device persists only the later marker on crash.
    let before = mem.disk();
    w.commit(request(2, [1, 2])).unwrap();
    let e = mem.epochs();
    let b_marker = e[1].1[0].0;
    w.commit(request(3, [0, 2])).unwrap();
    let mut cut = mem.disk();
    cut[b_marker] = before[b_marker];
    assert!(matches!(
        Wal::open(Memory::new(cut, false), l),
        Err(Error::Corrupt)
    ));
}
