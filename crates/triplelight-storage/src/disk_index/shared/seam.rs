//! A complete POS block that borrows two full OSP donors consumes a
//! prefix of the second. Prove an adjacent borrow starts at exactly the
//! next position of that same donor before avoiding another read.
use super::{REFERENCE, ROWS};

pub(in crate::disk_index) struct Seam {
    next: usize,
    offset: u64,
    skip: u8,
    signature: [u8; 6],
}

fn full_pair(bytes: &[u8], n: usize) -> bool {
    n == ROWS && bytes.len() == REFERENCE && bytes[8] != 0 && bytes[9] == u8::MAX
}

fn offset(bytes: &[u8]) -> u64 {
    u64::from_le_bytes(bytes[..8].try_into().unwrap())
}

fn size(bytes: &[u8]) -> u16 {
    u16::from_le_bytes(bytes[10..12].try_into().unwrap())
}

impl Seam {
    /// Call only after authenticating both donors, validating all selected
    /// terms, and checking the projected block's directory fences.
    pub(in crate::disk_index) fn after(block: usize, bytes: &[u8], n: usize) -> Option<Self> {
        if !full_pair(bytes, n) {
            return None;
        }
        Some(Self {
            next: block.checked_add(1)?,
            offset: offset(bytes).checked_add(u64::from(size(bytes)))?,
            skip: bytes[8],
            signature: bytes[16..].try_into().unwrap(),
        })
    }

    /// For an exact continuation, return a one-donor descriptor, how many
    /// of its rows to take and how many authenticated bytes were reused.
    pub(in crate::disk_index) fn resume(
        self,
        block: usize,
        bytes: &[u8],
        n: usize,
    ) -> Option<([u8; REFERENCE], usize, usize)> {
        if !full_pair(bytes, n)
            || self.next != block
            || self.offset != offset(bytes)
            || self.skip != bytes[8]
            || self.signature != bytes[10..16]
        {
            return None;
        }
        let reused = size(bytes);
        let start = self.offset.checked_add(u64::from(reused))?;
        let mut next = [0; REFERENCE];
        next[..8].copy_from_slice(&start.to_le_bytes());
        next[9] = bytes[9];
        next[10..16].copy_from_slice(&bytes[16..]);
        Some((next, usize::from(self.skip), usize::from(reused)))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn pair(offset: u64, skip: u8, a: [u8; 6], b: [u8; 6]) -> [u8; REFERENCE] {
        let mut bytes = [0; REFERENCE];
        bytes[..8].copy_from_slice(&offset.to_le_bytes());
        bytes[8] = skip;
        bytes[9] = u8::MAX;
        bytes[10..16].copy_from_slice(&a);
        bytes[16..].copy_from_slice(&b);
        bytes
    }

    #[test]
    fn exact_successor_or_decline_for_all_start_positions() {
        let a = [51, 0, 1, 2, 3, 4];
        let b = [61, 1, 4, 5, 6, 7];
        let c = [27, 0, 7, 8, 9, 10];
        for skip in 1..=255 {
            let first = pair(24, skip, a, b);
            let second = pair(75, skip, b, c);
            let step = || Seam::after(30, &first, 256).unwrap();
            let (remainder, n, saved) = step().resume(31, &second, 256).unwrap();
            assert_eq!(remainder, pair(392, 0, c, [0; 6]));
            assert_eq!((n, saved), (usize::from(skip), 317));
            for i in 0..16 {
                let mut changed = second;
                changed[i] ^= 1;
                assert!(step().resume(31, &changed, 256).is_none());
            }
            assert!(step().resume(30, &second, 256).is_none());
            assert!(step().resume(32, &second, 256).is_none());
            assert!(step().resume(31, &second, 255).is_none());
            assert!(step().resume(31, &second[..21], 256).is_none());
            assert!(Seam::after(30, &first, 255).is_none());
            assert!(Seam::after(usize::MAX, &first, 256).is_none());
        }
        assert!(Seam::after(30, &pair(24, 0, a, b), 256).is_none());
        assert!(Seam::after(30, &pair(u64::MAX, 1, a, b), 256).is_none());
        let first = pair(u64::MAX - 51, 1, a, b);
        let second = pair(u64::MAX, 1, b, c);
        assert!(
            Seam::after(30, &first, 256)
                .unwrap()
                .resume(31, &second, 256)
                .is_none()
        );
    }
}
