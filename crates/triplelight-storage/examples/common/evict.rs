//! #192 cold measurement helpers, shared by `cold_probe` and `evict_store`: drop a store's cached file pages without
//! root (`msync(MS_INVALIDATE)` over a shared read-only mapping) and measure page residency (`mincore`).
use std::ffi::{c_char, c_int, c_void};
use std::io;
use std::os::fd::AsRawFd;
use std::path::Path;

unsafe extern "C" {
    fn mmap(addr: *mut c_void, len: usize, prot: c_int, flags: c_int, fd: c_int, off: i64) -> *mut c_void;
    fn msync(addr: *mut c_void, len: usize, flags: c_int) -> c_int;
    fn munmap(addr: *mut c_void, len: usize) -> c_int;
    fn mincore(addr: *mut c_void, len: usize, vec: *mut c_char) -> c_int;
}
const PROT_READ: c_int = 1;
const MAP_SHARED: c_int = 1;
const MS_INVALIDATE: c_int = 2;
const PAGE: usize = 16384;

/// For one file: (resident pages, total pages), optionally invalidating its cached pages in between the mapping and
/// the count (then the count is after eviction).
fn file_pass(path: &Path, invalidate: bool) -> io::Result<(usize, usize)> {
    let file = std::fs::File::open(path)?;
    let len = file.metadata()?.len() as usize;
    if len == 0 { return Ok((0, 0)) }
    // SAFETY: a read-only shared mapping of a file this function holds open; unmapped before returning.
    unsafe {
        let m = mmap(std::ptr::null_mut(), len, PROT_READ, MAP_SHARED, file.as_raw_fd(), 0);
        if m as isize == -1 { return Err(io::Error::last_os_error()) }
        let mut result = Ok(());
        if invalidate && msync(m, len, MS_INVALIDATE) != 0 { result = Err(io::Error::last_os_error()) }
        let pages = len.div_ceil(PAGE);
        let mut vec = vec![0 as c_char; len.div_ceil(4096)];
        if result.is_ok() && mincore(m, len, vec.as_mut_ptr()) != 0 { result = Err(io::Error::last_os_error()) }
        munmap(m, len);
        result?;
        // `mincore` reports per VM page (4 KiB or 16 KiB); count resident entries against the entries it filled.
        let filled = vec.len().min(len.div_ceil(4096));
        let resident = vec[..filled].iter().filter(|b| **b & 1 != 0).count();
        Ok((resident * pages / filled.max(1), pages))
    }
}

/// Fraction of a store directory's file pages resident in the page cache.
pub fn residency(dir: &Path) -> io::Result<f64> {
    let (mut r, mut t) = (0, 0);
    for entry in std::fs::read_dir(dir)? {
        let path = entry?.path();
        if path.is_file() { let (a, b) = file_pass(&path, false)?; r += a; t += b; }
    }
    Ok(if t == 0 { 0.0 } else { r as f64 / t as f64 })
}

/// Evicts every file of a store directory; returns the residency after. Fails if more than 1% stays resident.
pub fn evict(dir: &Path) -> io::Result<f64> {
    for entry in std::fs::read_dir(dir)? {
        let path = entry?.path();
        if path.is_file() { file_pass(&path, true)?; }
    }
    let after = residency(dir)?;
    if after > 0.01 {
        return Err(io::Error::other(format!("eviction left {:.1}% of {} resident", after * 100.0, dir.display())));
    }
    Ok(after)
}
