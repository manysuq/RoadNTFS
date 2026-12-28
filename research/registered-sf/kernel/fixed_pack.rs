// SPDX-License-Identifier: GPL-2.0-only
//! Bounded exact stripe dictionary for registered fixed OLD+NEW bodies.
//! No external dictionary, allocation, compression ratio assumption or
//! hash-as-equality. Only a strictly shorter physical bank is selected.
const PAGE: usize = 4096;
const STRIPE: usize = 256;
const HEAD: usize = 16;
const MAX: usize = 8 * PAGE;
const TABLE: usize = 256;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum Error {
    Shape,
    Canonical,
}
fn raw_shape(n: usize) -> bool {
    n >= 2 * PAGE && n <= MAX && n % (2 * PAGE) == 0
}
fn padded(n: usize) -> usize {
    (n + PAGE - 1) & !(PAGE - 1)
}
// Hash is only a bounded probe accelerator. Exact stripe equality is
// always compared byte for byte, including on purpose-built collisions.
fn probe(s: &[u8]) -> usize {
    let mut h = 0x9e37_79b9_7f4a_7c15u64;
    for off in [0, 64, 128, 192, 248] {
        let w = u64::from_le_bytes([s[off],s[off+1],s[off+2],s[off+3],s[off+4],s[off+5],s[off+6],s[off+7]]);
        h = (h.rotate_left(13) ^ w).wrapping_mul(0xbf58_476d_1ce4_e5b9);
    }
    ((h ^ (h >> 32)) as usize) & (TABLE - 1)
}

pub(crate) fn encode(input: &[u8], out: &mut [u8]) -> Result<usize, Error> {
    let raw = input.len();
    if !raw_shape(raw) || out.len() != raw {
        return Err(Error::Shape);
    }
    let stripes = raw / STRIPE;
    let start = HEAD + stripes;
    let mut slots = [0u8; TABLE]; // dictionary index + 1
    let mut unique = 0usize;
    for (i, stripe) in input.chunks_exact(STRIPE).enumerate() {
        let mut h = probe(stripe);
        let id = loop {
            let item = slots[h];
            if item == 0 {
                // Incompressible bodies fall back early. A shorter byte
                // stream that still occupies the same pages is not chosen.
                let at = start + unique * STRIPE;
                if at + STRIPE > raw - PAGE {
                    return Ok(0);
                }
                out[at..at + STRIPE].copy_from_slice(stripe);
                slots[h] = (unique + 1) as u8;
                unique += 1;
                break unique - 1;
            }
            let at = start + (item as usize - 1) * STRIPE;
            if &out[at..at + STRIPE] == stripe {
                break item as usize - 1;
            }
            h = (h + 1) & (TABLE - 1);
        };
        out[HEAD + i] = id as u8;
    }
    let used = start + unique * STRIPE;
    out[..4].copy_from_slice(b"FPC1");
    out[4..8].copy_from_slice(&(used as u32).to_le_bytes());
    out[8..10].copy_from_slice(&(stripes as u16).to_le_bytes());
    out[10..12].copy_from_slice(&(unique as u16).to_le_bytes());
    out[12..HEAD].fill(0);
    out[used..padded(used)].fill(0);
    Ok(used)
}

