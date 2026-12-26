//! Standalone experimental synthetic DATA redo WAL model.
//! NOT an NTFS driver or native NTFS $LogFile format.
//! No block-device or mount access. All addresses are synthetic device blocks.
//! External NTFS ownership/identity/mapping checks are NOT supplied here.
use std::collections::BTreeMap;
use std::fmt;
pub const BLOCK: usize = 4096;
pub const MAX_IMAGES: usize = 32;
pub const MAX_SLOTS: usize = 64;
pub type Block = [u8; BLOCK];
const SUPER_MAGIC: &[u8; 8] = b"RNTFSR01";
const DESC_MAGIC: &[u8; 8] = b"RNTRDESC";
const COMMIT_MAGIC: &[u8; 8] = b"RNTRCMIT";
const VERSION: u32 = 1;
const CRC_AT: usize = BLOCK - 4;
const ENTRY_AT: usize = 64;
const ENTRY_SIZE: usize = 16;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Error {
    Invalid,
    Incompatible,
    Corrupt,
    Io,
    Full,
    Exhausted,
    Latched,
}
impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{self:?}")
    }
}
impl std::error::Error for Error {}
pub type Result<T> = std::result::Result<T, Error>;

/// Successful write completion does NOT imply nonvolatile persistence.
/// Successful flush persists all prior completed writes in their program order.
/// I/O failure may have persisted none, some, or all of an attempted write.
/// The model does not promise survival of independent media corruption or a
/// device that falsely reports successful flushes.
pub trait Device {
    fn blocks(&self) -> u64;
    fn read(&mut self, block: u64, out: &mut Block) -> Result<()>;
    fn write(&mut self, block: u64, data: &Block) -> Result<()>;
    fn flush(&mut self) -> Result<()>;
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Layout {
    id: [u8; 16],
    slots: usize,
    max_images: usize,
    home_blocks: u64,
    log_blocks: u64,
    total_blocks: u64,
}
impl Layout {
    pub fn new(id: [u8; 16], slots: usize, max_images: usize, home_blocks: u64) -> Result<Self> {
        if id == [0; 16]
            || !(2..=MAX_SLOTS).contains(&slots)
            || !(1..=MAX_IMAGES).contains(&max_images)
            || home_blocks == 0
        {
            return Err(Error::Invalid);
        }
        let log_blocks = 2 + (slots * (max_images + 2)) as u64;
        let total_blocks = log_blocks.checked_add(home_blocks).ok_or(Error::Invalid)?;
        total_blocks
            .checked_mul(BLOCK as u64)
            .ok_or(Error::Invalid)?;
        Ok(Self {
            id,
            slots,
            max_images,
            home_blocks,
            log_blocks,
            total_blocks,
        })
    }
    pub fn blocks(self) -> u64 {
        self.total_blocks
    }
    pub fn log_blocks(self) -> u64 {
        self.log_blocks
    }
    pub fn capacity(self) -> usize {
        self.slots
    }
    pub fn max_images(self) -> usize {
        self.max_images
    }
    pub fn home_blocks(self) -> u64 {
        self.home_blocks
    }
    /// Physical synthetic home address, outside reserved log region.
    pub fn home(self, logical: u64) -> Result<u64> {
        if logical >= self.home_blocks {
            return Err(Error::Invalid);
        }
        Ok(self.log_blocks + logical)
    }
    fn slot(self, seq: u64) -> Result<usize> {
        Ok((seq.checked_sub(1).ok_or(Error::Invalid)? % self.slots as u64) as usize)
    }
    fn desc_at(self, slot: usize) -> u64 {
        2 + (slot * (self.max_images + 2)) as u64
    }
    fn payload_at(self, slot: usize, i: usize) -> u64 {
        self.desc_at(slot) + 1 + i as u64
    }
    fn commit_at(self, slot: usize) -> u64 {
        self.desc_at(slot) + 1 + self.max_images as u64
    }
    fn check_device(self, dev: &impl Device) -> Result<()> {
        if dev.blocks() != self.total_blocks {
            Err(Error::Incompatible)
        } else {
            Ok(())
        }
    }
}

fn put32(b: &mut Block, at: usize, n: u32) {
    b[at..at + 4].copy_from_slice(&n.to_le_bytes());
}
fn put64(b: &mut Block, at: usize, n: u64) {
    b[at..at + 8].copy_from_slice(&n.to_le_bytes());
}
fn get32(b: &Block, at: usize) -> u32 {
    u32::from_le_bytes(b[at..at + 4].try_into().unwrap())
}
fn get64(b: &Block, at: usize) -> u64 {
    u64::from_le_bytes(b[at..at + 8].try_into().unwrap())
}
/// Ordinary CRC32C, detects common incomplete sector writes in this model.
/// Not a cryptographic proof against arbitrary independent media damage.
pub fn crc32c(b: &[u8]) -> u32 {
    let mut crc = !0u32;
    for &byte in b {
        crc ^= u32::from(byte);
        for _ in 0..8 {
            crc = (crc >> 1) ^ (0x82f63b78 & 0u32.wrapping_sub(crc & 1));
        }
    }
    !crc
}
fn seal(b: &mut Block) {
    put32(b, CRC_AT, crc32c(&b[..CRC_AT]));
}
fn sealed(b: &Block) -> bool {
    get32(b, CRC_AT) == crc32c(&b[..CRC_AT])
}
fn common(b: &mut Block, magic: &[u8; 8], l: Layout) {
    b[..8].copy_from_slice(magic);
    put32(b, 8, VERSION);
    b[16..32].copy_from_slice(&l.id);
}
fn check_common(b: &Block, magic: &[u8; 8], l: Layout) -> Result<()> {
    if &b[..8] != magic || get32(b, 8) != VERSION || b[16..32] != l.id {
        return Err(Error::Incompatible);
    }
    Ok(())
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Tail {
    generation: u64,
    retired: u64,
}
fn tail_encode(l: Layout, t: Tail) -> Block {
    let mut b = [0; BLOCK];
    common(&mut b, SUPER_MAGIC, l);
    put32(&mut b, 12, l.slots as u32);
    put64(&mut b, 32, t.generation);
    put64(&mut b, 40, t.retired);
    put32(&mut b, 48, l.max_images as u32);
    put64(&mut b, 56, l.home_blocks);
    seal(&mut b);
    b
}
// A zero/partially written sector record can be absent, but read errors are
// propagated by caller; a complete unfamiliar format is never treated as blank.
fn tail_decode(l: Layout, b: &Block) -> Result<Option<Tail>> {
    if b.iter().all(|x| *x == 0) || !sealed(b) {
        return Ok(None);
    }
    check_common(b, SUPER_MAGIC, l)?;
    if get32(b, 12) != l.slots as u32
        || get32(b, 48) != l.max_images as u32
        || get64(b, 56) != l.home_blocks
    {
        return Err(Error::Incompatible);
    }
    let t = Tail {
        generation: get64(b, 32),
        retired: get64(b, 40),
    };
    if t.generation == 0 || tail_encode(l, t) != *b {
        return Err(Error::Corrupt);
    }
    Ok(Some(t))
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Image {
    pub home: u64,
    pub data: Box<Block>,
}
impl Image {
    pub fn filled(home: u64, value: u8) -> Self {
        Self {
            home,
            data: Box::new([value; BLOCK]),
        }
    }
}
/// Owner/sequence are opaque ordinary caller identities for this model.
/// On integration, an independent filesystem map proof must bind each home
/// address to the owner; the model's range checks alone are not that proof.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Transaction {
    pub owner: u64,
    pub owner_sequence: u64,
    pub images: Vec<Image>,
}
impl Transaction {
    fn validate(&self, l: Layout) -> Result<()> {
        if self.owner == 0
            || self.owner_sequence == 0
            || self.images.is_empty()
            || self.images.len() > l.max_images
        {
            return Err(Error::Invalid);
        }
        for (i, image) in self.images.iter().enumerate() {
            l.home(image.home)?;
            if self.images[..i].iter().any(|prev| prev.home == image.home) {
                return Err(Error::Invalid);
            }
        }
        Ok(())
    }
}
#[derive(Clone, Debug)]
struct Record {
    seq: u64,
    tx: Transaction,
}
fn descriptor(l: Layout, r: &Record) -> Block {
    let mut b = [0; BLOCK];
    common(&mut b, DESC_MAGIC, l);
    put32(&mut b, 12, r.tx.images.len() as u32);
    put64(&mut b, 32, r.seq);
    put64(&mut b, 40, r.tx.owner);
    put64(&mut b, 48, r.tx.owner_sequence);
    for (i, image) in r.tx.images.iter().enumerate() {
        let at = ENTRY_AT + ENTRY_SIZE * i;
        put64(&mut b, at, image.home);
        put32(&mut b, at + 8, crc32c(image.data.as_ref()));
    }
    seal(&mut b);
    b
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Commit {
    seq: u64,
    count: usize,
    desc_crc: u32,
}
fn commit_encode(l: Layout, c: Commit) -> Block {
    let mut b = [0; BLOCK];
    common(&mut b, COMMIT_MAGIC, l);
    put32(&mut b, 12, c.count as u32);
    put64(&mut b, 32, c.seq);
    put32(&mut b, 40, c.desc_crc);
    seal(&mut b);
    b
}
fn commit_decode(l: Layout, b: &Block) -> Result<Option<Commit>> {
    if b.iter().all(|x| *x == 0) || !sealed(b) {
        return Ok(None);
    }
    check_common(b, COMMIT_MAGIC, l)?;
    let c = Commit {
        seq: get64(b, 32),
        count: get32(b, 12) as usize,
        desc_crc: get32(b, 40),
    };
    if c.seq == 0 || !(1..=l.max_images).contains(&c.count) || commit_encode(l, c) != *b {
        return Err(Error::Corrupt);
    }
    Ok(Some(c))
}
fn load_record(dev: &mut impl Device, l: Layout, slot: usize, c: Commit) -> Result<Record> {
    let mut desc = [0; BLOCK];
    dev.read(l.desc_at(slot), &mut desc)?;
    if !sealed(&desc)
        || get32(&desc, CRC_AT) != c.desc_crc
        || get64(&desc, 32) != c.seq
        || get32(&desc, 12) as usize != c.count
    {
        return Err(Error::Corrupt);
    }
    check_common(&desc, DESC_MAGIC, l)?;
    let mut tx = Transaction {
        owner: get64(&desc, 40),
        owner_sequence: get64(&desc, 48),
        images: Vec::with_capacity(c.count),
    };
    for i in 0..c.count {
        let at = ENTRY_AT + ENTRY_SIZE * i;
        let home = get64(&desc, at);
        l.home(home).map_err(|_| Error::Corrupt)?;
        let mut data = Box::new([0; BLOCK]);
        dev.read(l.payload_at(slot, i), &mut data)?;
        if crc32c(data.as_ref()) != get32(&desc, at + 8) {
            return Err(Error::Corrupt);
        }
        tx.images.push(Image { home, data });
    }
    tx.validate(l).map_err(|_| Error::Corrupt)?;
    let r = Record { seq: c.seq, tx };
    if descriptor(l, &r) != desc {
        return Err(Error::Corrupt);
    }
    Ok(r)
}

/// Fixed-slot bounded redo ring. Volatile head = retired + committed records.
/// A durable tail is published only after the entire retired prefix's final
/// home images are durable. No per-commit head publication or stale slot reuse.
pub struct Wal<D: Device> {
    dev: D,
    layout: Layout,
    tail: Tail,
    tail_slot: usize,
    pending: Vec<Record>,
    latched: bool,
}
impl<D: Device> Wal<D> {
    /// Explicit new zero log only. Does not initialize or mutate home blocks.
    /// No implicit format on failed open.
    pub fn format(mut dev: D, l: Layout) -> Result<Self> {
        l.check_device(&dev)?;
        let mut b = [0; BLOCK];
        for i in 0..l.log_blocks {
            dev.read(i, &mut b)?;
            if b.iter().any(|x| *x != 0) {
                return Err(Error::Incompatible);
            }
        }
        for slot in 0..2 {
            let t = Tail {
                generation: (slot + 1) as u64,
                retired: 0,
            };
            dev.write(slot as u64, &tail_encode(l, t))?;
            dev.flush()?;
        }
        Self::open(dev, l)
    }
    /// Read all candidate records, validate complete contiguous prefix before
    /// any replay/home mutation. A missing marker ends an uncommitted suffix;
    /// a complete later marker with an intervening gap is an error.
    pub fn open(mut dev: D, l: Layout) -> Result<Self> {
        l.check_device(&dev)?;
        let mut b = [0; BLOCK];
        dev.read(0, &mut b)?;
        let a = tail_decode(l, &b)?;
        dev.read(1, &mut b)?;
        let c = tail_decode(l, &b)?;
        let (tail, tail_slot) = match (a, c) {
            (Some(a), Some(c)) => {
                let (old, new, i) = if a.generation.checked_add(1) == Some(c.generation) {
                    (a, c, 1)
                } else if c.generation.checked_add(1) == Some(a.generation) {
                    (c, a, 0)
                } else {
                    return Err(Error::Corrupt);
                };
                if new.retired < old.retired || new.retired - old.retired > l.slots as u64 {
                    return Err(Error::Corrupt);
                }
                (new, i)
            }
            (Some(a), None) => (a, 0),
            (None, Some(c)) => (c, 1),
            (None, None) => return Err(Error::Corrupt),
        };
        let mut found = BTreeMap::new();
        for slot in 0..l.slots {
            dev.read(l.commit_at(slot), &mut b)?;
            if let Some(marker) = commit_decode(l, &b)? {
                if l.slot(marker.seq)? != slot {
                    return Err(Error::Corrupt);
                }
                if marker.seq <= tail.retired {
                    continue;
                }
                if marker.seq - tail.retired > l.slots as u64
                    || found.insert(marker.seq, (slot, marker)).is_some()
                {
                    return Err(Error::Corrupt);
                }
            }
        }
        let mut pending = Vec::with_capacity(l.slots);
        let mut expected = tail.retired;
        for (seq, (slot, c)) in found {
            expected = expected.checked_add(1).ok_or(Error::Exhausted)?;
            if seq != expected {
                return Err(Error::Corrupt);
            }
            pending.push(load_record(&mut dev, l, slot, c)?);
        }
        // Reserve one generation per pending transaction, even if caller
        // checkpoints only one at a time near the checked integer limit.
        tail.generation
            .checked_add(pending.len() as u64)
            .ok_or(Error::Exhausted)?;
        Ok(Self {
            dev,
            layout: l,
            tail,
            tail_slot,
            pending,
            latched: false,
        })
    }
    pub fn retired(&self) -> u64 {
        self.tail.retired
    }
    pub fn committed(&self) -> u64 {
        // Open and commit prove each sequence is representable.
        self.pending.last().map_or(self.tail.retired, |r| r.seq)
    }
    pub fn pending(&self) -> usize {
        self.pending.len()
    }
    pub fn latched(&self) -> bool {
        self.latched
    }
    pub fn into_device(self) -> D {
        self.dev
    }
    fn ready(&self) -> Result<()> {
        if self.latched {
            Err(Error::Latched)
        } else {
            Ok(())
        }
    }
    /// Commit complete postimages. Full means no I/O, and caller can
    /// checkpoint and retry. Any attempted persistent-I/O error latches
    /// the instance; reopen is required, never retry ambiguous commit.
    /// Success only after separate payload flush and commit-record flush.
    pub fn commit(&mut self, tx: Transaction) -> Result<u64> {
        self.ready()?;
        tx.validate(self.layout)?;
        if self.pending.len() == self.layout.slots {
            return Err(Error::Full);
        }
        let seq = self.committed().checked_add(1).ok_or(Error::Exhausted)?;
        // Reserve enough tail generations to retire *all* outstanding records, even one at a time.
        self.tail
            .generation
            .checked_add(self.pending.len() as u64 + 1)
            .ok_or(Error::Exhausted)?;
        let slot = self.layout.slot(seq)?;
        let r = Record { seq, tx };
        let desc = descriptor(self.layout, &r);
        let marker = commit_encode(
            self.layout,
            Commit {
                seq,
                count: r.tx.images.len(),
                desc_crc: get32(&desc, CRC_AT),
            },
        );
        let result = (|| {
            self.dev.write(self.layout.desc_at(slot), &desc)?;
            for (i, image) in r.tx.images.iter().enumerate() {
                self.dev
                    .write(self.layout.payload_at(slot, i), image.data.as_ref())?;
            }
            self.dev.flush()?;
            self.dev.write(self.layout.commit_at(slot), &marker)?;
            self.dev.flush()
        })();
        if let Err(e) = result {
            self.latched = true;
            return Err(e);
        }
        // Capacity reserved at open; no new allocation for record publication.
        self.pending.push(r);
        Ok(seq)
    }
    /// Newest committed image, even before checkpoint; no stale home read.
    pub fn read_visible(&mut self, home: u64, out: &mut Block) -> Result<()> {
        self.ready()?;
        let physical = self.layout.home(home)?;
        for r in self.pending.iter().rev() {
            if let Some(image) = r.tx.images.iter().find(|im| im.home == home) {
                out.copy_from_slice(image.data.as_ref());
                return Ok(());
            }
        }
        self.dev.read(physical, out)
    }
    /// Raw backend home image, bypassing overlay. A read does not prove
    /// durability; diagnostic only for synthetic visibility tests.
    pub fn read_home(&mut self, home: u64, out: &mut Block) -> Result<()> {
        self.ready()?;
        self.dev.read(self.layout.home(home)?, out)
    }
    /// Checkpoint a committed ordered prefix. Coalesce only by taking the
    /// newest postimage of each repeated home block *within this prefix*.
    /// A later pending version remains in the overlay. Home writes and flush
    /// precede durable tail publication; no slot reused before that succeeds.
    pub fn checkpoint(&mut self, count: usize) -> Result<()> {
        self.ready()?;
        if count == 0 {
            return Ok(());
        }
        if count > self.pending.len() {
            return Err(Error::Invalid);
        }
        let new_tail = Tail {
            generation: self
                .tail
                .generation
                .checked_add(1)
                .ok_or(Error::Exhausted)?,
            retired: self.pending[count - 1].seq,
        };
        let next_slot = 1 - self.tail_slot;
        let tail_block = tail_encode(self.layout, new_tail);
        let mut latest = BTreeMap::new();
        for r in &self.pending[..count] {
            for image in &r.tx.images {
                latest.insert(self.layout.home(image.home)?, image.data.as_ref());
            }
        }
        let result = (|| {
            for (physical, data) in latest {
                self.dev.write(physical, data)?;
            }
            self.dev.flush()?;
            self.dev.write(next_slot as u64, &tail_block)?;
            self.dev.flush()
        })();
        if let Err(e) = result {
            self.latched = true;
            return Err(e);
        }
        self.tail = new_tail;
        self.tail_slot = next_slot;
        self.pending.drain(..count);
        Ok(())
    }
    pub fn checkpoint_all(&mut self) -> Result<()> {
        self.checkpoint(self.pending.len())
    }
}

pub mod file;

pub mod async_checkpoint;

pub mod group_commit;
