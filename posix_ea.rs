// SPDX-License-Identifier: GPL-2.0-only
//! Strictly recognize the resident stock ntfs3 POSIX EA tuple. The
//! caller must separately prove unique, unnamed, unflagged resident
//! EA_INFORMATION and EA attrs. No general EA mutation is provided.
use super::*;

pub(super) fn validate_native_posix_ea(info: &[u8], ea: &[u8], directory: bool) -> Res<()> {
    // EA_INFORMATION: packed bytes, NEED_EA count, queried bytes. Three
    // exact four-byte known Linux values, packed 15 bytes/unpacked 20.
    if info.len() != 8
        || u16_at(info, 0)? != 45
        || u16_at(info, 2)? != 0
        || u32_at(info, 4)? != 60
        || ea.len() != 60
    {
        return Err(EOPNOTSUPP);
    }
    let mut seen = 0u8;
    for e in ea.chunks_exact(20) {
        if u32_at(e, 0)? != 20
            || e.get(4) != Some(&0)
            || e.get(5) != Some(&6)
            || u16_at(e, 6)? != 4
            || e.get(14) != Some(&0)
            || e.get(19) != Some(&0)
        {
            return Err(EOPNOTSUPP);
        }
        let bit = match bytes(e, 8, 6)? {
            b"$LXUID" => 1,
            b"$LXGID" => 2,
            b"$LXMOD" => {
                let mode = u32_at(e, 15)?;
                if mode & 0o170000 != if directory { 0o040000 } else { 0o100000 }
                    || mode & !0o177777 != 0
                {
                    return Err(EOPNOTSUPP);
                }
                4
            }
            _ => return Err(EOPNOTSUPP),
        };
        if seen & bit != 0 {
            return Err(EUCLEAN);
        }
        seen |= bit;
    }
    if seen != 7 {
        return Err(EUCLEAN);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn fixture(directory: bool) -> ([u8; 8], [u8; 60]) {
        let mut info = [0; 8];
        info[..2].copy_from_slice(&45u16.to_le_bytes());
        info[4..].copy_from_slice(&60u32.to_le_bytes());
        let mut ea = [0u8; 60];
        for (i, name) in [b"$LXUID", b"$LXGID", b"$LXMOD"].iter().enumerate() {
            let at = i * 20;
            ea[at..at + 4].copy_from_slice(&20u32.to_le_bytes());
            ea[at + 5] = 6;
            ea[at + 6..at + 8].copy_from_slice(&4u16.to_le_bytes());
            ea[at + 8..at + 14].copy_from_slice(*name);
            let val = if i < 2 {
                1000u32 + i as u32
            } else if directory {
                0o040755
            } else {
                0o100644
            };
            ea[at + 15..at + 19].copy_from_slice(&val.to_le_bytes());
        }
        (info, ea)
    }
    #[test]
    fn native_range_and_exact_known_ea_only() {
        for directory in [false, true] {
            let (info, ea) = fixture(directory);
            assert_eq!(validate_native_posix_ea(&info, &ea, directory), Ok(()));
            assert!(validate_native_posix_ea(&info, &ea, !directory).is_err());
            let mut x = info;
            x[2] = 1;
            assert!(validate_native_posix_ea(&x, &ea, directory).is_err());
            for i in [0, 4, 5, 6, 8, 14, 19] {
                let mut x = ea;
                x[i] ^= 1;
                assert!(validate_native_posix_ea(&info, &x, directory).is_err());
            }
            let mut x = ea;
            x[28..34].copy_from_slice(b"$LXUID");
            assert!(validate_native_posix_ea(&info, &x, directory).is_err());
            let mut x = ea;
            x[58] |= 0x80;
            assert!(validate_native_posix_ea(&info, &x, directory).is_err());
            assert!(validate_native_posix_ea(&info[..7], &ea, directory).is_err());
            assert!(validate_native_posix_ea(&info, &ea[..59], directory).is_err());
        }
    }
}
