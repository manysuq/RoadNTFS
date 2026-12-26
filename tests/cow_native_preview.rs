// SPDX-License-Identifier: GPL-2.0-only
//! Native NTFS format translation, *tests only*. No disk-write or kernel
//! entrypoint: read fixture bytes, construct exact raw MFT page images in
//! RAM and validate the metadata/data mapping before and after each swap.
use super::*;
use std::collections::BTreeMap;

const B: usize = 4096;
const SIZE: usize = 128 * 1024;
type Pages = BTreeMap<u64, Vec<u8>>;

struct Owner {
    n: u64,
    seq: u16,
    header: Vec<u8>,
    other_attrs: Vec<Vec<u8>>,
    data: Vec<u8>,
    runs: Vec<Run>,
    content: Vec<u8>,
}

fn context(image: &mut Vec<u8>) -> *mut c_void {
    (image as *mut Vec<u8>).cast()
}
fn checked_open(image: &mut Vec<u8>) -> Volume {
    let len = image.len() as u64;
    let ctx = context(image);
    let mut scratch = vec![0; MAX_RECORD];
    let v = Volume::open(ctx, len, &mut scratch).unwrap();
    assert_eq!(v.geometry.cluster, B as u64);
    assert_eq!(v.geometry.sector, 512);
    assert_eq!(v.geometry.record_size, 1024);
    assert!(!v.requires_ro());
    let mut mft = vec![0; MAX_RECORD];
    let mut bitmap = vec![0; MAX_RECORD];
    namespace::metadata_audit::prove(&v, ctx, None, &mut mft, &mut bitmap, &mut scratch).unwrap();
    v
}

fn owner(v: &Volume, ctx: *mut c_void, n: u64) -> Owner {
    let mut scratch = vec![0; MAX_RECORD];
    let mut aux = vec![0; MAX_RECORD];
    let record = v.record(ctx, n, &mut scratch).unwrap();
    assert_eq!(u16_at(record, 22).unwrap(), 1);
    assert_eq!(u64_at(record, 32).unwrap(), 0);
    assert_eq!(record_nlink(record).unwrap(), 1);
    let seq = info(record).unwrap().sequence;
    assert_ne!(seq, 0);
    assert!(n >= 16);
    let mut mask = 0u8;
    let mut other_attrs = Vec::new();
    let mut data = Vec::new();
    visit(record, |attr| {
        assert!(!attr.named && attr.flags == 0);
        let bit = match attr.kind {
            0x10 => 1,
            FILE_NAME => 2,
            0x50 => 4, // resident native security descriptor (unaltered)
            DATA => 8,
            0xd0 => 16, // resident native EA info (unaltered)
            0xe0 => 32, // resident native EA tuple (unaltered)
            _ => panic!("unsupported preview attr {:x}", attr.kind),
        };
        assert_eq!(mask & bit, 0);
        mask |= bit;
        if bit == 8 {
            assert!(!attr.resident);
            assert_eq!(u64_at(attr.raw, 16)?, 0);
            assert_eq!(u16_at(attr.raw, 32)?, 64);
            assert_eq!(u16_at(attr.raw, 34)?, 0);
            for off in [40, 48, 56] {
                assert_eq!(u64_at(attr.raw, off)?, SIZE as u64);
            }
            data.extend_from_slice(attr.raw);
        } else {
            assert!(attr.resident);
            // Preserve FILE_NAME duplicate bytes exactly. The native
            // ntfscp fixture leaves its duplicate logical size at 0,
            // while authoritative DATA size is correct. Native ntfs3
            // target has the updated duplicate. Neither is rewritten
            // by this same-size exchange preview.
            if bit == 2 {
                let b = attr.value()?;
                assert_eq!(u64_at(b, 40)?, SIZE as u64);
                assert!([0, SIZE as u64].contains(&u64_at(b, 48)?));
            }
            other_attrs.push(attr.raw.to_vec());
        }
        Ok(())
    }).unwrap();
    assert_eq!(mask & 11, 11);
    assert!(mask & 48 == 0 || mask & 48 == 48);

    // Bytes in fixed header other than used-size and the USA array are
    // immutable, including LSN, sequence, flags, link count, instance.
    let usa = u16_at(record, 4).unwrap() as usize;
    let attrs = u16_at(record, 20).unwrap() as usize;
    assert!(usa >= 42 && attrs >= usa + 6);
    let mut header = record[..attrs].to_vec();
    header[24..28].fill(0);
    header[usa..usa + 6].fill(0);

    let f = FileMapping::from_record(v, seq, record, &mut aux).unwrap();
    assert_eq!(f.size, SIZE as u64);
    assert_eq!(f.initialized, SIZE as u64);
    assert_eq!(f.runs.covered, SIZE as u64);
    assert!(!f.listed && f.resident_len.is_none() && f.compression_unit == 0);
    assert!(f.runs.all().unwrap().iter().all(|r| r.disk != SPARSE));
    verify_write_mapping(v, ctx, n, seq, &f, &mut scratch, &mut aux).unwrap();
    let mut content = vec![0; SIZE];
    f.runs.read(ctx, v.geometry, 0, &mut content).unwrap();
    Owner { n, seq, header, other_attrs, data, runs: f.runs.all().unwrap().to_vec(), content }
}

