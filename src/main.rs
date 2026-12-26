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
fn main() {
    let args: Vec<_> = std::env::args_os().collect();
    if args.len() != 3 || args[1] != "demo-new" {
        eprintln!("Usage: roadntfs-redo-model demo-new NEW_DISPOSABLE_REGULAR_FILE");
        std::process::exit(2);
    }
    if let Err(e) = run(Path::new(&args[2])) {
        eprintln!("failed: {e}");
        std::process::exit(1);
    }
}
