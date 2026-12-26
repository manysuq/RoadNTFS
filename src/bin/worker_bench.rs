//! Matched actual off-thread checkpoint/group regular-file benchmark.
//! Synthetic workload only; not a native NTFS filesystem or device mount.
use roadntfs_redo_model::async_checkpoint::{AsyncWal, Policy, Stopped};
use roadntfs_redo_model::group_commit::{Ack, GroupStats, GroupWal};
use roadntfs_redo_model::{
    BLOCK, Block, Device, Image, Layout, Result, Transaction, Wal, file::RegularFile,
};
use std::collections::BTreeMap;
use std::fs::File;
use std::os::unix::fs::FileExt;
use std::path::Path;
use std::sync::Barrier;
use std::time::{Duration, Instant};
const CALLS: usize = 512;
const IMAGES: usize = 16;
const HOME: u64 = (CALLS * IMAGES + 8) as u64;
const ROUNDS: usize = 6;
const SLOTS: usize = 16;
#[derive(Clone, Copy, Debug, Default)]
struct Counts {
    writes: usize,
    flushes: usize,
}
struct Counted {
    file: RegularFile,
    c: Counts,
}
impl Device for Counted {
    fn blocks(&self) -> u64 {
        self.file.blocks()
    }
    fn read(&mut self, at: u64, out: &mut Block) -> Result<()> {
        self.file.read(at, out)
    }
    fn write(&mut self, at: u64, b: &Block) -> Result<()> {
        self.c.writes += 1;
        self.file.write(at, b)
    }
    fn flush(&mut self) -> Result<()> {
        self.c.flushes += 1;
        self.file.flush()
    }
}
enum Mode {
    Direct(AsyncWal<Counted>),
    Group(GroupWal<Counted>),
}
impl Mode {
    fn submit(&self, tx: Transaction) -> Result<Ack> {
        match self {
            Self::Direct(w) => w.commit(tx).map(|seq| Ack {
                seq,
                grouped: false,
            }),
            Self::Group(w) => w.commit(tx),
        }
    }
    fn finish(self) -> Result<(Stopped<Counted>, GroupStats)> {
        match self {
            Self::Direct(w) => Ok((w.finish()?, GroupStats::default())),
            Self::Group(w) => {
                let stats = w.group_stats()?;
                Ok((w.finish()?, stats))
            }
        }
    }
}
// Deterministic varied-byte postimages rather than highly compressible
// filled blocks. No claim measured physical compression ratio.
fn pattern(mut seed: u64) -> Box<Block> {
    seed ^= 0x9e3779b97f4a7c15;
    if seed == 0 {
        seed = 1;
    }
    let mut b = Box::new([0; BLOCK]);
    for chunk in b.chunks_exact_mut(8) {
        seed ^= seed >> 12;
        seed ^= seed << 25;
        seed ^= seed >> 27;
        chunk.copy_from_slice(&seed.wrapping_mul(0x2545f4914f6cdd1d).to_le_bytes());
    }
    b
}
fn init_block(home: u64) -> Box<Block> {
    pattern(home ^ 0xfedcba9876543210)
}
fn data_block(index: usize) -> Box<Block> {
    pattern(index as u64 ^ 0x0123456789abcdef)
}
fn tx(i: usize) -> Transaction {
    Transaction {
        owner: 19,
        owner_sequence: 7,
        images: (0..IMAGES)
            .map(|j| {
                let index = i * IMAGES + j;
                Image {
                    home: 4 + index as u64,
                    data: data_block(index),
                }
            })
            .collect(),
    }
}
fn ms(d: Duration) -> f64 {
    d.as_secs_f64() * 1000.0
}
fn q(v: &mut [f64], p: usize) -> f64 {
    v.sort_by(f64::total_cmp);
    v[(v.len() * p).div_ceil(100).saturating_sub(1)]
}
fn sample(
    dir: &Path,
    round: usize,
    threads: usize,
    grouped: bool,
) -> std::result::Result<(), Box<dyn std::error::Error>> {
    let l = Layout::new(*b"redo-worker-v001", SLOTS, 32, HOME)?;
    let path = dir.join(format!(
        "r{round}-t{threads}-{}.img",
        if grouped { "group" } else { "direct" }
    ));
    let mut f = RegularFile::create_new(&path, l)?;
    for b in 0..l.log_blocks() {
        f.write(b, &[0; BLOCK])?;
    }
    for h in 0..HOME {
        f.write(l.home(h)?, &init_block(h))?;
    }
    f.flush()?;
    let wal = Wal::format(
        Counted {
            file: f,
            c: Counts::default(),
        },
        l,
    )?;
    let mut d = wal.into_device();
    d.c = Counts::default();
    let w = AsyncWal::start(
        Wal::open(d, l)?,
        Policy {
            batch: 4,
            max_delay: Duration::from_millis(50),
        },
    )?;
    let service = if grouped {
        Mode::Group(GroupWal::new(w))
    } else {
        Mode::Direct(w)
    };
    // Same exact inputs, allocated/copied in caller contexts before timing.
    let datasets: Vec<Vec<Transaction>> = (0..threads)
        .map(|t| (t..CALLS).step_by(threads).map(tx).collect())
        .collect();
    let barrier = Barrier::new(threads + 1);
    let (start, outcomes) = std::thread::scope(|s| {
        let mut handles = Vec::new();
        for list in datasets {
            let b = &barrier;
            let service = &service;
            handles.push(s.spawn(move || {
                let mut out = Vec::with_capacity(list.len());
                b.wait();
                for tx in list {
                    let at = Instant::now();
                    let ack = service.submit(tx).expect("no failed calls filtered");
                    out.push((ack, ms(at.elapsed())));
                }
                out
            }));
        }
        let start = Instant::now();
        barrier.wait();
        let outcomes = handles
            .into_iter()
            .flat_map(|h| h.join().unwrap())
            .collect::<Vec<_>>();
        (start, outcomes)
    });
    let (stopped, gs) = service.finish()?;
    stopped.status?;
    let elapsed = ms(start.elapsed());
    assert_eq!(outcomes.len(), CALLS);
    assert_eq!(stopped.stats.pending, 0);
    assert_eq!(stopped.stats.retired, stopped.stats.committed);
    let transactions = stopped.stats.committed as usize;
    let checkpoints = stopped.stats.checkpoints as usize;
    let mut seqs: BTreeMap<u64, Vec<bool>> = BTreeMap::new();
    let mut times = Vec::new();
    for (ack, time) in outcomes {
        seqs.entry(ack.seq).or_default().push(ack.grouped);
        times.push(time);
    }
    assert_eq!(seqs.len(), transactions);
    for (i, (seq, flags)) in seqs.iter().enumerate() {
        assert_eq!(*seq, (i + 1) as u64);
        assert!(flags == &[false] || flags == &[true, true]);
    }
    let pairs = seqs.values().filter(|v| v.len() == 2).count();
    assert_eq!(CALLS, transactions + pairs);
    if grouped {
        assert_eq!(gs.admitted, CALLS as u64);
        assert_eq!(gs.pairs_committed, pairs as u64);
        assert_eq!(gs.pairs_attempted, gs.pairs_committed);
        assert_eq!(gs.solo as usize + 2 * pairs, CALLS);
        assert!(gs.max_queue <= 4);
    } else {
        assert_eq!(pairs, 0);
    }
    let counts = stopped.device.c;
    assert_eq!(counts.flushes, 2 * transactions + 2 * checkpoints);
    // Disjoint targets: each 4 KiB user image logged and checkpointed
    // exactly once; descriptors/markers and successful tail publications.
    assert_eq!(
        counts.writes,
        2 * CALLS * IMAGES + 2 * transactions + checkpoints
    );
    drop(stopped.device);
    let wal = Wal::open(RegularFile::reopen(&path, l)?, l)?;
    assert_eq!(wal.retired(), transactions as u64);
    assert_eq!(wal.pending(), 0);
    drop(wal);
    let file = File::open(&path)?;
    // Independent raw regular-file readback, not WAL overlay.
    for h in 0..HOME {
        let expected = if (4..4 + (CALLS * IMAGES) as u64).contains(&h) {
            data_block((h - 4) as usize)
        } else {
            init_block(h)
        };
        let mut b = [0; BLOCK];
        file.read_exact_at(&mut b, l.home(h)? * BLOCK as u64)?;
        assert_eq!(
            b, *expected,
            "round={round}, threads={threads}, grouped={grouped}, home={h}"
        );
    }
    drop(file);
    std::fs::remove_file(&path)?;
    println!(
        "{round},{threads},{},{CALLS},{transactions},{pairs},{checkpoints},{:.3},{:.3},{:.3},{:.3},{:.3},{},{},{},{},{},PASS",
        if grouped { "group" } else { "direct" },
        elapsed,
        (CALLS * IMAGES * BLOCK) as f64 / (1024.0 * 1024.0) / (elapsed / 1000.0),
        q(&mut times, 50),
        q(&mut times, 95),
        q(&mut times, 99),
        counts.writes,
        counts.flushes,
        gs.max_queue,
        stopped.stats.max_pending,
        stopped.stats.admission_waits
    );
    Ok(())
}
fn run(dir: &Path) -> std::result::Result<(), Box<dyn std::error::Error>> {
    std::fs::create_dir(dir)?;
    println!(
        "round,threads,mode,calls,transactions,pairs,checkpoints,elapsed_ms,throughput_mibps,ack_p50_ms,ack_p95_ms,ack_p99_ms,writes,flushes,max_group_queue,max_pending,admission_waits,verified"
    );
    let mut state = 0x17a5ca1eu64;
    for round in 1..=ROUNDS {
        let mut cases: Vec<_> = [1, 2, 4]
            .into_iter()
            .flat_map(|n| [false, true].into_iter().map(move |g| (n, g)))
            .collect();
        for i in (1..cases.len()).rev() {
            state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
            cases.swap(i, (state % (i as u64 + 1)) as usize);
        }
        for (threads, grouped) in cases {
            sample(dir, round, threads, grouped)?;
        }
    }
    Ok(())
}
fn main() {
    let args: Vec<_> = std::env::args_os().collect();
    if args.len() != 2 {
        eprintln!("usage: worker_bench NEW_PRIVATE_DIRECTORY");
        std::process::exit(2);
    }
    if let Err(e) = run(Path::new(&args[1])) {
        eprintln!("failed: {e}");
        std::process::exit(1);
    }
}