// The decoder accepts only the unique first-use ordered dictionary and
// zero physical padding. This checks canonical exact encoding without
// a second scratch allocation or trusting a compressed pointer.
fn walk(input: &[u8], used: usize, raw: usize, mut visit: impl FnMut(usize,&[u8])->Result<(),Error>) -> Result<(), Error> {
    if !raw_shape(raw) || used < HEAD || used > raw - PAGE || input.len() != padded(used) {
        return Err(Error::Shape);
    }
    let n = raw/STRIPE;
    let basis = HEAD+n;
    if &input[..4] != b"FPC1" ||
       u32::from_le_bytes([input[4],input[5],input[6],input[7]]) as usize != used ||
       u16::from_le_bytes([input[8],input[9]]) as usize != n ||
       input[12..HEAD].iter().any(|&v|v!=0) ||
       input[used..].iter().any(|&v|v!=0) {
        return Err(Error::Canonical);
    }
    let unique = u16::from_le_bytes([input[10],input[11]]) as usize;
    if unique == 0 || unique > n || basis + unique*STRIPE != used {
        return Err(Error::Canonical);
    }
    let mut slots = [0u8; TABLE];
    for id in 0..unique {
        let at=basis+id*STRIPE;
        let stripe=&input[at..at+STRIPE];
        let mut h=probe(stripe);
        loop {
            let item=slots[h];
            if item==0 {
                slots[h]=(id+1) as u8;
                break;
            }
            let old=basis+(item as usize-1)*STRIPE;
            if &input[old..old+STRIPE]==stripe {
                return Err(Error::Canonical);
            }
            h=(h+1)&(TABLE-1);
        }
    }
    // A reference can reuse a previous dictionary entry or consume the
    // next new one, never skip or leave an unused entry.
    let mut next=0usize;
    for i in 0..n {
        let id=input[HEAD+i] as usize;
        if id>=unique || id>next {
            return Err(Error::Canonical);
        }
        if id==next {next+=1;}
        let at=basis+id*STRIPE;
        visit(i,&input[at..at+STRIPE])?;
    }
    if next!=unique {return Err(Error::Canonical);}
    Ok(())
}

pub(crate) fn decode(input: &[u8], used: usize, out: &mut [u8]) -> Result<(), Error> {
    walk(input,used,out.len(),|i,stripe|{
        out[i*STRIPE..(i+1)*STRIPE].copy_from_slice(stripe);Ok(())
    })
}
pub(crate) fn verify(input: &[u8], used: usize, raw: &[u8]) -> Result<(), Error> {
    walk(input,used,raw.len(),|i,stripe|{
        if &raw[i*STRIPE..(i+1)*STRIPE]==stripe {Ok(())}else{Err(Error::Canonical)}
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn exact_repetitions_all_geometries() {
        for pages in [2,4,6,8] {
            let n=pages*PAGE;
            let mut inb=vec![0u8;n];
            for (p,page) in inb.chunks_exact_mut(PAGE).enumerate() {
                for (i,x) in page.iter_mut().enumerate(){*x=(p*29+i*5)as u8;}
            }
            let mut packed=vec![0x55;n];let mut out=vec![0xcc;n];
            let used=encode(&inb,&mut packed).unwrap();
            assert!(used>0&&padded(used)==PAGE);
            verify(&packed[..padded(used)],used,&inb).unwrap();
            decode(&packed[..padded(used)],used,&mut out).unwrap();assert_eq!(out,inb);
        }
    }
    #[test]
    fn incompressible_fallback() {
        for pages in [2,4,6,8] {
            let n=pages*PAGE;let mut inb=vec![0u8;n];let mut s=0x9e37_79b9_7f4a_7c15u64;
            for stripe in inb.chunks_exact_mut(8) {
                s^=s<<13;s^=s>>7;s^=s<<17;
                stripe.copy_from_slice(&s.to_le_bytes());
            }
            assert_eq!(encode(&inb,&mut vec![0u8;n]),Ok(0));
        }
    }
    #[test]
    fn collision_uses_exact_equality() {
        let mut inb=vec![0u8;MAX];
        for (i,s) in inb.chunks_exact_mut(STRIPE).enumerate(){s[31]=(i%7)as u8;}
        let mut p=vec![0u8;MAX];let mut out=vec![0u8;MAX];
        let used=encode(&inb,&mut p).unwrap();
        assert_eq!(u16::from_le_bytes(p[10..12].try_into().unwrap()),7);
        decode(&p[..padded(used)],used,&mut out).unwrap();assert_eq!(inb,out);
    }
    #[test]
    fn strict_codec_bounds() {
        let mut out=vec![0u8;2*PAGE];
        assert_eq!(encode(&[0u8;PAGE],&mut out),Err(Error::Shape));
        assert_eq!(decode(&[],0,&mut out),Err(Error::Shape));
        assert_eq!(decode(&[0u8;PAGE],HEAD,&mut out),Err(Error::Canonical));
    }
}
