//! Independent tests of bounded *synthetic fixed mappings*, not actual NTFS extent ownership.
//! No filesystem syscall/mount/device access; arrays stand in for allocated data.
#![forbid(unsafe_code)]
use roadntfs_redo_model::async_checkpoint::{AsyncWal, Policy};
use roadntfs_redo_model::{BLOCK, Block, Device, Error, Layout, Result, Wal};
use std::sync::{Arc, Barrier, Mutex};
use std::time::Duration;

#[derive(Clone)]
struct Dev(Arc<Mutex<Media>>);
struct Media {
    durable: Vec<Block>,
    queued: Vec<(usize, Block)>,
    io: (usize, usize, usize),
    fail_read: Option<usize>,
}
impl Dev {
    fn with_blocks(durable: Vec<Block>) -> Self {
        Self(Arc::new(Mutex::new(Media {
            durable,
            queued: vec![],
            io: (0, 0, 0),
            fail_read: None,
        })))
    }
    fn disk(&self) -> Vec<Block> {
        self.0.lock().unwrap().durable.clone()
    }
    fn io(&self) -> (usize, usize, usize) {
        self.0.lock().unwrap().io
    }
    fn fail_read(&self, at: Option<u64>) {
        self.0.lock().unwrap().fail_read = at.map(|i| i as usize);
    }
}
impl Device for Dev {
    fn blocks(&self) -> u64 {
        self.0.lock().unwrap().durable.len() as u64
    }
    fn read(&mut self, n: u64, b: &mut Block) -> Result<()> {
        let mut d = self.0.lock().unwrap();
        let i = n as usize;
        d.io.0 += 1;
        if d.fail_read == Some(i) {
            return Err(Error::Io);
        }
        *b = d
            .queued
            .iter()
            .rev()
            .find(|x| x.0 == i)
            .map_or_else(|| d.durable[i], |x| x.1);
        Ok(())
    }
    fn write(&mut self, n: u64, b: &Block) -> Result<()> {
        let mut d = self.0.lock().unwrap();
        d.io.1 += 1;
        d.queued.push((n as usize, *b));
        Ok(())
    }
    fn flush(&mut self) -> Result<()> {
        let mut d = self.0.lock().unwrap();
        d.io.2 += 1;
        for (i, b) in std::mem::take(&mut d.queued) {
            d.durable[i] = b
        }
        Ok(())
    }
}
const HOME: usize = 80;
fn fixture() -> (Layout, Dev, AsyncWal<Dev>, Vec<Block>, Vec<u64>) {
    let l = Layout::new(*b"span-external-v1", 4, 32, HOME as u64).unwrap();
    let expected = (0..HOME)
        .map(|a| std::array::from_fn(|i| ((17 * a + 3 * i + (i >> 8)) % 251) as u8))
        .collect::<Vec<Block>>();
    let mut d = vec![[0; BLOCK]; l.blocks() as usize];
    for (a, b) in expected.iter().enumerate() {
        d[l.home(a as u64).unwrap() as usize] = *b;
    }
    let dev = Dev::with_blocks(d);
    let wal = Wal::format(dev.clone(), l).unwrap();
    let service = AsyncWal::start(
        wal,
        Policy {
            batch: 4,
            max_delay: Duration::from_secs(60),
        },
    )
    .unwrap();
    let plan = (0..32).map(|n| 2 + (n * 29) % 77).collect(); // fragmented, distinct, leaves untouched sentinels.
    (l, dev, service, expected, plan)
}
// The reference intentionally applies individual byte positions using the logical map.
// It never calls a WAL parser, RMW builder, descriptor generation or slot helper.
fn apply(expected: &mut [Block], plan: &[u64], start: usize, bytes: &[u8]) {
    for (i, &b) in bytes.iter().enumerate() {
        let pos = start + i;
        expected[plan[pos / BLOCK] as usize][pos % BLOCK] = b;
    }
}
fn all_visible(service: &AsyncWal<Dev>, expected: &[Block]) {
    for (i, b) in expected.iter().enumerate() {
        let mut got = [0; BLOCK];
        service.read_visible(i as u64, &mut got).unwrap();
        assert_eq!(&got, b, "home {i}");
    }
}
fn after_crash(l: Layout, d: &Dev, expected: &[Block]) {
    let clone = Dev::with_blocks(d.disk());
    let mut wal = Wal::open(clone.clone(), l).unwrap();
    for (i, b) in expected.iter().enumerate() {
        let mut got = [0; BLOCK];
        wal.read_visible(i as u64, &mut got).unwrap();
        assert_eq!(&got, b)
    }
    wal.checkpoint_all().unwrap();
    assert_eq!(Wal::open(clone.clone(), l).unwrap().pending(), 0);
    let snap = clone.disk();
    for (i, b) in expected.iter().enumerate() {
        assert_eq!(&snap[l.home(i as u64).unwrap() as usize], b);
    }
}
#[test]
fn crossing_fragmented_blocks_merges_latest_overlay_and_preserves_every_sentry() {
    let (l, d, w, mut expected, plan) = fixture();
    // Two logical blocks with reversed/scattered physical home order; no checkpoint threshold.
    let old = d.disk();
    let reqs = [
        (BLOCK - 15, vec![39; 44]),
        (BLOCK - 9, vec![70; 23]),
        (BLOCK - 21, vec![111; 60]),
    ];
    for (i, (off, bytes)) in reqs.into_iter().enumerate() {
        assert_eq!(
            w.commit_span(11, 12, &plan[..2], off, &bytes),
            Ok((i + 1) as u64)
        );
        apply(&mut expected, &plan[..2], off, &bytes);
        all_visible(&w, &expected);
        after_crash(l, &d, &expected);
    }
    assert_eq!(w.stats().unwrap().pending, 3);
    assert_eq!(
        d.disk()[l.log_blocks() as usize..],
        old[l.log_blocks() as usize..]
    );
    let stopped = w.finish().unwrap();
    assert_eq!(stopped.status, Ok(()));
    after_crash(l, &stopped.device, &expected);
}
#[test]
fn max_span_and_cross_file_slack_bounded_guards_before_any_io() {
    let (l, d, w, mut expected, plan) = fixture();
    let old = d.disk();
    let counters = d.io();
    assert_eq!(w.commit_span(11, 12, &plan, 0, &[]), Err(Error::Invalid));
    assert_eq!(
        w.commit_span(11, 12, &plan, BLOCK, &[1]),
        Err(Error::Invalid)
    );
    assert_eq!(
        w.commit_span(11, 12, &plan[..1], BLOCK - 1, &[1, 2]),
        Err(Error::Invalid)
    );
    assert_eq!(
        w.commit_span(11, 12, &plan[..2], 0, &[1]),
        Err(Error::Invalid)
    );
    assert_eq!(
        w.commit_span(11, 12, &[plan[0], plan[0]], BLOCK - 1, &[1, 2]),
        Err(Error::Invalid)
    );
    assert_eq!(
        w.commit_span(11, 12, &[HOME as u64], 0, &[1]),
        Err(Error::Invalid)
    );
    assert_eq!(
        w.commit_span(0, 12, &plan[..1], 0, &[1]),
        Err(Error::Invalid)
    );
    let bytes = vec![200; BLOCK * 32];
    assert_eq!(w.commit_span(11, 12, &plan, 1, &bytes), Err(Error::Invalid));
    assert_eq!(
        d.io(),
        counters,
        "invalid spans must refuse before any reads, log writes or barriers"
    );
    assert_eq!(d.disk(), old);
    let bytes = &bytes[..bytes.len() - 23];
    // Logical file's synthetic span ends at BLOCK*32-22; preserve raw physical slack.
    assert_eq!(w.commit_span(11, 12, &plan, 1, bytes), Ok(1));
    apply(&mut expected, &plan, 1, bytes);
    assert_eq!(
        w.stats().unwrap().committed,
        1,
        "must not split a single request into separately committed records"
    );
    all_visible(&w, &expected);
    after_crash(l, &d, &expected);
    let stop = w.finish().unwrap();
    assert_eq!(stop.status, Ok(()));
}
#[test]
fn concurrent_cross_boundary_patches_are_ordered_by_ack_and_preserve_unmodified_bytes() {
    let (l, d, w, mut expected, plan) = fixture();
    let barrier = Barrier::new(3);
    let requests = [(BLOCK - 40, vec![11; 80]), (BLOCK - 9, vec![22; 50])];
    let order = std::thread::scope(|s| {
        let first = s.spawn(|| {
            barrier.wait();
            w.commit_span(19, 1, &plan[..2], requests[0].0, &requests[0].1)
                .unwrap()
        });
        let second = s.spawn(|| {
            barrier.wait();
            w.commit_span(19, 1, &plan[..2], requests[1].0, &requests[1].1)
                .unwrap()
        });
        barrier.wait();
        let a = first.join().unwrap();
        let b = second.join().unwrap();
        assert_ne!(a, b);
        assert_eq!(a + b, 3);
        if a < b { [0, 1] } else { [1, 0] }
    });
    for i in order {
        apply(&mut expected, &plan[..2], requests[i].0, &requests[i].1);
    }
    all_visible(&w, &expected);
    after_crash(l, &d, &expected);
    assert_eq!(w.finish().unwrap().status, Ok(()));
}
#[test]
fn partial_edge_read_error_is_precommit_and_full_cover_skips_reads() {
    let (l, d, w, mut expected, plan) = fixture();
    let old = d.disk();
    // Reading the last edge of a two-block span fails after a valid first partial RMW.
    d.fail_read(Some(l.home(plan[1]).unwrap()));
    let before = d.io();
    assert_eq!(
        w.commit_span(19, 1, &plan[..2], BLOCK - 1, &[1, 2]),
        Err(Error::Io)
    );
    let after = d.io();
    assert_eq!((after.1, after.2), (before.1, before.2));
    assert_eq!(d.disk(), old);
    assert_eq!(w.stats().unwrap().committed, 0);
    // Exact full overwrite of both blocks needs no stale-home reads, no matter
    // whether the underlying old content is readable in this synthetic backend.
    let bytes = vec![74; 2 * BLOCK];
    let before = d.io();
    assert_eq!(w.commit_span(19, 1, &plan[..2], 0, &bytes), Ok(1));
    let after = d.io();
    assert_eq!(after.0, before.0);
    assert_eq!(after.2 - before.2, 2);
    d.fail_read(None);
    apply(&mut expected, &plan[..2], 0, &bytes);
    after_crash(l, &d, &expected);
    assert_eq!(w.finish().unwrap().status, Ok(()));
}