// Donor and destination have exactly equal allocation/logical/init
// geometry. Change only destination mapping pairs and attr length, retain
// its header and instance. Move the checked tail (including terminator).
// This is an in-memory preview, not a production kernel helper.
fn replace_pairs(record: &mut [u8], own: &Owner, donor: &Owner) {
    fixup(record).unwrap();
    assert_eq!(u16_at(record, 16).unwrap(), own.seq);
    let old = data_attr(record).unwrap().unwrap();
    assert_eq!(old.raw, own.data);
    assert_eq!(&own.data[16..64], &donor.data[16..64]);
    let at = old.raw.as_ptr() as usize - record.as_ptr() as usize;
    let used = u32_at(record, 24).unwrap() as usize;
    let allocated = u32_at(record, 28).unwrap() as usize;
    let old_end = at + own.data.len();
    let new_end = at + donor.data.len();
    let new_used = used - own.data.len() + donor.data.len();
    assert!(old_end <= used && used <= allocated && allocated == record.len());
    assert!(new_used <= allocated && new_end <= new_used);
    record.copy_within(old_end..used, new_end);
    if new_used < used {
        record[new_used..used].fill(0);
    }
    record[at..at + 64].copy_from_slice(&own.data[..64]);
    record[at + 4..at + 8].copy_from_slice(&(donor.data.len() as u32).to_le_bytes());
    record[at + 64..new_end].copy_from_slice(&donor.data[64..]);
    record[24..28].copy_from_slice(&(new_used as u32).to_le_bytes());
    seal_usa(record).unwrap();
}

fn page_snapshot(image: &[u8], v: &Volume, a: &Owner, b: &Owner) -> Pages {
    let mut p = Pages::new();
    for n in [a.n, b.n] {
        let loc = mft_block(v, n).unwrap();
        p.entry(loc.disk).or_insert_with(|| image[loc.disk as usize..loc.disk as usize + B].to_vec());
    }
    p
}

fn postimages(v: &Volume, old: &Pages, a: &Owner, b: &Owner) -> Pages {
    assert_ne!(a.n, b.n);
    let mut new = old.clone();
    for (own, donor) in [(a, b), (b, a)] {
        let loc = mft_block(v, own.n).unwrap();
        let raw = new.get_mut(&loc.disk).unwrap();
        replace_pairs(block_record(v, loc, raw).unwrap(), own, donor);
    }
    new
}

