//! Matched standalone regular-file checkpoint policy comparison.
//! These are synthetic writes on the host's regular-file filesystem,
//! NOT NTFS/ntfs3, not a physical power-loss test.
use roadntfs_redo_model::{
    BLOCK, Block, Device, Image, Layout, Result, Transaction, Wal, file::RegularFile,
};
use std::fs::File;
use std::os::unix::fs::FileExt;
use std::path::Path;
use std::time::{Duration, Instant};

const COUNT: usize = 512;
const IMAGES: usize = 16;
const ROUNDS: usize = 6;
const SLOTS: usize = 16;
const HOME: u64 = (COUNT * IMAGES + 8) as u64;
#[derive(Clone, Copy, Debug, Default)]
struct Counters {
    writes: usize,
    flushes: usize,
    reads: usize,
}
struct Counted {
    inner: RegularFile,
    c: Counters,
}
impl Device for Counted {
    fn blocks(&self) -> u64 {
        self.inner.blocks()
    }
    fn read(&mut self, n: u64, b: &mut Block) -> Result<()> {
        self.c.reads += 1;
        self.inner.read(n, b)
    }
    fn write(&mut self, n: u64, b: &Block) -> Result<()> {
        self.c.writes += 1;
        self.inner.write(n, b)
    }
    fn flush(&mut self) -> Result<()> {
        self.c.flushes += 1;
        self.inner.flush()
    }
}
fn seed(home: u64) -> u8 {
    ((home * 131 + 17) % 251) as u8
}
fn fill(i: usize, j: usize) -> u8 {
    ((i * 97 + j * 11 + 23) % 251) as u8
}
fn home(i: usize, j: usize, hot: bool) -> u64 {
    4 + (if hot { j } else { i * IMAGES + j }) as u64
}
fn q(v: &mut [f64], p: usize) -> f64 {
    v.sort_by(f64::total_cmp);
    v[(v.len() * p).div_ceil(100).saturating_sub(1)]
}
fn ms(d: Duration) -> f64 {
    d.as_secs_f64() * 1000.0
}
fn sample(
    dir: &Path,
    round: usize,
    batch: usize,
    hot: bool,
) -> std::result::Result<(), Box<dyn std::error::Error>> {
    let l = Layout::new(*b"redo-bench-v0001", SLOTS, IMAGES, HOME)?;
    let name = format!(
        "r{round}-{}-b{batch}.img",
        if hot { "hot" } else { "disjoint" }
    );
    let path = dir.join(name);
    let mut device = RegularFile::create_new(&path, l)?;
    // Pre-initialize the whole log and home space identically outside timing.
    // The host filesystem may still use CoW; this is not physical allocation proof.
    for block in 0..l.log_blocks() {
        device.write(block, &[0; BLOCK])?;
    }
    let mut oracle = Vec::with_capacity(HOME as usize);
    for h in 0..HOME {
        let v = seed(h);
        oracle.push(v);
        device.write(l.home(h)?, &[v; BLOCK])?;
    }
    device.flush()?;
    let w = Wal::format(
        Counted {
            inner: device,
            c: Counters::default(),
        },
        l,
    )?;
    let mut d = w.into_device();
    d.c = Counters::default();
    let mut w = Wal::open(d, l)?;
    let mut commit = Vec::with_capacity(COUNT);
    let mut interack = Vec::with_capacity(COUNT);
    let mut drain = Vec::with_capacity(COUNT / batch + 1);
    let start = Instant::now();
    let mut prev_ack = start;
    let mut checkpoints = 0;
    for i in 0..COUNT {
        let im: Vec<_> = (0..IMAGES)
            .map(|j| {
                let h = home(i, j, hot);
                let value = fill(i, j);
                oracle[h as usize] = value;
                Image::filled(h, value)
            })
            .collect();
        let now = Instant::now();
        assert_eq!(
            w.commit(Transaction {
                owner: 19,
                owner_sequence: 7,
                images: im
            })?,
            (i + 1) as u64
        );
        let ack = Instant::now();
        commit.push(ms(ack - now));
        interack.push(ms(ack - prev_ack));
        prev_ack = ack;
        if w.pending() >= batch {
            let at = Instant::now();
            w.checkpoint_all()?;
            drain.push(ms(at.elapsed()));
            checkpoints += 1;
        }
    }
    if w.pending() > 0 {
        let at = Instant::now();
        w.checkpoint_all()?;
        drain.push(ms(at.elapsed()));
        checkpoints += 1;
    }
    let elapsed = ms(start.elapsed());
    assert_eq!(w.retired(), COUNT as u64);
    assert_eq!(w.pending(), 0);
    let d = w.into_device();
    let counters = d.c;
    assert_eq!(counters.flushes, 2 * COUNT + 2 * COUNT.div_ceil(batch));
    let expected_home = if hot {
        IMAGES * checkpoints
    } else {
        IMAGES * COUNT
    };
    assert_eq!(
        counters.writes,
        COUNT * (IMAGES + 2) + expected_home + checkpoints
    );
    // Reopen WAL, verify CLEAN retirement. Then independent raw readback
    // of every home byte and sentinel outside workload, not just model overlay.
    drop(d);
    let w = Wal::open(RegularFile::reopen(&path, l)?, l)?;
    assert_eq!(w.retired(), COUNT as u64);
    assert_eq!(w.pending(), 0);
    drop(w);
    let file = File::open(&path)?;
    for (h, &v) in oracle.iter().enumerate() {
        let mut b = [0; BLOCK];
        file.read_exact_at(&mut b, l.home(h as u64)? * BLOCK as u64)?;
        assert_eq!(
            b, [v; BLOCK],
            "round={round}, batch={batch}, hot={hot}, home={h}"
        );
    }
    drop(file);
    // Only the just-created private regular file, after full verification.
    std::fs::remove_file(&path)?;
    let mib = (COUNT * IMAGES * BLOCK) as f64 / (1024.0 * 1024.0);
    println!(
        "{round},{},{batch},{COUNT},{IMAGES},{:.3},{:.3},{:.3},{:.3},{:.3},{:.3},{:.3},{:.3},{:.3},{:.3},{},{},{},PASS",
        if hot { "hot" } else { "disjoint" },
        elapsed,
        mib / (elapsed / 1000.0),
        q(&mut commit, 50),
        q(&mut commit, 95),
        q(&mut commit, 99),
        q(&mut interack, 50),
        q(&mut interack, 95),
        q(&mut interack, 99),
        q(&mut drain, 50),
        q(&mut drain, 99),
        counters.writes,
        counters.flushes,
        checkpoints
    );
    Ok(())
}
fn run(dir: &Path) -> std::result::Result<(), Box<dyn std::error::Error>> {
    // Refuse to touch an existing directory.
    std::fs::create_dir(dir)?;
    println!(
        "round,workload,batch,transactions,images,elapsed_ms,throughput_mibps,commit_p50_ms,commit_p95_ms,commit_p99_ms,interack_p50_ms,interack_p95_ms,interack_p99_ms,checkpoint_p50_ms,checkpoint_p99_ms,writes,flushes,checkpoints,verified"
    );
    let mut state = 0x5ca1ab1eu64;
    for r in 1..=ROUNDS {
        let mut cases: Vec<_> = [1, 4, 8, 16]
            .into_iter()
            .flat_map(|b| [false, true].into_iter().map(move |h| (b, h)))
            .collect();
        for i in (1..cases.len()).rev() {
            state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
            cases.swap(i, (state % (i as u64 + 1)) as usize);
        }
        for (b, h) in cases {
            sample(dir, r, b, h)?;
        }
    }
    Ok(())
}
fn main() {
    let args: Vec<_> = std::env::args_os().collect();
    if args.len() != 2 {
        eprintln!("usage: redo_bench NEW_PRIVATE_DIRECTORY");
        std::process::exit(2);
    }
    if let Err(e) = run(Path::new(&args[1])) {
        eprintln!("failed: {e}");
        std::process::exit(1);
    }
}
