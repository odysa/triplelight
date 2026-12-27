//! Minimal boundary to a pinned local libzstd. Other crates forbid unsafe.
use std::ffi::{c_uint, c_void};
unsafe extern "C" {
    fn ZSTD_versionNumber() -> c_uint;
    fn ZSTD_findFrameCompressedSize(src: *const c_void, len: usize) -> usize;
    fn ZSTD_decompress(dst: *mut c_void, cap: usize, src: *const c_void, len: usize) -> usize;
}
pub fn version() -> u32 {
    // SAFETY: no arguments and no mutable state provided by caller.
    unsafe { ZSTD_versionNumber() }
}
pub fn page(frame: &[u8], out: &mut [u8]) -> bool {
    if frame.is_empty() || out.is_empty() || out.len() > 2048 {
        return false;
    }
    let src = frame.as_ptr().cast::<c_void>();
    // SAFETY: both slices are live for the call, exact byte lengths are passed
    // and Rust guarantees exclusive access to output and disjoint input.
    unsafe {
        ZSTD_findFrameCompressedSize(src, frame.len()) == frame.len()
            && ZSTD_decompress(out.as_mut_ptr().cast(), out.len(), src, frame.len()) == out.len()
    }
}
