//! One 46-bit POS code per point. Top two header bits identify
//! singleton, S, P or O. High dictionary bases are kept separately.

pub(super) const WIDTH: [usize; 3] = [19, 7, 20];
pub(super) const BYTES: [usize; 3] = [3, 1, 3];
pub(super) const SHIFT: [usize; 3] = [0, 39, 19];
pub(super) const LOW: [u64; 3] = [(1 << 19) - 1, (1 << 7) - 1, (1 << 20) - 1];
pub(super) const KEY: u64 = (1 << 46) - 1;
pub(super) const PAGE: usize = 256;
pub(super) const ROOM: usize = 1 << 18;

#[inline]
pub(super) fn pack([s, p, o]: [u64; 3]) -> u64 {
    ((p & LOW[1]) << 39) | ((o & LOW[2]) << 19) | (s & LOW[0])
}
#[inline]
pub(super) fn low(code: u64, axis: usize) -> u64 {
    (code >> SHIFT[axis]) & LOW[axis]
}

#[inline]
pub(super) fn replace(code: u64, axis: usize, value: u64) -> u64 {
    (code & !(LOW[axis] << SHIFT[axis])) | (value << SHIFT[axis])
}

pub(super) fn capacity(axis: usize) -> usize {
    (1 << (8 * BYTES[axis] - WIDTH[axis])) - 1
}

pub(super) fn emit(value: u64, count: usize, out: &mut Vec<u8>) {
    out.extend_from_slice(&value.to_le_bytes()[..count]);
}

#[inline]
pub(super) fn field(bytes: &[u8], count: usize) -> u64 {
    match count {
        1 => bytes[0] as u64,
        3 => u64::from_le_bytes([bytes[0], bytes[1], bytes[2], 0, 0, 0, 0, 0]),
        6 => u64::from_le_bytes([
            bytes[0], bytes[1], bytes[2], bytes[3], bytes[4], bytes[5], 0, 0,
        ]),
        _ => unreachable!(),
    }
}
