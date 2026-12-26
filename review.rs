//! Independent, deliberately tiny crash oracle; not an NTFS implementation or disk utility.
#![forbid(unsafe_code)]
type Block = [u8; 32];
const N: usize = 2;
const H: usize = 3;
const B: usize = 2 + N * 3; // headers, (image,image,marker) x2, then home.
type Disk = [Block; B + H + 1]; // last home block is a guard not in any write plan.
type State = [Block; H + 1];
type Writes = Vec<(usize, Block)>;
const HEADER: u32 = 0x48445233;
const COMMIT: u32 = 0x434d5433;
const VOLUME: u32 = 0x1234_cafe;

fn crc(b: impl IntoIterator<Item = u8>) -> u32 {
    let mut c = !0u32;
    for x in b {
        c ^= x as u32;
        for _ in 0..8 {
            c = (c >> 1) ^ (0x82f63b78 & (0u32.wrapping_sub(c & 1)));
        }
    }
    !c
}
fn put(b: &mut Block, i: usize, n: u32) {
    b[i..i + 4].copy_from_slice(&n.to_le_bytes());
}
fn get(b: &Block, i: usize) -> u32 {
    u32::from_le_bytes(b[i..i + 4].try_into().unwrap())
}
fn frame(kind: u32, seq: u32, a: u32, b: u32, digest: u32) -> Block {
    let mut v = [0; 32];
    for (i, n) in [kind, VOLUME, seq, a, b, digest, !seq].iter().enumerate() {
        put(&mut v, 4 * i, *n)
    }
    let ck = crc(v[..28].iter().copied());
    put(&mut v, 28, ck);
    v
}
fn valid(f: &Block, k: u32) -> bool {
    get(f, 0) == k
        && get(f, 4) == VOLUME
        && get(f, 24) == !get(f, 8)
        && get(f, 28) == crc(f[..28].iter().copied())
}
fn blank() -> Disk {
    let mut d = [[0; 32]; B + H + 1];
    d[0] = frame(HEADER, 0, 0, 0, 0);
    for a in 0..=H {
        d[B + a] = content(0, a);
    }
    d
}
fn content(s: u32, a: usize) -> Block {
    std::array::from_fn(|i| ((s * 19 + a as u32 * 37 + i as u32 * 7) % 251) as u8)
}
#[derive(Clone, Debug)]
struct Tx {
    seq: u32,
    dst: [usize; 2],
    images: [Block; 2],
}
fn tx(seq: u32, addresses: [usize; 2]) -> Tx {
    Tx {
        seq,
        dst: addresses,
        images: addresses.map(|a| content(seq, a)),
    }
}
fn slot(s: u32) -> usize {
    2 + 3 * ((s as usize - 1) % N)
}
impl Tx {
    fn payload(&self) -> Writes {
        vec![
            (slot(self.seq), self.images[0]),
            (slot(self.seq) + 1, self.images[1]),
        ]
    }
    fn marker(&self) -> Writes {
        vec![(
            slot(self.seq) + 2,
            frame(
                COMMIT,
                self.seq,
                self.dst[0] as u32,
                self.dst[1] as u32,
                crc(self.images.iter().flatten().copied()),
            ),
        )]
    }
    fn home(&self) -> Writes {
        vec![
            (B + self.dst[0], self.images[0]),
            (B + self.dst[1], self.images[1]),
        ]
    }
    fn retire(&self) -> Writes {
        vec![(self.seq as usize % 2, frame(HEADER, self.seq, 0, 0, 0))]
    }
}
fn apply(d: &mut Disk, w: &Writes) {
    for (a, b) in w {
        d[*a] = *b
    }
}
fn tail(d: &Disk) -> Result<u32, &'static str> {
    d[..2]
        .iter()
        .filter(|h| valid(h, HEADER))
        .map(|h| get(h, 8))
        .max()
        .ok_or("no durable tail")
}
fn pending(d: &Disk) -> Result<Vec<Tx>, &'static str> {
    let t = tail(d)?;
    let mut out = Vec::new();
    let mut gap = false;
    // Inspect EVERY physical marker, not only the expected seqs. Under a stale
    // tail an entire newer modulo-window could otherwise masquerade as empty.
    for i in 0..N {
        let marker = &d[2 + 3 * i + 2];
        if !valid(marker, COMMIT) {
            continue;
        }
        let seq = get(marker, 8);
        if seq == 0 || slot(seq) != 2 + 3 * i || (seq > t && seq - t > N as u32) {
            return Err("marker outside selected tail window");
        }
    }
    for delta in 1..=N as u32 {
        let s = t.checked_add(delta).ok_or("sequence exhausted")?;
        let i = slot(s);
        let m = &d[i + 2];
        if !valid(m, COMMIT) || get(m, 8) != s {
            gap = true;
            continue;
        }
        if gap {
            return Err("valid commit beyond uncommitted gap");
        }
        let dst = [get(m, 12) as usize, get(m, 16) as usize];
        if dst[0] >= H || dst[1] >= H || dst[0] == dst[1] {
            return Err("invalid destinations");
        }
        let images = [d[i], d[i + 1]];
        if crc(images.iter().flatten().copied()) != get(m, 20) {
            return Err("committed payload damaged");
        }
        out.push(Tx {
            seq: s,
            dst,
            images,
        })
    }
    Ok(out)
}
fn physical(d: &Disk) -> State {
    std::array::from_fn(|i| d[B + i])
}
fn recover(d: &Disk) -> Result<State, &'static str> {
    // Validate before applying anything; ascending replay; guard is verified with the state.
    let mut rebuilt = physical(d);
    for t in pending(d)? {
        for i in 0..2 {
            rebuilt[t.dst[i]] = t.images[i]
        }
    }
    Ok(rebuilt)
}
// Reference: only submitted request list and their application bytes; no parser, disk, slot or journal IDs.
fn oracle(txs: &[Tx]) -> State {
    let mut end = std::array::from_fn(|a| content(0, a));
    for t in txs {
        for (&a, &b) in t.dst.iter().zip(&t.images) {
            end[a] = b;
        }
    }
    end
}
// Each in-flight block independently persists any subset of its four 8-byte pieces in either order.
// Unique destinations within a batch. All previous successful barriers are given as stable input.
fn cuts(d: &Disk, w: &Writes, mut f: impl FnMut(&Disk)) -> usize {
    assert!(w.len() <= 3);
    for i in 0..w.len() {
        assert!(w[..i].iter().all(|(a, _)| *a != w[i].0));
    }
    let n = 1usize << (4 * w.len());
    for mask in 0..n {
        let mut cut = *d;
        for (i, (a, b)) in w.iter().enumerate() {
            for k in 0..4 {
                if mask & (1 << (4 * i + k)) != 0 {
                    cut[*a][8 * k..8 * k + 8].copy_from_slice(&b[8 * k..8 * k + 8]);
                }
            }
        }
        f(&cut);
    }
    n
}
fn all_committed(d: &mut Disk, t: &Tx) {
    apply(d, &t.payload());
    apply(d, &t.marker());
}
fn witness(d: &Disk, expected: &State) -> Option<&'static str> {
    match recover(d) {
        Err(e) => Some(e),
        Ok(state) if &state != expected => Some("wrong recovered data"),
        _ => None,
    }
}

