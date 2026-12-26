//! Reference model, never a kernel module or real-volume writer.
//! The atomic command is an EXPLICIT hypothetical power-failure contract.
//! An advertised atomic unit without a truthful backing guarantee is rejected.
#![cfg(test)]
const B: usize = 4096;
const MAX: usize = 32;
const CRC_AT: usize = B - 4;
const MAGIC: &[u8; 8] = b"RNATMC01";
type Block = [u8; B];
type Payload = Vec<Block>;
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Err {
    Unsupported,
    Invalid,
    Corrupt,
    Overflow,
    Io,
    Latched,
}
type Res<T> = Result<T, Err>;

const fn table() -> [u32; 256] {
    let mut t = [0; 256];
    let mut i = 0;
    while i < 256 {
        let mut c = i as u32;
        let mut j = 0;
        while j < 8 {
            c = (c >> 1) ^ if c & 1 != 0 { 0x82f63b78 } else { 0 };
            j += 1;
        }
        t[i] = c;
        i += 1;
    }
    t
}
const TAB: [u32; 256] = table();
fn crc(data: &[u8]) -> u32 {
    let mut c = !0;
    for &b in data {
        c = (c >> 8) ^ TAB[(c as u8 ^ b) as usize];
    }
    !c
}
fn add(a: u64, b: u64) -> Res<u64> {
    a.checked_add(b).ok_or(Err::Overflow)
}
fn no_overlap(a: u64, an: u64, b: u64, bn: u64) -> Res<bool> {
    Ok(add(a, an)? <= b || add(b, bn)? <= a)
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum PowerContract {
    None,
    AdvertisedOnly,
    PowerFailAtomic,
}
#[derive(Clone, Copy, Debug)]
struct Cap {
    contract: PowerContract,
    min: usize,
    max: usize,
    max_bytes: usize,
    max_segments: usize,
    boundary: usize,
    part_start: u64,
    block: usize,
    stable_completion_or_flush: bool,
}
impl Cap {
    fn accepts(&self, off: u64, size: usize) -> Res<()> {
        if self.contract != PowerContract::PowerFailAtomic
            || !self.stable_completion_or_flush
            || !self.min.is_power_of_two()
            || !self.max.is_power_of_two()
            || self.min > self.max
            || !self.block.is_power_of_two()
            || self.block > B
            || self.min < self.block
        {
            return Err(Err::Unsupported);
        }
        if size < self.min
            || size > self.max
            || size > self.max_bytes
            || !size.is_power_of_two()
            || !size.is_multiple_of(self.min)
            || size.div_ceil(B) > self.max_segments
        {
            return Err(Err::Unsupported);
        }
        let abs = add(self.part_start, off)?;
        let end = add(abs, size as u64)?;
        if abs % size as u64 != 0 || abs % self.block as u64 != 0 {
            return Err(Err::Unsupported);
        }
        if self.boundary != 0
            && (!self.boundary.is_power_of_two()
                || abs / self.boundary as u64 != (end - 1) / self.boundary as u64)
        {
            return Err(Err::Unsupported);
        }
        Ok(())
    }
}
#[derive(Clone, Debug)]
struct Layout {
    volume_id: u64,
    anchor: u64,
    owner: u64,
    seq: u64,
    logical: u64,
    volume_bytes: u64,
    targets: Vec<u64>,
    slots_off: [u64; 2],
    slot_bytes: usize,
}
impl Layout {
    fn checked(cap: Cap, targets: Vec<u64>, slots_off: [u64; 2], volume_bytes: u64) -> Res<Self> {
        if targets.is_empty() || targets.len() > MAX {
            return Err(Err::Invalid);
        }
        let bytes = (targets.len() + 1)
            .checked_mul(B)
            .and_then(usize::checked_next_power_of_two)
            .ok_or(Err::Overflow)?;
        for off in slots_off {
            cap.accepts(off, bytes)?;
            if add(off, bytes as u64)? > volume_bytes {
                return Err(Err::Invalid);
            }
        }
        if !no_overlap(slots_off[0], bytes as u64, slots_off[1], bytes as u64)? {
            return Err(Err::Invalid);
        }
        for (i, &off) in targets.iter().enumerate() {
            if off % B as u64 != 0
                || off < 16 * B as u64
                || add(off, B as u64)? > volume_bytes
                || targets[..i].contains(&off)
            {
                return Err(Err::Invalid);
            }
            for start in slots_off {
                if !no_overlap(off, B as u64, start, bytes as u64)? {
                    return Err(Err::Invalid);
                }
            }
        }
        Ok(Self {
            volume_id: 0x1234,
            anchor: 80,
            owner: 36,
            seq: 1,
            logical: 0,
            volume_bytes,
            targets,
            slots_off,
            slot_bytes: bytes,
        })
    }
    fn direct_home(&self, cap: Cap) -> Res<()> {
        let first = *self.targets.first().ok_or(Err::Invalid)?;
        for (i, &off) in self.targets.iter().enumerate() {
            if off != add(first, (i * B) as u64)? {
                return Err(Err::Unsupported);
            }
        }
        cap.accepts(first, self.targets.len() * B)
    }
}
fn put(b: &mut [u8], at: usize, x: u64) {
    b[at..at + 8].copy_from_slice(&x.to_le_bytes());
}
fn get(b: &[u8], at: usize) -> u64 {
    u64::from_le_bytes(b[at..at + 8].try_into().unwrap())
}
fn put32(b: &mut [u8], at: usize, x: u32) {
    b[at..at + 4].copy_from_slice(&x.to_le_bytes());
}
fn get32(b: &[u8], at: usize) -> u32 {
    u32::from_le_bytes(b[at..at + 4].try_into().unwrap())
}
fn seal_header(b: &mut [u8]) {
    let c = crc(&b[..CRC_AT]);
    put32(b, CRC_AT, c);
}
fn header_sealed(b: &[u8]) -> bool {
    b.len() >= B && crc(&b[..CRC_AT]) == get32(b, CRC_AT)
}
#[derive(Clone, Debug, Eq, PartialEq)]
enum Kind {
    Clean,
    Data(Payload),
}
#[derive(Clone, Debug, Eq, PartialEq)]
struct Rec {
    gen: u64,
    slot: usize,
    kind: Kind,
}
impl Rec {
    fn encode(&self, l: &Layout) -> Res<Vec<u8>> {
        if self.gen == 0 || self.slot > 1 || (self.gen - 1) % 2 != self.slot as u64 {
            return Err(Err::Invalid);
        }
        let n = l.targets.len();
        let data = match &self.kind {
            Kind::Clean => None,
            Kind::Data(d) if d.len() == n => Some(d),
            Kind::Data(_) => return Err(Err::Invalid),
        };
        let mut b = vec![0; l.slot_bytes];
        b[..8].copy_from_slice(MAGIC);
        put32(&mut b, 8, 1);
        for (at, v) in [
            (16, l.volume_id),
            (24, l.anchor),
            (32, l.owner),
            (40, l.seq),
            (48, self.gen),
            (56, self.slot as u64),
            (64, l.logical),
            (72, (n * B) as u64),
            (80, n as u64),
            (88, u64::from(data.is_some())),
            (96, l.volume_bytes),
            (104, l.slots_off[self.slot]),
        ] {
            put(&mut b, at, v);
        }
        for (i, &target) in l.targets.iter().enumerate() {
            put(&mut b, 128 + i * 16, target);
            if let Some(d) = data {
                put32(&mut b, 128 + i * 16 + 8, crc(&d[i]));
                b[(i + 1) * B..(i + 2) * B].copy_from_slice(&d[i]);
            }
        }
        seal_header(&mut b);
        Ok(b)
    }
    fn decode(b: &[u8], l: &Layout, slot: usize) -> Res<Self> {
        if b.len() != l.slot_bytes || b[..8] != MAGIC[..] || get32(b, 8) != 1 || !header_sealed(b) {
            return Err(Err::Corrupt);
        }
        let n = l.targets.len();
        let gen = get(b, 48);
        let tag = get(b, 88);
        if gen == 0 || slot > 1 || (gen - 1) % 2 != slot as u64 || tag > 1 {
            return Err(Err::Corrupt);
        }
        for (at, expected) in [
            (16, l.volume_id),
            (24, l.anchor),
            (32, l.owner),
            (40, l.seq),
            (56, slot as u64),
            (64, l.logical),
            (72, (n * B) as u64),
            (80, n as u64),
            (96, l.volume_bytes),
            (104, l.slots_off[slot]),
        ] {
            if get(b, at) != expected {
                return Err(Err::Corrupt);
            }
        }
        if b[12..16].iter().chain(b[112..128].iter()).any(|&v| v != 0)
            || b[128 + n * 16..CRC_AT].iter().any(|&v| v != 0)
            || b[(n + 1) * B..].iter().any(|&v| v != 0)
        {
            return Err(Err::Corrupt);
        }
        let mut d = Vec::new();
        for (i, &target) in l.targets.iter().enumerate() {
            let at = 128 + i * 16;
            let block: Block = b[(i + 1) * B..(i + 2) * B].try_into().unwrap();
            if get(b, at) != target || get32(b, at + 12) != 0 {
                return Err(Err::Corrupt);
            }
            if tag == 1 {
                if get32(b, at + 8) != crc(&block) {
                    // Valid independent header + wrong postimage is never
                    // interpreted as an uncommitted record in this protocol.
                    return Err(Err::Corrupt);
                }
                d.push(block);
            } else if get32(b, at + 8) != 0 || block.iter().any(|&v| v != 0) {
                return Err(Err::Corrupt);
            }
        }
        Ok(Self {
            gen,
            slot,
            kind: if tag == 0 { Kind::Clean } else { Kind::Data(d) },
        })
    }
}
#[derive(Clone, Debug, Eq, PartialEq)]
struct Media {
    slots: [Vec<u8>; 2],
    home: Payload,
}
#[derive(Clone, Copy, Debug)]
enum AtomOutcome {
    Before,
    VolatileError,
    StableError,
    Ack,
}
#[derive(Clone, Copy, Debug)]
enum GuardOutcome {
    ErrorBefore,
    ErrorAfter,
    Ack,
}
#[derive(Clone, Copy, Debug)]
enum Event {
    Atomic(usize, usize),
    Guard,
    Home(usize),
    HomeFlush,
}
#[derive(Clone, Debug)]
struct Sim {
    visible: Media,
    durable: Media,
    events: Vec<Event>,
}
impl Sim {
    fn new(l: &Layout, home: Payload) -> Self {
        assert_eq!(l.targets.len(), home.len());
        let d = Media {
            slots: [vec![0; l.slot_bytes], vec![0; l.slot_bytes]],
            home,
        };
        Self {
            visible: d.clone(),
            durable: d,
            events: vec![],
        }
    }
    fn crash(mut self) -> Self {
        self.visible = self.durable.clone();
        self.events.clear();
        self
    }
    fn atom(&mut self, l: &Layout, r: &Rec, o: AtomOutcome) -> Res<()> {
        let b = r.encode(l)?;
        self.events.push(Event::Atomic(r.slot, b.len()));
        // This is the explicitly assumed truthful power-fail atomic command:
        // no incomplete subset of the record is a possible ordinary outcome.
        match o {
            AtomOutcome::Before => Err(Err::Io),
            AtomOutcome::VolatileError => {
                self.visible.slots[r.slot] = b;
                Err(Err::Io)
            }
            AtomOutcome::StableError => {
                self.visible.slots[r.slot] = b.clone();
                self.durable.slots[r.slot] = b;
                Err(Err::Io)
            }
            AtomOutcome::Ack => {
                self.visible.slots[r.slot] = b.clone();
                self.durable.slots[r.slot] = b;
                Ok(())
            }
        }
    }
    fn guard(&mut self, o: GuardOutcome) -> Res<()> {
        self.events.push(Event::Guard);
        match o {
            GuardOutcome::ErrorBefore => Err(Err::Io),
            GuardOutcome::ErrorAfter => {
                self.durable = self.visible.clone();
                Err(Err::Io)
            }
            GuardOutcome::Ack => {
                self.durable = self.visible.clone();
                Ok(())
            }
        }
    }
    // A verified, selected data record remains mandatory through every
    // unordered/torn ordinary HOME completion until HOME durability.
    fn home_subset(&mut self, data: &[Block], modes: &[u8]) {
        assert_eq!(data.len(), modes.len());
        for (i, (&mode, new)) in modes.iter().zip(data).enumerate() {
            self.events.push(Event::Home(i));
            self.visible.home[i] = *new;
            match mode {
                0 => (),
                1 => self.durable.home[i] = *new,
                2 => self.durable.home[i][..B / 2].copy_from_slice(&new[..B / 2]),
                3 => self.durable.home[i][B / 2..].copy_from_slice(&new[B / 2..]),
                _ => panic!("invalid persistence mode"),
            }
        }
    }
    fn home_stable(&mut self, data: &[Block]) {
        self.home_subset(data, &vec![1; data.len()]);
        self.events.push(Event::HomeFlush);
        self.durable.home = self.visible.home.clone();
    }
}
fn selected(m: &Media, l: &Layout) -> Res<Rec> {
    let a = Rec::decode(&m.slots[0], l, 0)?;
    let b = Rec::decode(&m.slots[1], l, 1)?;
    let (old, new) = if a.gen < b.gen { (a, b) } else { (b, a) };
    if old.gen.checked_add(1) != Some(new.gen) {
        return Err(Err::Corrupt);
    }
    Ok(new)
}
// Only explicitly authorized blank initialization/resume. Ordinary open
// refuses either missing slot. Never reinitialize a valid or unknown pair.
fn init(
    d: &mut Sim,
    l: &Layout,
    first: AtomOutcome,
    second: AtomOutcome,
    guard: GuardOutcome,
) -> Res<()> {
    let initial = Rec {
        gen: 1,
        slot: 0,
        kind: Kind::Clean,
    };
    let initial_bytes = initial.encode(l)?;
    if d.visible.slots[1].iter().any(|&x| x != 0) {
        return Err(Err::Invalid);
    }
    if d.visible.slots[0].iter().all(|&x| x == 0) {
        d.atom(l, &initial, first)?;
    } else if d.visible.slots[0] != initial_bytes {
        return Err(Err::Corrupt);
    }
    // Explicit resume may read a volatile complete first record after
    // failed FUA. No second format record before durable stabilization.
    d.guard(guard)?;
    d.atom(
        l,
        &Rec {
            gen: 2,
            slot: 1,
            kind: Kind::Clean,
        },
        second,
    )
}
#[derive(Debug)]
struct Session {
    r: Rec,
    failed: bool,
}
impl Session {
    fn open(d: &mut Sim, l: &Layout, guard: GuardOutcome) -> Res<Self> {
        let r = selected(&d.visible, l)?;
        // Required even when selected record is CLEAN. A warm reopen after
        // an ambiguous completion must not expose/reuse a merely visible bank.
        d.guard(guard)?;
        Ok(Self { r, failed: false })
    }
    fn check(&self, d: &Sim, l: &Layout) -> Res<()> {
        if self.failed {
            return Err(Err::Latched);
        }
        if selected(&d.visible, l)? != self.r {
            return Err(Err::Corrupt);
        }
        Ok(())
    }
    fn data(&self, d: &Sim, l: &Layout) -> Res<Payload> {
        self.check(d, l)?;
        Ok(match &self.r.kind {
            Kind::Clean => d.visible.home.clone(),
            Kind::Data(x) => x.clone(),
        })
    }
    fn next(&self, kind: Kind) -> Res<Rec> {
        Ok(Rec {
            gen: add(self.r.gen, 1)?,
            slot: 1 - self.r.slot,
            kind,
        })
    }
    fn write(&mut self, d: &mut Sim, l: &Layout, b: Payload, o: AtomOutcome) -> Res<()> {
        self.check(d, l)?;
        let next = self.next(Kind::Data(b))?;
        match d.atom(l, &next, o) {
            Ok(()) => {
                self.r = next;
                Ok(())
            }
            Err(e) => {
                self.failed = true;
                Err(e)
            }
        }
    }
    fn drain(&mut self, d: &mut Sim, l: &Layout, cut: DrainCut) -> Res<()> {
        self.check(d, l)?;
        let Kind::Data(data) = &self.r.kind else {
            return Ok(());
        };
        // Prove generation reservation and encode BEFORE modifying HOME.
        let next = self.next(Kind::Clean)?;
        next.encode(l)?;
        if let DrainCut::HomePartial(ref modes) = cut {
            d.home_subset(data, modes);
            self.failed = true;
            return Err(Err::Io);
        }
        d.home_stable(data);
        if matches!(cut, DrainCut::HomeStableError) {
            self.failed = true;
            return Err(Err::Io);
        }
        let DrainCut::Clean(o) = cut else {
            unreachable!()
        };
        match d.atom(l, &next, o) {
            Ok(()) => {
                self.r = next;
                Ok(())
            }
            Err(e) => {
                self.failed = true;
                Err(e)
            }
        }
    }
}
#[derive(Clone, Debug)]
enum DrainCut {
    HomePartial(Vec<u8>),
    HomeStableError,
    Clean(AtomOutcome),
}

// Negative construction: independent valid certificate is already on media
// but one or more separately persisted payload cells are the prior bytes.
// One pre-ACK generic crash and one post-ACK corruption have IDENTICAL bits.
#[derive(Clone, Debug, Eq, PartialEq)]
struct OrdinaryLog {
    witnesses: Vec<u32>, // exact CRCs of new postimages; a valid sealed marker
    marker_valid: bool,
    payload_copies: Vec<Payload>,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Decision {
    Old,
    New,
    Refuse,
}
impl OrdinaryLog {
    fn recover(&self, strict: bool) -> Decision {
        if !self.marker_valid {
            return Decision::Old;
        }
        if self.payload_copies.iter().any(|p| {
            p.len() == self.witnesses.len()
                && p.iter().zip(&self.witnesses).all(|(b, c)| crc(b) == *c)
        }) {
            Decision::New
        } else if strict {
            Decision::Refuse
        } else {
            Decision::Old
        }
    }
}
fn ordinary(old: &Payload, new: &Payload, copies: usize, mask: u64, marker: bool) -> OrdinaryLog {
    let n = old.len();
    assert_eq!(n, new.len());
    assert!(n * copies <= 64 && copies > 0);
    OrdinaryLog {
        witnesses: new.iter().map(|b| crc(b)).collect(),
        marker_valid: marker,
        payload_copies: (0..copies)
            .map(|c| {
                (0..n)
                    .map(|i| {
                        if mask & (1u64 << (c * n + i)) != 0 {
                            new[i]
                        } else {
                            old[i]
                        }
                    })
                    .collect()
            })
            .collect(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn cap() -> Cap {
        Cap {
            contract: PowerContract::PowerFailAtomic,
            min: 512,
            max: 256 * 1024,
            max_bytes: 256 * 1024,
            max_segments: 64,
            boundary: 512 * 1024,
            part_start: 0,
            block: 512,
            stable_completion_or_flush: true,
        }
    }
    fn layout(n: usize, fragmented: bool) -> Layout {
        let targets = (0..n)
            .map(|i| 8 * 1024 * 1024 + (i * B * (if fragmented { 2 } else { 1 })) as u64)
            .collect();
        Layout::checked(
            cap(),
            targets,
            [1024 * 1024, 2 * 1024 * 1024],
            64 * 1024 * 1024,
        )
        .unwrap()
    }
    fn payload(n: usize, seed: u8) -> Payload {
        (0..n)
            .map(|i| {
                let mut b = [0; B];
                let mut x = ((seed as u64 + 1) << 32) ^ (i as u64) ^ 0x9e3779b97f4a7c15;
                for (j, z) in b.iter_mut().enumerate() {
                    x ^= x << 13;
                    x ^= x >> 7;
                    x ^= x << 17;
                    *z = (x ^ j as u64) as u8;
                }
                b
            })
            .collect()
    }
    fn formatted(l: &Layout, home: Payload) -> Sim {
        let mut d = Sim::new(l, home);
        init(
            &mut d,
            l,
            AtomOutcome::Ack,
            AtomOutcome::Ack,
            GuardOutcome::Ack,
        )
        .unwrap();
        d.crash()
    }
    #[test]
    fn exact_indistinguishable_single_barrier_states() {
        let old = payload(3, 1);
        let new = payload(3, 7);
        let mut counter = 0;
        for mask in 0..7 {
            let ordinary_crash = ordinary(&old, &new, 1, mask, true);
            let mut post_ack = ordinary(&old, &new, 1, 7, true);
            for (i, block) in old.iter().enumerate() {
                if mask & (1 << i) == 0 {
                    post_ack.payload_copies[0][i] = *block;
                }
            }
            assert_eq!(ordinary_crash, post_ack);
            assert_eq!(ordinary_crash.recover(true), Decision::Refuse);
            assert_eq!(post_ack.recover(false), Decision::Old);
            counter += 1;
        }
        // Real-sized high-entropy 32-block postimages: one reverted
        // committed sector at each position yields exact same contradiction.
        let old = payload(MAX, 2);
        let new = payload(MAX, 8);
        let full = (1u64 << MAX) - 1;
        for i in 0..MAX {
            let mask = full & !(1 << i);
            let pre = ordinary(&old, &new, 1, mask, true);
            let mut post = ordinary(&old, &new, 1, full, true);
            post.payload_copies[0][i] = old[i];
            assert_eq!(pre, post);
            assert_eq!(pre.recover(true), Decision::Refuse);
            assert_eq!(post.recover(false), Decision::Old);
            counter += 1;
        }
        assert_eq!(counter, 39);
        println!("single-barrier indistinguishable states: {counter}");
    }
    #[test]
    fn two_ordered_edges_and_redundant_one_edge_limits() {
        let old = payload(3, 2);
        let new = payload(3, 8);
        for mask in 0..8 {
            // No marker may reach the device before payload stable.
            assert_eq!(
                ordinary(&old, &new, 1, mask, false).recover(true),
                Decision::Old
            );
        }
        assert_eq!(
            ordinary(&old, &new, 1, 7, true).recover(true),
            Decision::New
        );
        assert_eq!(
            ordinary(&old, &new, 1, 6, true).recover(true),
            Decision::Refuse
        );
        // Dual replicas permit one-barrier old/new in the narrower model
        // and genuinely correct ONE bad payload block, but not preserve
        // arbitrary bad-data-with-valid-witness refusal.
        for mask in 0..64 {
            let d = ordinary(&old, &new, 2, mask, true);
            let expected = if mask & 7 == 7 || (mask >> 3) & 7 == 7 {
                Decision::New
            } else {
                Decision::Old
            };
            assert_eq!(d.recover(false), expected);
        }
        for i in 0..6 {
            assert_eq!(
                ordinary(&old, &new, 2, 63 & !(1 << i), true).recover(false),
                Decision::New
            );
        }
        for i in 0..3 {
            let mask = 63 & !(1 << i) & !(1 << (i + 3));
            let pre = ordinary(&old, &new, 2, mask, true);
            let mut post = ordinary(&old, &new, 2, 63, true);
            post.payload_copies[0][i] = old[i];
            post.payload_copies[1][i] = old[i];
            assert_eq!(pre, post);
            assert_eq!(post.recover(false), Decision::Old);
            assert_eq!(pre.recover(true), Decision::Refuse);
        }
    }
    #[test]
    fn exact_atomic_record_guards_and_fragmented_plan() {
        let l = layout(32, false);
        assert_eq!(l.slot_bytes, 256 * 1024);
        assert!(l.direct_home(cap()).is_ok());
        let f = layout(32, true);
        assert_eq!(f.slot_bytes, 256 * 1024);
        assert_eq!(f.direct_home(cap()), Err(Err::Unsupported));
        let mut c = cap();
        c.contract = PowerContract::AdvertisedOnly;
        assert_eq!(c.accepts(1024 * 1024, l.slot_bytes), Err(Err::Unsupported));
        c.contract = PowerContract::None;
        assert_eq!(c.accepts(1024 * 1024, l.slot_bytes), Err(Err::Unsupported));
        c = cap();
        c.max = 128 * 1024;
        assert_eq!(c.accepts(1024 * 1024, l.slot_bytes), Err(Err::Unsupported));
        assert!(l.direct_home(c).is_ok());
        c = cap();
        c.max_bytes = 128 * 1024;
        assert_eq!(c.accepts(1024 * 1024, l.slot_bytes), Err(Err::Unsupported));
        c = cap();
        c.max_segments = 32;
        assert_eq!(c.accepts(1024 * 1024, l.slot_bytes), Err(Err::Unsupported));
        c = cap();
        c.boundary = 128 * 1024;
        assert_eq!(c.accepts(1024 * 1024, l.slot_bytes), Err(Err::Unsupported));
        c = cap();
        c.part_start = 512;
        assert_eq!(c.accepts(1024 * 1024, l.slot_bytes), Err(Err::Unsupported));
        c = cap();
        c.stable_completion_or_flush = false;
        assert_eq!(c.accepts(1024 * 1024, l.slot_bytes), Err(Err::Unsupported));
        assert_eq!(
            cap().accepts(1024 * 1024 + 4096, l.slot_bytes),
            Err(Err::Unsupported)
        );
        assert!(matches!(
            Layout::checked(
                cap(),
                vec![1024 * 1024],
                [1024 * 1024, 2 * 1024 * 1024],
                64 * 1024 * 1024
            ),
            Err(Err::Invalid)
        ));
        assert!(matches!(
            Layout::checked(
                cap(),
                vec![8 * 1024 * 1024, 8 * 1024 * 1024],
                [1024 * 1024, 2 * 1024 * 1024],
                64 * 1024 * 1024
            ),
            Err(Err::Invalid)
        ));
    }
    #[test]
    fn exact_atomic_generation_cuts_warm_guard_and_reuse() {
        let l = layout(32, true);
        let base = payload(MAX, 1);
        let mut d = formatted(&l, base.clone());
        let mut previous = base;
        let mut cuts = 0;
        for step in 0..8 {
            let new = payload(MAX, 20 + step);
            for outcome in [
                AtomOutcome::Before,
                AtomOutcome::VolatileError,
                AtomOutcome::StableError,
                AtomOutcome::Ack,
            ] {
                let mut t = d.clone();
                let mut s = Session::open(&mut t, &l, GuardOutcome::Ack).unwrap();
                t.events.clear();
                let result = s.write(&mut t, &l, new.clone(), outcome);
                assert!(matches!(t.events.as_slice(), [Event::Atomic(_, 262144)]));
                if !matches!(outcome, AtomOutcome::Ack) {
                    assert_eq!(result, Err(Err::Io));
                    assert_eq!(s.data(&t, &l), Err(Err::Latched));
                } else {
                    assert_eq!(result, Ok(()));
                }
                let mut cold = t.clone().crash();
                let got = Session::open(&mut cold, &l, GuardOutcome::Ack)
                    .unwrap()
                    .data(&cold, &l)
                    .unwrap();
                assert_eq!(
                    got,
                    if matches!(outcome, AtomOutcome::StableError | AtomOutcome::Ack) {
                        new.clone()
                    } else {
                        previous.clone()
                    }
                );
                let mut warm = t.clone();
                assert!(matches!(
                    Session::open(&mut warm, &l, GuardOutcome::ErrorBefore),
                    Err(Err::Io)
                ));
                let mut warm_after = t.clone();
                assert!(matches!(
                    Session::open(&mut warm_after, &l, GuardOutcome::ErrorAfter),
                    Err(Err::Io)
                ));
                assert_eq!(warm_after.durable, warm_after.visible);
                let mut warm_retry = t;
                let w = Session::open(&mut warm_retry, &l, GuardOutcome::Ack).unwrap();
                let expected = if matches!(outcome, AtomOutcome::Before) {
                    previous.clone()
                } else {
                    new.clone()
                };
                assert_eq!(w.data(&warm_retry, &l).unwrap(), expected);
                let mut after = warm_retry.crash();
                assert_eq!(
                    Session::open(&mut after, &l, GuardOutcome::Ack)
                        .unwrap()
                        .data(&after, &l)
                        .unwrap(),
                    expected
                );
                cuts += 1;
            }
            let mut s = Session::open(&mut d, &l, GuardOutcome::Ack).unwrap();
            s.write(&mut d, &l, new.clone(), AtomOutcome::Ack).unwrap();
            d = d.crash();
            previous = new;
        }
        assert_eq!(cuts, 32);
    }
    #[test]
    fn atomic_corruption_valid_witness_and_stale_identity_fail_closed() {
        let l = layout(32, true);
        let mut d = formatted(&l, payload(MAX, 1));
        let mut s = Session::open(&mut d, &l, GuardOutcome::Ack).unwrap();
        s.write(&mut d, &l, payload(MAX, 9), AtomOutcome::Ack)
            .unwrap();
        let slot = s.r.slot;
        // Correct valid independent marker, corrupted acknowledged data.
        for i in 0..MAX {
            let mut t = d.clone();
            t.durable.slots[slot][(i + 1) * B + 17] ^= 1;
            assert!(header_sealed(&t.durable.slots[slot]));
            let mut t = t.crash();
            assert!(matches!(
                Session::open(&mut t, &l, GuardOutcome::Ack),
                Err(Err::Corrupt)
            ));
            assert!(t.events.is_empty());
        }
        for offset in [2, CRC_AT, (MAX + 1) * B + 17] {
            let mut t = d.clone();
            t.durable.slots[slot][offset] ^= 1;
            let mut t = t.crash();
            assert!(matches!(
                Session::open(&mut t, &l, GuardOutcome::Ack),
                Err(Err::Corrupt)
            ));
            assert!(t.events.is_empty());
        }
        for at in [16, 24, 32, 40, 64, 104, 128] {
            let mut t = d.clone();
            t.durable.slots[slot][at] ^= 1;
            seal_header(&mut t.durable.slots[slot]);
            let mut t = t.crash();
            assert!(matches!(
                Session::open(&mut t, &l, GuardOutcome::Ack),
                Err(Err::Corrupt)
            ));
            assert!(t.events.is_empty());
        }
    }
    #[test]
    fn drain_recovery_recuts_and_clean_native_handoff() {
        let l = layout(3, true);
        let old = payload(3, 1);
        let new = payload(3, 8);
        let mut d = formatted(&l, old.clone());
        let mut s = Session::open(&mut d, &l, GuardOutcome::Ack).unwrap();
        s.write(&mut d, &l, new.clone(), AtomOutcome::Ack).unwrap();
        let base = d.crash();
        let mut cuts = 0;
        // All ordinary full/torn/absent home sector outcomes while selected
        // record remains committed and mandatory. Native raw not safe yet.
        for m in 0..64 {
            let modes = (0..3).map(|i| ((m >> (2 * i)) & 3) as u8).collect();
            let mut t = base.clone();
            let mut s = Session::open(&mut t, &l, GuardOutcome::Ack).unwrap();
            assert_eq!(
                s.drain(&mut t, &l, DrainCut::HomePartial(modes)),
                Err(Err::Io)
            );
            let home_events: Vec<_> = t
                .events
                .iter()
                .filter_map(|e| {
                    if let Event::Home(i) = e {
                        Some(*i)
                    } else {
                        None
                    }
                })
                .collect();
            assert_eq!(home_events, vec![0, 1, 2]);
            let mut cold = t.crash();
            let mut r = Session::open(&mut cold, &l, GuardOutcome::Ack).unwrap();
            assert_eq!(r.data(&cold, &l).unwrap(), new);
            r.drain(&mut cold, &l, DrainCut::Clean(AtomOutcome::Ack))
                .unwrap();
            assert_eq!(cold.durable.home, new);
            assert_eq!(selected(&cold.durable, &l).unwrap().kind, Kind::Clean);
            cuts += 1;
        }
        for cut in [
            DrainCut::HomeStableError,
            DrainCut::Clean(AtomOutcome::Before),
            DrainCut::Clean(AtomOutcome::VolatileError),
            DrainCut::Clean(AtomOutcome::StableError),
            DrainCut::Clean(AtomOutcome::Ack),
        ] {
            let mut t = base.clone();
            let mut s = Session::open(&mut t, &l, GuardOutcome::Ack).unwrap();
            let r = s.drain(&mut t, &l, cut);
            let mut warm = t.clone();
            assert!(matches!(
                Session::open(&mut warm, &l, GuardOutcome::ErrorBefore),
                Err(Err::Io)
            ));
            let mut cold = t.crash();
            let mut r2 = Session::open(&mut cold, &l, GuardOutcome::Ack).unwrap();
            assert_eq!(r2.data(&cold, &l).unwrap(), new);
            r2.drain(&mut cold, &l, DrainCut::Clean(AtomOutcome::Ack))
                .unwrap();
            assert_eq!(cold.durable.home, new);
            assert_eq!(selected(&cold.durable, &l).unwrap().kind, Kind::Clean);
            let _ = r;
            cuts += 1;
        }
        assert_eq!(cuts, 69);
        // Clean private frontier makes later native DATA overwrite visible;
        // old selected bank in other slot cannot replay stale contents.
        let mut t = base;
        let mut s = Session::open(&mut t, &l, GuardOutcome::Ack).unwrap();
        s.drain(&mut t, &l, DrainCut::Clean(AtomOutcome::Ack))
            .unwrap();
        let native = payload(3, 17);
        t.home_stable(&native);
        let s = Session::open(&mut t, &l, GuardOutcome::Ack).unwrap();
        assert_eq!(s.data(&t, &l).unwrap(), native);
    }
    #[test]
    fn initialization_refuses_partial_or_nonzero_existing_format() {
        let l = layout(3, false);
        for first in [
            AtomOutcome::Before,
            AtomOutcome::VolatileError,
            AtomOutcome::StableError,
        ] {
            let mut t = Sim::new(&l, payload(3, 1));
            assert_eq!(
                init(&mut t, &l, first, AtomOutcome::Ack, GuardOutcome::Ack),
                Err(Err::Io)
            );
            assert!(matches!(
                Session::open(&mut t, &l, GuardOutcome::Ack),
                Err(Err::Corrupt)
            ));
            let mut x = t.clone();
            assert_eq!(
                init(
                    &mut x,
                    &l,
                    AtomOutcome::Ack,
                    AtomOutcome::Ack,
                    GuardOutcome::ErrorBefore
                ),
                Err(Err::Io)
            );
            init(
                &mut t,
                &l,
                AtomOutcome::Ack,
                AtomOutcome::Ack,
                GuardOutcome::Ack,
            )
            .unwrap();
            assert!(Session::open(&mut t, &l, GuardOutcome::Ack).is_ok());
            assert_eq!(
                init(
                    &mut t,
                    &l,
                    AtomOutcome::Ack,
                    AtomOutcome::Ack,
                    GuardOutcome::Ack
                ),
                Err(Err::Invalid)
            );
        }
    }
    #[test]
    fn sequence_overflow_no_io_and_guard_requires_adjacent_sealed_records() {
        let l = layout(3, false);
        let mut t = formatted(&l, payload(3, 1));
        let a = Rec {
            gen: u64::MAX,
            slot: 0,
            kind: Kind::Clean,
        }
        .encode(&l)
        .unwrap();
        let b = Rec {
            gen: u64::MAX - 1,
            slot: 1,
            kind: Kind::Clean,
        }
        .encode(&l)
        .unwrap();
        t.visible.slots = [a, b];
        t.durable = t.visible.clone();
        let mut s = Session::open(&mut t, &l, GuardOutcome::Ack).unwrap();
        t.events.clear();
        assert_eq!(
            s.write(&mut t, &l, payload(3, 2), AtomOutcome::Ack),
            Err(Err::Overflow)
        );
        assert!(t.events.is_empty());
        t.visible.slots[1] = Rec {
            gen: 2,
            slot: 1,
            kind: Kind::Clean,
        }
        .encode(&l)
        .unwrap();
        assert!(matches!(
            Session::open(&mut t, &l, GuardOutcome::Ack),
            Err(Err::Corrupt)
        ));
        assert!(t.events.is_empty());
    }
    #[test]
    fn crc_known_answer_and_atomic_event_lengths() {
        assert_eq!(crc(b"123456789"), 0xe3069283);
        let l = layout(32, true);
        let mut d = formatted(&l, payload(MAX, 1));
        let mut s = Session::open(&mut d, &l, GuardOutcome::Ack).unwrap();
        d.events.clear();
        s.write(&mut d, &l, payload(MAX, 2), AtomOutcome::Ack)
            .unwrap();
        match d.events.as_slice() {
            [Event::Atomic(slot, n)] => {
                assert_eq!(*slot, 0);
                assert_eq!(*n, 256 * 1024)
            }
            _ => panic!(),
        }
    }
}