fn patch_ram(image: &mut [u8], pages: &Pages) {
    for (&at, raw) in pages {
        image[at as usize..at as usize + B].copy_from_slice(raw);
    }
}
fn check_unrelated_bytes(old: &[u8], new: &[u8], pages: &Pages) {
    assert_eq!(old.len(), new.len());
    for (i, (a, b)) in old.chunks(B).zip(new.chunks(B)).enumerate() {
        if let Some(p) = pages.get(&((i * B) as u64)) {
            assert_eq!(b, p);
        } else {
            assert_eq!(a, b, "unexpected changed page {i}");
        }
    }
}
fn check_record_neighbors(v: &Volume, old: &Pages, new: &Pages, a: &Owner, b: &Owner) {
    let loc_a = mft_block(v, a.n).unwrap();
    let loc_b = mft_block(v, b.n).unwrap();
    for (&disk, before) in old {
        let after = new.get(&disk).unwrap();
        for i in (0..B).step_by(v.geometry.record_size) {
            if (disk, i) == (loc_a.disk, loc_a.inner) || (disk, i) == (loc_b.disk, loc_b.inner) {
                continue;
            }
            assert_eq!(&before[i..i+v.geometry.record_size], &after[i..i+v.geometry.record_size]);
        }
    }
}
fn verify_exchanged(a: &Owner, old: &Owner, donor: &Owner) {
    assert_eq!((a.n, a.seq), (old.n, old.seq));
    assert_eq!(a.header, old.header);
    assert_eq!(a.other_attrs, old.other_attrs);
    assert_eq!(&a.data[..4], &old.data[..4]);
    assert_eq!(&a.data[8..64], &old.data[8..64]);
    assert_eq!(&a.data[64..], &donor.data[64..]);
    assert!(a.runs == donor.runs);
    assert_eq!(a.content, donor.content);
}


// Deliberately separate tiny read-only oracle: literal NTFS 1024B/4K
// geometry; read boot MFT LCN, independently undo USA, decode signed
// mapping pairs and read the actual physical data. No production parser
// helpers are called by this oracle. Input is the ordinary in-memory image.
fn ind16(b: &[u8], o: usize) -> usize {
    u16::from_le_bytes(b[o..o+2].try_into().unwrap()) as usize
}
fn ind32(b: &[u8], o: usize) -> usize {
    u32::from_le_bytes(b[o..o+4].try_into().unwrap()) as usize
}
fn ind64(b: &[u8], o: usize) -> usize {
    u64::from_le_bytes(b[o..o+8].try_into().unwrap()) as usize
}
fn ind_record(image: &[u8], disk: usize) -> Vec<u8> {
    let mut r = image[disk..disk+1024].to_vec();
    assert_eq!(&r[..4], b"FILE");
    let usa = ind16(&r, 4);
    assert_eq!(ind16(&r, 6), 3);
    for i in 1..=2 {
        let marker = ind16(&r, usa);
        let trailer = i * 512 - 2;
        assert_eq!(ind16(&r, trailer), marker);
        let fixed = (ind16(&r, usa+i*2) as u16).to_le_bytes();
        r[trailer..trailer+2].copy_from_slice(&fixed);
    }
    r
}
fn ind_runs(r: &[u8]) -> (Vec<(usize, usize, usize)>, usize) {
    let mut p = ind16(r, 20);
    while ind32(r, p) != 0xffffffff {
        let n = ind32(r, p+4);
        assert!(n >= 24 && p+n <= ind32(r, 24));
        if ind32(r, p) == 0x80 && r[p+9] == 0 {
            assert_eq!(r[p+8], 1);
            let mut k = p+ind16(r,p+32);
            let mut lcn: i64 = 0;
            let mut logical = 0usize;
            let mut out = Vec::new();
            while r[k] != 0 {
                let (nb, ob) = ((r[k]&15) as usize, (r[k]>>4) as usize);
                assert!((1..=8).contains(&nb) && (1..=8).contains(&ob));
                k += 1;
                let mut count = 0usize;
                for i in 0..nb {
                    count |= (r[k+i] as usize) << (8*i);
                }
                k += nb;
                let mut ext = [if r[k+ob-1]&128 != 0 {255} else {0};8];
                ext[..ob].copy_from_slice(&r[k..k+ob]);
                k += ob;
                lcn += i64::from_le_bytes(ext);
                assert!(lcn > 0 && count > 0 && k <= p+n);
                out.push((logical,lcn as usize*4096,count*4096));
                logical += count*4096;
            }
            assert_eq!(logical, ind64(r,p+40));
            return (out,ind64(r,p+48));
        }
        p += n;
    }
    panic!("independent DATA not found");
}
fn independent_owner_read(image: &[u8], n: u64, donor: &Owner) {
    assert_eq!(&image[3..11],b"NTFS    ");
    assert_eq!(ind16(image,11)*image[13] as usize,4096);
    let mft = ind_record(image,ind64(image,48)*4096);
    let (runs, _) = ind_runs(&mft);
    let logical = n as usize*1024;
    let (off,disk,_)=runs.into_iter()
        .find(|&(o,_,len)| o<=logical && logical+1024<=o+len).unwrap();
    let r = ind_record(image,disk+logical-off);
    let (runs, sz) = ind_runs(&r);
    let expected: Vec<_> = donor.runs.iter()
        .map(|r|(r.logical as usize,r.disk as usize,r.bytes as usize)).collect();
    assert_eq!(runs,expected);
    assert_eq!(sz,SIZE);
    let mut data = Vec::new();
    for (_,disk,len) in runs { data.extend_from_slice(&image[disk..disk+len]); }
    assert_eq!(data, donor.content);
}

