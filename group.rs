//! Independent tests exercise the real GroupWal using channel-directed scheduling.
#![forbid(unsafe_code)]
use roadntfs_redo_model::async_checkpoint::{AsyncWal, Policy};
use roadntfs_redo_model::group_commit::{Ack, GroupWal};
use roadntfs_redo_model::{BLOCK, Block, Device, Error, Image, Layout, Result, Transaction, Wal};
use std::sync::{Arc, Condvar, Mutex};
use std::time::{Duration, Instant};
const HOME: usize = 16;
#[derive(Clone)]
struct Dev(Arc<Mutex<Media>>, Arc<(Mutex<Gate>, Condvar)>);
struct Media {
    durable: Vec<Block>,
    unflushed: Vec<(usize, Block)>,
    flushes: usize,
    fail_on: Option<usize>,
}
struct Gate {
    armed: bool,
    entered: bool,
    release: bool,
}
impl Dev {
    fn with_blocks(durable: Vec<Block>) -> Self {
        Self(
            Arc::new(Mutex::new(Media {
                durable,
                unflushed: vec![],
                flushes: 0,
                fail_on: None,
            })),
            Arc::new((
                Mutex::new(Gate {
                    armed: false,
                    entered: false,
                    release: false,
                }),
                Condvar::new(),
            )),
        )
    }
    fn disk(&self) -> Vec<Block> {
        self.0.lock().unwrap().durable.clone()
    }
    fn arm(&self, fail_on: Option<usize>) {
        let mut d = self.0.lock().unwrap();
        d.flushes = 0;
        d.fail_on = fail_on;
        let mut g = self.1.0.lock().unwrap();
        g.armed = true;
        g.entered = false;
        g.release = false;
    }
    fn wait_gate(&self) {
        let g = self.1.0.lock().unwrap();
        let (g, t) = self
            .1
            .1
            .wait_timeout_while(g, Duration::from_secs(3), |g| !g.entered)
            .unwrap();
        assert!(
            g.entered && !t.timed_out(),
            "writer did not reach deterministic gate"
        );
    }
    fn release(&self) {
        let mut g = self.1.0.lock().unwrap();
        g.release = true;
        self.1.1.notify_all();
    }
    fn flush_count(&self) -> usize {
        self.0.lock().unwrap().flushes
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
            .unflushed
            .iter()
            .rev()
            .find(|x| x.0 == i)
            .map_or_else(|| d.durable[i], |x| x.1);
        Ok(())
    }
    fn write(&mut self, n: u64, b: &Block) -> Result<()> {
        self.0.lock().unwrap().unflushed.push((n as usize, *b));
        Ok(())
    }
    fn flush(&mut self) -> Result<()> {
        let mut d = self.0.lock().unwrap();
        d.flushes += 1;
        let n = d.flushes;
        for (i, b) in std::mem::take(&mut d.unflushed) {
            d.durable[i] = b
        }
        let fails = d.fail_on == Some(n);
        drop(d);
        // Hold first caller after payload persist, before its marker. Gate
        // does not hold media mutex; other caller queue state is observable.
        if n == 1 {
            let mut g = self.1.0.lock().unwrap();
            if g.armed {
                g.entered = true;
                self.1.1.notify_all();
                let (next, t) = self
                    .1
                    .1
                    .wait_timeout_while(g, Duration::from_secs(5), |g| !g.release)
                    .unwrap();
                assert!(next.release && !t.timed_out(), "test gate stuck");
                g = next;
                g.armed = false;
            }
        }
        if fails { Err(Error::Io) } else { Ok(()) }
    }
}
fn fixture(fail: Option<usize>) -> (Layout, Dev, GroupWal<Dev>) {
    let l = Layout::new(*b"group-external-1", 8, 4, HOME as u64).unwrap();
    let mut disk = vec![[0; BLOCK]; l.blocks() as usize];
    for a in 0..HOME {
        disk[l.home(a as u64).unwrap() as usize] = [(a as u8) + 40; BLOCK];
    }
    let dev = Dev::with_blocks(disk);
    let core = Wal::format(dev.clone(), l).unwrap();
    let async_wal = AsyncWal::start(
        core,
        Policy {
            batch: 8,
            max_delay: Duration::from_secs(60),
        },
    )
    .unwrap();
    dev.arm(fail);
    (l, dev, GroupWal::new(async_wal))
}
fn req(owner: u64, seq: u64, a: u64, value: u8) -> Transaction {
    Transaction {
        owner,
        owner_sequence: seq,
        images: vec![Image::filled(a, value)],
    }
}
fn queued(w: &GroupWal<Dev>, target: usize) {
    let deadline = Instant::now() + Duration::from_secs(3);
    while w.group_stats().unwrap().queued != target {
        assert!(
            Instant::now() < deadline,
            "request did not reach queue at expected state"
        );
        std::thread::sleep(Duration::from_millis(1));
    }
}
fn reopen_check(l: Layout, d: &Dev, writes: &[(usize, u8)], want_seq: u64) {
    let recovered_media = Dev::with_blocks(d.disk());
    let mut w = Wal::open(recovered_media.clone(), l).unwrap();
    assert_eq!(w.committed(), want_seq);
    let mut want = [0; HOME];
    for (i, v) in want.iter_mut().enumerate() {
        *v = i as u8 + 40;
    }
    for &(a, v) in writes {
        want[a] = v;
    }
    for (a, v) in want.iter().enumerate() {
        let mut got = [0; BLOCK];
        w.read_visible(a as u64, &mut got).unwrap();
        assert_eq!(got, [*v; BLOCK]);
    }
    w.checkpoint_all().unwrap();
    assert_eq!(Wal::open(recovered_media.clone(), l).unwrap().pending(), 0);
    for (a, v) in want.iter().enumerate() {
        assert_eq!(
            recovered_media.disk()[l.home(a as u64).unwrap() as usize],
            [*v; BLOCK]
        );
    }
}
#[test]
fn first_immediate_and_two_already_waiting_share_exactly_one_durable_commit() {
    let (l, d, g) = fixture(None);
    std::thread::scope(|s| {
        let first = s.spawn(|| g.commit(req(5, 1, 1, 10)));
        d.wait_gate();
        let duplicate = Transaction {
            owner: 5,
            owner_sequence: 1,
            images: vec![Image::filled(2, 12), Image::filled(2, 13)],
        };
        assert_eq!(
            g.commit(duplicate),
            Err(Error::Invalid),
            "invalid neighbor must refuse before entering queue"
        );
        assert_eq!(g.group_stats().unwrap().queued, 0);
        let b = s.spawn(|| g.commit(req(5, 1, 2, 20)));
        queued(&g, 1);
        let c = s.spawn(|| g.commit(req(5, 1, 6, 30)));
        queued(&g, 2);
        // Non-matching sequence identity makes the following request standalone.
        let e = s.spawn(|| g.commit(req(5, 2, 7, 60)));
        queued(&g, 3);
        d.release();
        assert_eq!(
            first.join().unwrap(),
            Ok(Ack {
                seq: 1,
                grouped: false
            })
        );
        assert_eq!(
            b.join().unwrap(),
            Ok(Ack {
                seq: 2,
                grouped: true
            })
        );
        assert_eq!(
            c.join().unwrap(),
            Ok(Ack {
                seq: 2,
                grouped: true
            })
        );
        assert_eq!(
            e.join().unwrap(),
            Ok(Ack {
                seq: 3,
                grouped: false
            })
        );
    });
    let stat = g.group_stats().unwrap();
    assert_eq!(
        (
            stat.admitted,
            stat.solo,
            stat.pairs_attempted,
            stat.pairs_committed
        ),
        (4, 2, 1, 1)
    );
    assert_eq!(
        d.flush_count(),
        6,
        "one marker and data flush per logical transaction, not per grouped call"
    );
    // All four clients successful but zero home checkpoints before power cut.
    assert_eq!(g.wal_stats().unwrap().pending, 3);
    reopen_check(l, &d, &[(1, 10), (2, 20), (6, 30), (7, 60)], 3);
    let final_state = g.finish().unwrap();
    assert_eq!(final_state.status, Ok(()));
}
#[test]
fn fifo_does_not_skip_incompatible_neighbor_to_pair_with_later_same_owner() {
    let (l, d, g) = fixture(None);
    std::thread::scope(|s| {
        let a = s.spawn(|| g.commit(req(7, 1, 1, 10)));
        d.wait_gate();
        let b = s.spawn(|| g.commit(req(7, 1, 2, 20)));
        queued(&g, 1);
        let c = s.spawn(|| g.commit(req(2, 1, 3, 30)));
        queued(&g, 2);
        let e = s.spawn(|| g.commit(req(7, 1, 4, 40)));
        queued(&g, 3);
        d.release();
        for (i, w) in [a, b, c, e].into_iter().enumerate() {
            assert_eq!(
                w.join().unwrap(),
                Ok(Ack {
                    seq: i as u64 + 1,
                    grouped: false
                })
            );
        }
    });
    assert_eq!(g.group_stats().unwrap().pairs_attempted, 0);
    assert_eq!(d.flush_count(), 8);
    reopen_check(l, &d, &[(1, 10), (2, 20), (3, 30), (4, 40)], 4);
    assert_eq!(g.finish().unwrap().status, Ok(()));
}
#[test]
fn ambiguous_group_error_wakes_full_queue_and_preserves_no_false_ack() {
    for phase in [3usize, 4] {
        let (l, d, g) = fixture(Some(phase));
        std::thread::scope(|s| {
            let first = s.spawn(|| g.commit(req(7, 1, 1, 10)));
            d.wait_gate();
            let b = s.spawn(|| g.commit(req(7, 1, 2, 20)));
            queued(&g, 1);
            let c = s.spawn(|| g.commit(req(7, 1, 3, 30)));
            queued(&g, 2);
            let e = s.spawn(|| g.commit(req(7, 1, 4, 40)));
            queued(&g, 3);
            let f = s.spawn(|| g.commit(req(7, 1, 5, 50)));
            queued(&g, 4);
            // Fifth waiting caller starts while the accepted queue is full.
            // There is no assumption about the OS scheduler's fairness.
            let started = Arc::new(std::sync::Barrier::new(2));
            let go = Arc::clone(&started);
            let wr = &g;
            let spare = s.spawn(move || {
                go.wait();
                wr.commit(req(7, 1, 6, 60))
            });
            started.wait();
            d.release();
            assert_eq!(
                first.join().unwrap(),
                Ok(Ack {
                    seq: 1,
                    grouped: false
                })
            );
            for w in [b, c, e, f, spare] {
                assert_eq!(w.join().unwrap(), Err(Error::Io));
            }
        });
        let stat = g.group_stats().unwrap();
        assert_eq!(stat.terminal, Some(Error::Io));
        assert_eq!(stat.max_queue, 4);
        assert_eq!(stat.pairs_attempted, 1);
        assert_eq!(stat.pairs_committed, 0);
        assert_eq!(
            d.flush_count(),
            phase,
            "no retry or new marker after combined failed flush"
        );
        assert_eq!(g.sync_ack(), Err(Error::Io));
        assert_eq!(g.commit(req(7, 1, 8, 7)), Err(Error::Io));
        let stopped = g.finish().unwrap();
        assert_eq!(stopped.status, Err(Error::Io));
        // Payload-flush failure precedes marker. Marker-flush failure after
        // full persistence is ambiguous; complete unacknowledged union survives.
        let all = [(1, 10), (2, 20), (3, 30)];
        reopen_check(
            l,
            &stopped.device,
            if phase == 3 { &all[..1] } else { &all[..] },
            if phase == 3 { 1 } else { 2 },
        );
    }
}
