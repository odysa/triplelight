//! One read-only mapping of a producer-validated, immutable Coarse file.
//! The supervisor holds the shared lock and checks all file digests.
//! Identity checks detect ordinary replacement. Truncating a live mapping
//! through any alias or writer would violate the caller's safety contract.
use crate::{Result, ensure};
use std::ffi::{c_int, c_void};
use std::fs::{self, File, Metadata};
use std::os::fd::AsRawFd;
use std::os::unix::fs::MetadataExt;
use std::path::Path;

#[cfg(not(all(
    target_pointer_width = "64",
    target_endian = "little",
    any(target_os = "macos", target_os = "linux")
)))]
compile_error!("requires a 64-bit little-endian macOS or Linux target");

unsafe extern "C" {
    fn mmap(
        addr: *mut c_void,
        size: usize,
        prot: c_int,
        flags: c_int,
        fd: c_int,
        pos: i64,
    ) -> *mut c_void;
    fn munmap(addr: *mut c_void, size: usize) -> c_int;
}

#[derive(PartialEq)]
struct Stamp(u64, u64, u64, i64, i64, i64, i64);

impl Stamp {
    fn read(m: Metadata) -> Result<Self> {
        ensure(m.is_file(), "regular file required")?;
        Ok(Self(
            m.dev(),
            m.ino(),
            m.len(),
            m.mtime(),
            m.mtime_nsec(),
            m.ctime(),
            m.ctime_nsec(),
        ))
    }
}

pub(crate) struct Image<'a> {
    file: File,
    path: &'a Path,
    stamp: Stamp,
    base: *mut c_void,
    len: usize,
}

impl<'a> Image<'a> {
    // SAFETY: caller guarantees immutable backing for the entire mapping
    // lifetime, including aliases of the opened inode.
    pub(crate) unsafe fn open(path: &'a Path) -> Result<Self> {
        let stamp = Stamp::read(fs::symlink_metadata(path)?)?;
        let len = stamp.2 as usize;
        ensure(
            (32..=10_000_000_000).contains(&len) && len.is_multiple_of(8),
            "unsupported image size",
        )?;
        let file = File::open(path)?;
        ensure(Stamp::read(file.metadata()?)? == stamp, "changed at open")?;
        // SAFETY: on these targets PROT_READ = 1, MAP_PRIVATE = 2.
        // The file is regular and open, len <= isize::MAX, offset 0.
        let base = unsafe { mmap(std::ptr::null_mut(), len, 1, 2, file.as_raw_fd(), 0) };
        if base == (-1isize) as *mut c_void {
            return Err(std::io::Error::last_os_error().into());
        }
        let image = Self {
            file,
            path,
            stamp,
            base,
            len,
        };
        ensure(
            !base.is_null() && base.cast::<u64>().is_aligned(),
            "unaligned address",
        )?;
        image.check()?;
        Ok(image)
    }

    pub(crate) fn check(&self) -> Result<()> {
        ensure(
            Stamp::read(self.file.metadata()?)? == self.stamp
                && Stamp::read(fs::symlink_metadata(self.path)?)? == self.stamp,
            "mapping identity changed",
        )
    }

    pub(crate) fn words(&self) -> &[u64] {
        // SAFETY: this aligned, non-null, little-endian mapping contains
        // len/8 initialized word positions, has immutable backing, and
        // the returned slice cannot outlive the mapping.
        unsafe { std::slice::from_raw_parts(self.base.cast::<u64>(), self.len / 8) }
    }
}

impl Drop for Image<'_> {
    fn drop(&mut self) {
        // SAFETY: exact pointer and length of our successful mapping.
        let rc = unsafe { munmap(self.base, self.len) };
        if rc != 0 {
            eprintln!("munmap failed: {}", std::io::Error::last_os_error());
            std::process::exit(1);
        }
    }
}