#[test]
fn legal_protocol_all_fragment_subsets_with_repeated_recovery() {
    // Includes two overlapping writes pending, wrap, and power loss during recovery itself.
    let mut d = blank();
    let mut done = Vec::<Tx>::new();
    let mut counted = 0usize;
    let mut after_restart = 0usize;
    let trial = |d: &Disk, w: &Writes, before: &State, after: Option<&State>, again: &mut usize| {
        cuts(d, w, |cut| {
            let state = recover(cut).expect("normal power cut must be recoverable");
            assert!(state == *before || after == Some(&state));
            // Cut recovery before tail update and while publishing it, then restart.
            let mut r = *cut;
            for t in pending(cut).unwrap() {
                *again += cuts(&r, &t.home(), |r2| assert_eq!(recover(r2), Ok(state)));
                apply(&mut r, &t.home());
                *again += cuts(&r, &t.retire(), |r2| assert_eq!(recover(r2), Ok(state)));
                apply(&mut r, &t.retire());
            }
            assert_eq!(recover(&r), Ok(state));
            assert_eq!(physical(&r), state);
        })
    };
    for s in 1..=5 {
        // Synchronous scheduler only. Reserve checks the *durable* tail, not callback completion.
        if s - 1 - tail(&d).unwrap() == N as u32 {
            let retire = done[tail(&d).unwrap() as usize].clone();
            let expected = oracle(&done);
            for w in [retire.home(), retire.retire()] {
                counted += trial(&d, &w, &expected, None, &mut after_restart);
                apply(&mut d, &w)
            }
        }
        let addr = match s % 3 {
            0 => [0, 2],
            1 => [0, 1],
            _ => [1, 2],
        };
        let t = tx(s, addr);
        let old = oracle(&done);
        done.push(t.clone());
        let new = oracle(&done);
        counted += trial(&d, &t.payload(), &old, None, &mut after_restart);
        apply(&mut d, &t.payload());
        counted += trial(&d, &t.marker(), &old, Some(&new), &mut after_restart);
        apply(&mut d, &t.marker());
        // ACK after completed marker flush and read publication.
        assert_eq!(recover(&d), Ok(new));
        assert_eq!(read_overlay(&d, &pending(&d).unwrap()), new);
    }
    println!("normal first crash cuts={counted}; additional recovery crash cuts={after_restart}");
}
fn read_overlay(d: &Disk, pending: &[Tx]) -> State {
    std::array::from_fn(|a| {
        pending
            .iter()
            .rev()
            .find_map(|t| t.dst.iter().position(|v| *v == a).map(|p| t.images[p]))
            .unwrap_or(d[B + a])
    })
}
#[test]
fn negative_controls_detect_broken_protocols() {
    let a = tx(1, [0, 1]);
    let b = tx(2, [1, 2]);
    let init = blank();
    let old = oracle(&[]);
    let new = oracle(std::slice::from_ref(&a));
    // M1: home dirtied before any commit; an unacked write may survive completely, never mixed.
    let mut mixed = 0;
    cuts(&init, &a.home(), |d| {
        let v = recover(d).unwrap();
        if v != old && v != new {
            mixed += 1
        }
    });
    assert!(mixed > 0);
    // M2: unchecked/premature ACK (combined payload and marker with no persistence edge).
    let mut reordered = 0;
    let mut w = a.payload();
    w.extend(a.marker());
    cuts(&init, &w, |d| {
        if valid(&d[slot(1) + 2], COMMIT) && recover(d).is_err() {
            reordered += 1
        }
    });
    assert!(reordered > 0);
    // M3: tail published before home durable; neither independent headers nor record CRC can save ACK.
    let mut d = init;
    all_committed(&mut d, &a);
    apply(&mut d, &a.retire());
    assert_eq!(witness(&d, &new), Some("wrong recovered data"));
    // M4: stale direct read & discard overlay entry when older checkpoint finishes.
    d = init;
    all_committed(&mut d, &a);
    all_committed(&mut d, &b);
    let ab = oracle(&[a.clone(), b.clone()]);
    assert_ne!(physical(&d), ab);
    apply(&mut d, &a.home());
    apply(&mut d, &a.retire());
    assert_eq!(read_overlay(&d, std::slice::from_ref(&b)), ab);
    assert_ne!(
        d[B + 1],
        ab[1],
        "an unconditional per-block removal is stale"
    );
    // M5: partial RMW prepared from home instead of latest overlay loses committed bytes after crash.
    let mut partial = tx(3, [0, 2]);
    partial.images[1] = ab[2];
    partial.images[1][11] ^= 0x40;
    let mut broken = partial.clone();
    broken.images[1] = d[B + 2];
    broken.images[1][11] ^= 0x40;
    let abc = oracle(&[a.clone(), b.clone(), partial.clone()]);
    let mut correct = d;
    all_committed(&mut correct, &partial);
    assert_eq!(recover(&correct), Ok(abc));
    all_committed(&mut d, &broken);
    assert_eq!(witness(&d, &abc), Some("wrong recovered data"));
    println!(
        "negative controls: precommit home mixed={mixed}; commit-before-payload damaged={reordered}"
    );
}
#[test]
fn checkpoint_completion_order_and_reclaim_counterexamples() {
    let a = tx(1, [0, 1]);
    let b = tx(2, [1, 2]);
    let c = tx(3, [0, 1]);
    let mut d = blank();
    all_committed(&mut d, &a);
    all_committed(&mut d, &b);
    let ab = oracle(&[a.clone(), b.clone()]);
    // M6: overlapped home operations persisted newest then oldest, then trim both.
    let mut unordered = d;
    apply(&mut unordered, &b.home());
    apply(&mut unordered, &a.home());
    apply(&mut unordered, &a.retire());
    apply(&mut unordered, &b.retire());
    assert_eq!(witness(&unordered, &ab), Some("wrong recovered data"));
    // M7: reuse even one fragment from a live slot; physical changed though volatile queue had room.
    let original = d;
    let s = 3;
    let used = s - 1 - tail(&d).unwrap();
    assert_eq!(used as usize, N);
    // A real admission must decline prior to staging payload writes; contents unchanged.
    let admit = |d: &mut Disk, t: &Tx| -> Result<(), &'static str> {
        if t.seq - 1 - tail(d)? >= N as u32 {
            return Err("full");
        }
        all_committed(d, t);
        Ok(())
    };
    assert_eq!(admit(&mut d, &c), Err("full"));
    assert_eq!(d, original);
    apply(&mut d, &c.payload());
    assert!(recover(&d).is_err());
    // M8: highest valid header can only prevent a torn *current* supersession, not later bitrot.
    d = original;
    apply(&mut d, &a.home());
    apply(&mut d, &a.retire());
    all_committed(&mut d, &c);
    assert_eq!(recover(&d), Ok(oracle(&[a.clone(), b.clone(), c.clone()])));
    d[1][0] ^= 1;
    assert!(
        recover(&d).is_err(),
        "gap must not silently eat a valid later tx"
    );
    // M9: shared checkpoint retires both, overwrites both slots, then *later*
    // independent media error destroys newest header. Old tail sees seq3/4
    // outside [1,2]; detecting it requires inspecting every physical marker.
    d = original;
    apply(&mut d, &a.home());
    apply(&mut d, &b.home());
    d[1] = frame(HEADER, 2, 0, 0, 0); // alternate to durable header0(tail0)
    let fourth = tx(4, [1, 2]);
    all_committed(&mut d, &c);
    all_committed(&mut d, &fourth);
    d[1][0] ^= 1;
    assert_eq!(recover(&d), Err("marker outside selected tail window"));
}
#[test]
fn damaged_ack_marker_cannot_be_distinguished_from_torn_unacked_tail() {
    let a = tx(1, [0, 1]);
    let mut d = blank();
    apply(&mut d, &a.payload());
    let unacked = d;
    all_committed(&mut d, &a);
    // Precisely the same bytes could result from a later silent block loss after ACK.
    d[slot(1) + 2] = [0; 32];
    assert_eq!(d, unacked);
    assert_eq!(recover(&d), Ok(oracle(&[])));
}
#[test]
fn crc32c_standard_vector_and_wrong_volume() {
    assert_eq!(crc(*b"123456789"), 0xe306_9283);
    let mut f = frame(COMMIT, 2, 0, 1, 93);
    f[4] ^= 1;
    assert!(!valid(&f, COMMIT));
}
