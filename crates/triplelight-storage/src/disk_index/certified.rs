//! Recover a complete borrowed frame from two directory entries and a
//! single validity bit. The bit refers to this index and cache lifetime.
//! Neither the directory alone nor a raw descriptor can set it.
use super::{BLOCK_ROWS, TermId};
use std::{
    io,
    ops::Range,
    sync::atomic::{AtomicU64, Ordering},
};

/// Charged storage is created by the index's packed pool. Only the reader
/// can mark a rank. Publication is monotone, so concurrent cold scans can
/// duplicate reads but cannot expose a provisional lane.
pub(super) struct Marks {
    owner: u64,
    words: Vec<AtomicU64>,
}

impl Marks {
    pub(super) fn bytes(ranks: usize) -> Option<usize> {
        ranks.div_ceil(64).checked_mul(size_of::<AtomicU64>())
    }

    pub(super) fn new(owner: u64, ranks: usize) -> Option<Self> {
        let len = ranks.div_ceil(64);
        let mut words = Vec::new();
        words.try_reserve_exact(len).ok()?;
        if words.capacity() != len {
            return None;
        }
        words.resize_with(len, AtomicU64::default);
        Some(Self { owner, words })
    }

    pub(super) fn span<'a>(
        &'a self,
        owner: u64,
        fences: &'a [[TermId; 3]],
        range: &'a Range<u64>,
        key: [TermId; 2],
        check: &'a dyn Fn(),
    ) -> Option<Span<'a>> {
        (self.owner == owner && self.words.len() == fences.len().div_ceil(64)).then_some(Span {
            marks: self,
            fences,
            range,
            key,
            check,
        })
    }

    fn flag(&self, rank: usize) -> (&AtomicU64, u64) {
        (&self.words[rank / 64], 1 << (rank % 64))
    }
}

pub(super) struct Span<'a> {
    marks: &'a Marks,
    fences: &'a [[TermId; 3]],
    range: &'a Range<u64>,
    key: [TermId; 2],
    check: &'a dyn Fn(),
}

impl Span<'_> {
    fn whole(&self, rank: usize) -> bool {
        let start = rank as u64 * BLOCK_ROWS;
        self.range.start <= start && self.range.end >= start + BLOCK_ROWS
    }

    /// Called solely after the ordered shared lane or ordinary decoder
    /// checked the complete descriptor and the consumer returned success.
    pub(super) fn publish(&self, rank: usize) -> bool {
        if rank == 0 || !self.whole(rank) {
            return false;
        }
        let prev = self.fences[rank - 1];
        let last = self.fences[rank];
        // There are exactly 256 distinct ordered integers in the interval
        // (prev, last]. Every integer in the interval must occur.
        if prev[..2] != self.key
            || last[..2] != self.key
            || last[2].0.checked_sub(prev[2].0) != Some(BLOCK_ROWS)
        {
            return false;
        }
        let (word, mask) = self.marks.flag(rank);
        word.fetch_or(mask, Ordering::Release) & mask == 0
    }

    fn known(&self, rank: usize) -> bool {
        let (word, mask) = self.marks.flag(rank);
        word.load(Ordering::Acquire) & mask != 0
            && self.whole(rank)
            && self.fences[rank][..2] == self.key
    }

    /// Trim only complete prefixes and suffixes of the selected window.
    /// Skipping an arbitrary interior hit can fragment a contiguous read.
    pub(super) fn trim(&self, mut span: Range<usize>) -> Range<usize> {
        let start = span.start;
        while !span.is_empty() && self.known(span.start) {
            span.start += 1;
            if (span.start - start).is_multiple_of(1024) {
                (self.check)();
            }
        }
        let end = span.end;
        while !span.is_empty() && self.known(span.end - 1) {
            span.end -= 1;
            if (end - span.end).is_multiple_of(1024) {
                (self.check)();
            }
        }
        span
    }
}

pub(super) fn words(
    first: TermId,
    mut add: impl FnMut(u64, u64) -> io::Result<()>,
) -> io::Result<()> {
    let last = first.0 + (BLOCK_ROWS - 1);
    let (lo, hi) = (first.0 >> 6, last >> 6);
    for word in lo..=hi {
        let mut bits = u64::MAX;
        if word == lo {
            bits <<= first.0 & 63;
        }
        if word == hi {
            bits &= u64::MAX >> (63 - (last & 63));
        }
        add(word, bits)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_alignment_and_terminal_id() {
        for first in (1..=128).chain((u64::MAX - 383)..=(u64::MAX - 255)) {
            let mut ids = Vec::new();
            words(TermId(first), |word, mut bits| {
                assert_ne!(bits, 0);
                while bits != 0 {
                    ids.push((word << 6) + u64::from(bits.trailing_zeros()));
                    bits &= bits - 1;
                }
                Ok(())
            })
            .unwrap();
            assert!(ids.into_iter().eq(first..=first + 255));
        }
    }
}