fn swap_test(image: &mut Vec<u8>, first: u64, second: u64, same_block: bool) {
    let v = checked_open(image);
    let ctx = context(image);
    let a = owner(&v, ctx, first);
    let b = owner(&v, ctx, second);
    let old = page_snapshot(image, &v, &a, &b);
    assert_eq!(old.len(), if same_block { 1 } else { 2 });
    let new = postimages(&v, &old, &a, &b);
    check_record_neighbors(&v, &old, &new, &a, &b);

    if !same_block {
        // Ordinary interrupted checkpoint: only first MFT page reached
        // home, even with valid USA. It must not be trusted as the new
        // native map. Both exact before images are required to recover.
        let mut interrupted = image.clone();
        let (&first_disk, one) = new.iter().next().unwrap();
        interrupted[first_disk as usize..first_disk as usize+B].copy_from_slice(one);
        let ctx = context(&mut interrupted);
        let mut temp = vec![0; MAX_RECORD];
        let mut aux = vec![0; MAX_RECORD];
        let f = FileMapping::new(&v, ctx, first, a.seq, &mut temp, &mut aux).unwrap();
        assert_eq!(verify_write_mapping(&v, ctx, first, a.seq, &f, &mut temp, &mut aux), Err(EUCLEAN));
        patch_ram(&mut interrupted, &old);
        assert_eq!(&interrupted[..], &image[..]);
        let recovered = checked_open(&mut interrupted);
        let restored = owner(&recovered, context(&mut interrupted), first);
        verify_exchanged(&restored, &a, &a);
    }

    let before = image.clone();
    patch_ram(image, &new);
    check_unrelated_bytes(&before, image, &new);
    let v = checked_open(image);
    let ctx = context(image);
    let aa = owner(&v, ctx, first);
    let bb = owner(&v, ctx, second);
    verify_exchanged(&aa, &a, &b);
    verify_exchanged(&bb, &b, &a);
    independent_owner_read(image, first, &b);
    independent_owner_read(image, second, &a);
    println!("RAM_NATIVE_SWAP records={first},{second} pages={} runs={}->{} / {}->{} attr_bytes={}->{} / {}->{}",
        new.len(), a.runs.len(), aa.runs.len(), b.runs.len(), bb.runs.len(),
        a.data.len(), aa.data.len(), b.data.len(), bb.data.len());
}

