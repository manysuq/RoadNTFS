//! Regular-file-only synthetic device. Never accepts a block device.
//! This adapter demonstrates serialization and sync_all calls, not physical
//! power-loss guarantees, actual NTFS mapping, or production filesystem I/O.
use crate::{BLOCK, Block, Device, Error, Layout, Result};
use std::fs::{File, OpenOptions};
use std::os::unix::fs::FileExt;
use std::path::Path;
pub struct RegularFile {
    file: File,
    blocks: u64,
}
impl RegularFile {
    pub fn create_new(path: &Path, layout: Layout) -> Result<Self> {
        let file = OpenOptions::new()
            .read(true)
            .write(true)
            .create_new(true)
            .open(path)
            .map_err(|_| Error::Io)?;
        if !file.metadata().map_err(|_| Error::Io)?.is_file() {
            return Err(Error::Invalid);
        }
        file.set_len(layout.blocks() * BLOCK as u64)
            .map_err(|_| Error::Io)?;
        file.sync_all().map_err(|_| Error::Io)?;
        Ok(Self {
            file,
            blocks: layout.blocks(),
        })
    }
    /// Caller must provide its own disposable regular-file path.
    pub fn reopen(path: &Path, layout: Layout) -> Result<Self> {
        if !path.symlink_metadata().map_err(|_| Error::Io)?.is_file() {
            return Err(Error::Invalid);
        }
        let file = OpenOptions::new()
            .read(true)
            .write(true)
            .open(path)
            .map_err(|_| Error::Io)?;
        let meta = file.metadata().map_err(|_| Error::Io)?;
        if !meta.is_file() || meta.len() != layout.blocks() * BLOCK as u64 {
            return Err(Error::Incompatible);
        }
        Ok(Self {
            file,
            blocks: layout.blocks(),
        })
    }
    fn offset(&self, block: u64) -> Result<u64> {
        if block >= self.blocks {
            return Err(Error::Invalid);
        }
        block.checked_mul(BLOCK as u64).ok_or(Error::Invalid)
    }
}
impl Device for RegularFile {
    fn blocks(&self) -> u64 {
        self.blocks
    }
    fn read(&mut self, block: u64, out: &mut Block) -> Result<()> {
        self.file
            .read_exact_at(out, self.offset(block)?)
            .map_err(|_| Error::Io)
    }
    fn write(&mut self, block: u64, data: &Block) -> Result<()> {
        self.file
            .write_all_at(data, self.offset(block)?)
            .map_err(|_| Error::Io)
    }
    fn flush(&mut self) -> Result<()> {
        self.file.sync_all().map_err(|_| Error::Io)
    }
}
