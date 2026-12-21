//! A complete POS block that borrows two full OSP donors consumes a
//! prefix of the second. Prove an adjacent borrow starts at exactly the
//! next position of that same donor before avoiding another read.
use super::{HEADER, MAX_BYTES, REFERENCE, ROWS, invalid, read_exact_at_traced, visit_interval};
use std::{fs::File, io, ops::Range};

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
        &self,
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

/// Raw, consecutive OSP bytes. This is never a certificate. In particular,
/// a mixed pair can leave its neighbor in this buffer without publishing
/// any continuation or skipping the neighbor's input validation.
#[derive(Default)]
pub(in crate::disk_index) struct Run {
    ranks: Range<usize>,
    start: u64,
    raw: Vec<u8>,
}

fn lengths(bytes: &[u8]) -> Option<[usize; 2]> {
    if !full_pair(bytes, ROWS) || offset(bytes) < HEADER {
        return None;
    }
    let lens = [
        usize::from(size(bytes)),
        usize::from(u16::from_le_bytes(bytes[16..18].try_into().unwrap())),
    ];
    lens.iter()
        .all(|n| (27..=MAX_BYTES).contains(n))
        .then_some(lens)
}

impl Run {
    pub(in crate::disk_index) const CAP: usize = 2 * MAX_BYTES;
    const RANKS: usize = 16;

    /// The iterator contains consecutive, CRC-checked logical descriptors
    /// confined to this fold's current selected span and positional read.
    /// Return the raw overlap when the current rank was already fetched.
    pub(in crate::disk_index) fn stage<'a>(
        &mut self,
        file: &File,
        rank: usize,
        omit_first: bool,
        mut descriptors: impl Iterator<Item = &'a [u8]>,
    ) -> io::Result<usize> {
        let Some(mut prev) = descriptors.next() else {
            return Ok(0);
        };
        let Some([a, b]) = lengths(prev) else {
            return Ok(0);
        };
        if self.ranks.contains(&rank) {
            return Ok(a);
        }
        self.ranks = 0..0;
        let Some(mut right) = offset(prev).checked_add(a as u64) else {
            return Ok(0);
        };
        let start = if omit_first { right } else { offset(prev) };
        let mut len = if omit_first { b } else { a + b };
        let mut count = 1;
        for next in descriptors.take(Self::RANKS - 1) {
            let Some([left_len, right_len]) = lengths(next) else {
                break;
            };
            if offset(next) != right
                || prev[8] != next[8]
                || prev[16..] != next[10..16]
                || len + right_len > Self::CAP
            {
                break;
            }
            let Some(following) = right.checked_add(left_len as u64) else {
                break;
            };
            right = following;
            prev = next;
            len += right_len;
            count += 1;
        }
        if count == 1 || start.checked_add(len as u64).is_none() {
            return Ok(0);
        }
        let end = rank
            .checked_add(count)
            .ok_or_else(|| invalid("OSP run rank overflow"))?;
        if self.raw.is_empty() {
            self.raw.reserve_exact(Self::CAP);
        }
        self.raw.resize(len, 0);
        read_exact_at_traced(file, &mut self.raw, start, Some(4))?;
        self.start = start;
        self.ranks = rank..end;
        Ok(0)
    }

    pub(in crate::disk_index) fn visit(
        &self,
        file: &File,
        rank: usize,
        descriptor: &[u8],
        n: usize,
        visit: impl FnMut(&[u8], usize, Range<usize>) -> io::Result<()>,
    ) -> io::Result<()> {
        let loaded = self
            .ranks
            .contains(&rank)
            .then_some((self.start, self.raw.as_slice()));
        visit_interval(file, loaded, descriptor, n, visit)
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

    #[test]
    fn raw_runs_obey_byte_caps_and_do_not_bypass_validation() {
        // Three 4,114-byte donors fill the cap exactly. A prior verified
        // lane can omit the first and fit one more pair in the same read.
        const LEN: usize = 4114;
        let path = std::env::temp_dir().join(format!("tl-seam-run-{}", std::process::id()));
        File::create_new(&path)
            .unwrap()
            .set_len(HEADER + 8 * LEN as u64)
            .unwrap();
        let source = File::open(&path).unwrap();
        std::fs::remove_file(path).unwrap();
        let mut sig = [0u8; 6];
        sig[..2].copy_from_slice(&(LEN as u16).to_le_bytes());
        let refs: [_; 5] = std::array::from_fn(|i| pair(HEADER + (i * LEN) as u64, 14, sig, sig));
        for omit in [false, true] {
            let mut run = Run::default();
            let plan = refs.iter().map(|b| b.as_slice());
            assert_eq!(run.stage(&source, 30, omit, plan).unwrap(), 0);
            assert_eq!(run.raw.len(), Run::CAP);
            assert_eq!(run.ranks, 30..32 + usize::from(omit));
            assert_eq!(run.start, HEADER + if omit { LEN as u64 } else { 0 });
            let plan = refs[1..].iter().map(|b| b.as_slice());
            assert_eq!(run.stage(&source, 31, false, plan).unwrap(), LEN);
            let err = run
                .visit(&source, 31, &refs[1], ROWS, |_, _, _| panic!())
                .unwrap_err();
            assert!(err.to_string().contains("checksum"));
            let err = run
                .visit(&source, 31, &refs[4], ROWS, |_, _, _| panic!())
                .unwrap_err();
            assert!(err.to_string().contains("outside donor run"));
        }
        for at in 0..16 {
            let mut altered = refs;
            altered[1][at] ^= 1;
            let mut run = Run::default();
            let plan = altered.iter().map(|b| b.as_slice());
            assert_eq!(run.stage(&source, 30, false, plan).unwrap(), 0);
            assert!(run.ranks.is_empty());
            assert!(run.raw.is_empty());
        }
    }
}