#[test]
fn same_native_mft_page_exchange_preserves_neighbors_and_pool_history() {
    let mut image = fs::read("tmp/native-cow-fixtures/contig.img").unwrap();
    swap_test(&mut image, 64, 65, true);
    swap_test(&mut image, 64, 66, true);
    swap_test(&mut image, 64, 65, true);
}

#[test]
fn distinct_native_pages_fragmented_to_contiguous_and_back() {
    let mut image = fs::read("tmp/native-cow-fixtures/fragmented.img").unwrap();
    let v = checked_open(&mut image);
    let ctx = context(&mut image);
    assert_eq!(owner(&v, ctx, 36).runs.len(), 32);
    assert_eq!(owner(&v, ctx, 64).runs.len(), 1);
    swap_test(&mut image, 36, 64, false);
    swap_test(&mut image, 36, 65, false);
    swap_test(&mut image, 36, 64, false);
}

fn volume_flags(raw: &mut [u8]) -> u16 {
    fixup(raw).unwrap();
    let mut flags = None;
    visit(raw, |a| {
        if a.kind == VOLUME_INFORMATION {
            assert!(flags.is_none());
            assert_eq!(bytes(a.value()?, 8, 2)?, &[3, 1]);
            flags = Some(u16_at(a.value()?, 10)?);
        }
        Ok(())
    }).unwrap();
    flags.unwrap()
}

#[test]
fn construct_primary_and_mirror_dirty_postimages_ram_only() {
    for name in ["contig", "fragmented"] {
        let mut image = fs::read(format!("tmp/native-cow-fixtures/{name}.img")).unwrap();
        let v = checked_open(&mut image);
        let ctx = context(&mut image);
        let mut r = vec![0; MAX_RECORD];
        let m = v.record(ctx, 1, &mut r).unwrap();
        let a = data_attr(m).unwrap().unwrap();
        let (mirror_runs, sz, init) = a.nonresident(v.geometry, false).unwrap();
        assert_eq!((sz, init), (B as u64, B as u64));
        let base = u64_at(&image, 56).unwrap() * B as u64;
        assert_eq!(mirror_runs.all().unwrap().len(), 1);
        assert_eq!(mirror_runs.all().unwrap()[0].disk, base);
        assert_eq!(mirror_runs.covered, B as u64);
        let mut pages = Pages::new();
        let primary = mft_block(&v, 3).unwrap();
        let mirror = MftBlock { disk: base, inner: 3 * v.geometry.record_size };
        assert_ne!(primary.disk, mirror.disk);
        assert_eq!(primary.inner, mirror.inner);
        for loc in [primary, mirror] {
            let at = loc.disk as usize;
            let mut raw = image[at..at+B].to_vec();
            let inner = loc.inner;
            let mut check = block_record(&v, loc, &mut raw).unwrap().to_vec();
            assert_eq!(volume_flags(&mut check), 0);
            let mut work = raw.clone();
            set_dirty_record(&v, loc, &mut work).unwrap();
            let loc = MftBlock { disk: at as u64, inner };
            let mut fixed = block_record(&v, loc, &mut work).unwrap().to_vec();
            assert_eq!(volume_flags(&mut fixed), 1);
            assert_eq!(&raw[..inner], &work[..inner]);
            assert_eq!(&raw[inner+v.geometry.record_size..], &work[inner+v.geometry.record_size..]);
            pages.insert(at as u64, work);
        }
        let before = image.clone();
        patch_ram(&mut image, &pages);
        check_unrelated_bytes(&before, &image, &pages);
        let len = image.len() as u64;
        let ctx = context(&mut image);
        assert!(matches!(Volume::open(ctx, len, &mut r), Err(EUCLEAN)));
        assert!(Volume::open_mode(ctx, len, &mut r, true).is_ok());
        // Restore exact clean preimage in RAM; not a persistence protocol.
        image.copy_from_slice(&before);
        checked_open(&mut image);
        println!("RAM_NATIVE_DIRTY {name} primary={} mirror={base}, exact two pages, ordinary open refuses dirty",
            mft_block(&v, 3).unwrap().disk);
    }
}
