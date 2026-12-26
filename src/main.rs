//! The only CLI creates a new disposable file and demonstrates the model.
//! It will never overwrite an existing path.
use roadntfs_redo_model::{BLOCK, Image, Layout, Transaction, Wal, file::RegularFile};
use std::path::Path;
fn run(path: &Path) -> Result<(), Box<dyn std::error::Error>> {
    let l = Layout::new(*b"RoadNTFSdemo0001", 4, 4, 16)?;
    let mut w = Wal::format(RegularFile::create_new(path, l)?, l)?;
    let a = w.commit(Transaction {
        owner: 42,
        owner_sequence: 1,
        images: vec![Image::filled(2, 0x11), Image::filled(3, 0x22)],
    })?;
    let b = w.commit(Transaction {
        owner: 42,
        owner_sequence: 1,
        images: vec![Image::filled(3, 0x33), Image::filled(4, 0x44)],
    })?;
    let mut out = [0; BLOCK];
    w.read_home(3, &mut out)?;
    assert_eq!(out, [0; BLOCK]);
    w.read_visible(3, &mut out)?;
    assert_eq!(out, [0x33; BLOCK]);
    println!("durable commits {a},{b}; home not checkpointed, overlay exact");
    drop(w);
    let mut w = Wal::open(RegularFile::reopen(path, l)?, l)?;
    assert_eq!(w.pending(), 2);
    w.read_visible(3, &mut out)?;
    assert_eq!(out, [0x33; BLOCK]);
    w.checkpoint_all()?;
    drop(w);
    let mut w = Wal::open(RegularFile::reopen(path, l)?, l)?;
    assert_eq!(w.pending(), 0);
    for (home, value) in [(2, 0x11), (3, 0x33), (4, 0x44)] {
        w.read_home(home, &mut out)?;
        assert_eq!(out, [value; BLOCK]);
    }
    println!(
        "reopened committed prefix, checkpointed and verified raw home; retired={}",
        w.retired()
    );
    Ok(())
}
fn run_async(path: &Path) -> Result<(), Box<dyn std::error::Error>> {
    use roadntfs_redo_model::async_checkpoint::{AsyncWal, Policy};
    use std::sync::Barrier;
    use std::time::Duration;
    let l = Layout::new(*b"RoadNTFSdemo0002", 4, 4, 16)?;
    let w = Wal::format(RegularFile::create_new(path, l)?, l)?;
    let service = AsyncWal::start(
        w,
        Policy {
            batch: 2,
            max_delay: Duration::from_millis(100),
        },
    )?;
    let barrier = Barrier::new(2);
    std::thread::scope(|s| {
        let w = &service;
        let b = &barrier;
        s.spawn(move || {
            b.wait();
            w.commit_patch(42, 1, 3, 11, &[0x5a; 101]).unwrap();
        });
        s.spawn(move || {
            b.wait();
            w.commit_patch(42, 1, 3, 512, &[0xc3; 203]).unwrap();
        });
    });
    let mut expected = [0; BLOCK];
    expected[11..112].fill(0x5a);
    expected[512..715].fill(0xc3);
    let mut got = [0; BLOCK];
    service.read_visible(3, &mut got)?;
    assert_eq!(got, expected);
    assert_eq!(service.sync_ack()?, 2);
    let stopped = service.finish()?;
    stopped.status?;
    assert_eq!(stopped.stats.retired, 2);
    drop(stopped.device);
    let mut w = Wal::open(RegularFile::reopen(path, l)?, l)?;
    assert_eq!(w.retired(), 2);
    assert_eq!(w.pending(), 0);
    for home in 0..l.home_blocks() {
        w.read_home(home, &mut got)?;
        assert_eq!(got, if home == 3 { expected } else { [0; BLOCK] });
    }
    println!(
        "two actual concurrent durable patches; async worker joined, raw home and sentinels exact; retired={}",
        w.retired()
    );
    Ok(())
}
fn main() {
    let args: Vec<_> = std::env::args_os().collect();
    if args.len() != 3 || !(args[1] == "demo-new" || args[1] == "demo-async-new") {
        eprintln!(
            "Usage: roadntfs-redo-model [demo-new|demo-async-new] NEW_DISPOSABLE_REGULAR_FILE"
        );
        std::process::exit(2);
    }
    let result = if args[1] == "demo-new" {
        run(Path::new(&args[2]))
    } else {
        run_async(Path::new(&args[2]))
    };
    if let Err(e) = result {
        eprintln!("failed: {e}");
        std::process::exit(1);
    }
}
