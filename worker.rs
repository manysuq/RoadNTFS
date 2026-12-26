//! Public-API cross-check for the companion's actual worker, not a mock worker.
#![forbid(unsafe_code)]
use roadntfs_redo_model::async_checkpoint::{AsyncWal, Policy};
use roadntfs_redo_model::{BLOCK, Block, Device, Error, Image, Layout, Result, Transaction, Wal};
use std::sync::{Arc, Barrier, Mutex};
use std::thread;
use std::time::Duration;
#[derive(Clone)]
struct Dev(Arc<Mutex<Media>>);
struct Media {
    durable: Vec<Block>,
    dirty: Vec<(usize, Block)>,
    tear_once_at: Option<usize>,
}
impl Dev {
    fn with_blocks(p: Vec<Block>) -> Self {
        Self(Arc::new(Mutex::new(Media {
            durable: p,
            dirty: vec![],
            tear_once_at: None,
        })))
    }
    fn snapshot(&self) -> Vec<Block> {
        self.0.lock().unwrap().durable.clone()
    }
    fn poison_next_write(&self, i: u64) {
        self.0.lock().unwrap().tear_once_at = Some(i as usize);
    }
}
impl Device for Dev {
    fn blocks(&self) -> u64 {
        self.0.lock().unwrap().durable.len() as u64
    }
    fn read(&mut self, n: u64, b: &mut Block) -> Result<()> {
        let d = self.0.lock().unwrap();
        let i = n as usize;
        *b = d
            .dirty
            .iter()
            .rev()
            .find(|x| x.0 == i)
            .map_or_else(|| d.durable[i], |x| x.1);
        Ok(())
    }
    fn write(&mut self, n: u64, b: &Block) -> Result<()> {
        let mut d = self.0.lock().unwrap();
        let i = n as usize;
        if d.tear_once_at == Some(i) {
            d.tear_once_at = None;
            // Under test: earlier writes and a sector of the FAILED write
            // may really persist before a failing return (no flush).
            for (p, old) in std::mem::take(&mut d.dirty) {
                d.durable[p] = old;
            }
            d.durable[i][..512].copy_from_slice(&b[..512]);
            return Err(Error::Io);
        }
        d.dirty.push((i, *b));
        Ok(())
    }
    fn flush(&mut self) -> Result<()> {
        let mut d = self.0.lock().unwrap();
        for (i, b) in std::mem::take(&mut d.dirty) {
            d.durable[i] = b
        }
        Ok(())
    }
}
fn base() -> (Layout, Dev, AsyncWal<Dev>) {
    let l = Layout::new(*b"async-external-1", 3, 2, 4).unwrap();
    let mut sectors = vec![[0; BLOCK]; l.blocks() as usize];
    for a in 0..4 {
        sectors[l.home(a).unwrap() as usize] = [(a as u8) + 40; BLOCK];
    }
    let dev = Dev::with_blocks(sectors);
    let wal = Wal::format(dev.clone(), l).unwrap();
    let service = AsyncWal::start(
        wal,
        Policy {
            batch: 3,
            max_delay: Duration::from_secs(60),
        },
    )
    .unwrap();
    (l, dev, service)
}
fn image(w: &mut Wal<Dev>, a: u64) -> Block {
    let mut b = [0; BLOCK];
    w.read_visible(a, &mut b).unwrap();
    b
}
#[test]
fn actual_worker_does_not_lose_disjoint_patches_on_one_home() {
    let (l, dev, service) = base();
    let launch = Barrier::new(3);
    thread::scope(|s| {
        let first = s.spawn(|| {
            launch.wait();
            service.commit_patch(3, 5, 0, 2, &[1, 2, 3]).unwrap()
        });
        let second = s.spawn(|| {
            launch.wait();
            service.commit_patch(3, 5, 0, 2045, &[6, 7, 8, 9]).unwrap()
        });
        launch.wait();
        let mut seq = [first.join().unwrap(), second.join().unwrap()];
        seq.sort();
        assert_eq!(seq, [1, 2]);
    });
    let mut expected = [40; BLOCK];
    expected[2..5].copy_from_slice(&[1, 2, 3]);
    expected[2045..2049].copy_from_slice(&[6, 7, 8, 9]);
    assert_eq!(service.sync_ack(), Ok(2));
    let mut live = [0; BLOCK];
    service.read_visible(0, &mut live).unwrap();
    assert_eq!(live, expected);
    // Both calls returned, no threshold/time forced the home checkpoint; only log knows them.
    let snap = dev.snapshot();
    assert_eq!(snap[l.home(0).unwrap() as usize], [40; BLOCK]);
    let mut reopened = Wal::open(Dev::with_blocks(snap), l).unwrap();
    assert_eq!(image(&mut reopened, 0), expected);
    assert_eq!(service.drain(), Ok(2));
    let stopped = service.finish().unwrap();
    assert_eq!(stopped.status, Ok(()));
    let end = stopped.device.snapshot();
    assert_eq!(end[l.home(0).unwrap() as usize], expected);
    for a in 1..4 {
        assert_eq!(end[l.home(a).unwrap() as usize], [(a as u8) + 40; BLOCK]);
    }
}
#[test]
fn postack_worker_error_after_torn_home_wakes_drainers_and_recovers_exact_bytes() {
    let (l, dev, service) = base();
    let a = l.home(1).unwrap() as usize;
    // The test injector targets *home*, never a log write. No worker passes the
    // policy threshold before the explicit drain, no sleeps used.
    dev.poison_next_write(a as u64);
    let t = Transaction {
        owner: 5,
        owner_sequence: 7,
        images: vec![Image::filled(0, 191), Image::filled(1, 159)],
    };
    assert_eq!(service.commit(t), Ok(1));
    assert_eq!(service.sync_ack(), Ok(1));
    let launch = Barrier::new(4);
    thread::scope(|s| {
        let waiters: Vec<_> = (0..3)
            .map(|_| {
                s.spawn(|| {
                    launch.wait();
                    service.drain()
                })
            })
            .collect();
        launch.wait();
        for w in waiters {
            assert_eq!(w.join().unwrap(), Err(Error::Io))
        }
    });
    assert_eq!(service.sync_ack(), Err(Error::Io));
    assert_eq!(service.commit_patch(5, 7, 0, 9, &[1]), Err(Error::Io));
    let stopped = service.finish().unwrap();
    assert_eq!(stopped.status, Err(Error::Io));
    assert_eq!((stopped.stats.committed, stopped.stats.retired), (1, 0));
    let media = stopped.device.snapshot();
    assert_eq!(media[l.home(0).unwrap() as usize], [191; BLOCK]);
    assert_eq!(&media[a][..512], &[159; 512][..]);
    assert_eq!(&media[a][512..], &[41; BLOCK - 512][..]);
    let crash = Dev::with_blocks(media);
    let mut recovered = Wal::open(crash.clone(), l).unwrap();
    assert_eq!(image(&mut recovered, 0), [191; BLOCK]);
    assert_eq!(image(&mut recovered, 1), [159; BLOCK]);
    recovered.checkpoint_all().unwrap();
    let pending = Wal::open(crash.clone(), l).unwrap().pending();
    assert_eq!(pending, 0);
    let raw = crash.snapshot();
    assert_eq!(raw[a], [159; BLOCK]);
    for addr in [2, 3] {
        assert_eq!(
            raw[l.home(addr).unwrap() as usize],
            [(addr as u8) + 40; BLOCK]
        );
    }
}
