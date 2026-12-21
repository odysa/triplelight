//! Recover a complete borrowed frame from directory fences and a
//! validity bit or a small list of previously checked gap exceptions.
//! Neither the directory alone nor a raw descriptor can set it.
mod patches;
use super::{BLOCK_ROWS, TermId};
pub(super) use patches::Interval;
use std::{
    ops::Range,
    sync::atomic::{AtomicU64, Ordering},
};

pub(super) enum Proof {
    Dense,
    Patched,
}

/// Charged storage is created by the index's packed pool. Only the reader
/// can mark a rank. Publication is monotone, so concurrent cold scans can
/// duplicate reads but cannot expose a provisional lane.
pub(super) struct Marks {
    owner: u64,
    words: Box<[AtomicU64]>,
    patches: Option<Box<patches::Table>>,
}

impl Marks {
    pub(super) fn bytes(ranks: usize) -> Option<usize> {
        ranks.div_ceil(64).checked_mul(size_of::<AtomicU64>())
    }

    pub(super) fn patch_charge() -> usize {
        patches::Table::charge()
    }

    pub(super) fn new(owner: u64, ranks: usize, patches: bool) -> Option<Self> {
        let len = ranks.div_ceil(64);
        let mut words = Vec::new();
        words.try_reserve_exact(len).ok()?;
        if words.capacity() != len {
            return None;
        }
        words.resize_with(len, AtomicU64::default);
        let patches = if patches {
            Some(patches::Table::new()?)
        } else {
            None
        };
        Some(Self {
            owner,
            words: words.into_boxed_slice(),
            patches,
        })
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
    pub(super) fn publish(&self, rank: usize, id: impl Fn(usize) -> TermId) -> Option<Proof> {
        let last = self.fences[rank];
        if !self.whole(rank) || last[..2] != self.key {
            return None;
        }
        // There are exactly 256 distinct ordered integers in the interval
        // (prev, last]. Every integer in the interval must occur.
        if let Some(previous) = rank.checked_sub(1).map(|i| self.fences[i])
            && previous[..2] == self.key
            && last[2].0.checked_sub(previous[2].0) == Some(BLOCK_ROWS)
        {
            let (word, mask) = self.marks.flag(rank);
            return (word.fetch_or(mask, Ordering::Release) & mask == 0).then_some(Proof::Dense);
        }
        self.marks
            .patches
            .as_ref()?
            .publish(rank, id)
            .then_some(Proof::Patched)
    }

    pub(super) fn recover(&self, rank: usize) -> Option<Interval<'_>> {
        let last = self.fences[rank];
        if !self.whole(rank) || last[..2] != self.key {
            return None;
        }
        let (word, mask) = self.marks.flag(rank);
        if word.load(Ordering::Acquire) & mask != 0 {
            return Some(Interval::dense(last[2]));
        }
        self.marks.patches.as_ref()?.recover(rank, last[2])
    }

    /// Trim only complete prefixes and suffixes of the selected window.
    /// Skipping an arbitrary interior hit can fragment a contiguous read.
    pub(super) fn trim(&self, mut span: Range<usize>) -> Range<usize> {
        let start = span.start;
        while !span.is_empty() && self.recover(span.start).is_some() {
            span.start += 1;
            if (span.start - start).is_multiple_of(1024) {
                (self.check)();
            }
        }
        let end = span.end;
        while !span.is_empty() && self.recover(span.end - 1).is_some() {
            span.end -= 1;
            if (end - span.end).is_multiple_of(1024) {
                (self.check)();
            }
        }
        span
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_alignment_and_terminal_id() {
        for first in (1..=128).chain((u64::MAX - 383)..=(u64::MAX - 255)) {
            let mut ids = Vec::new();
            Interval::dense(TermId(first + 255))
                .words(|word, mut bits| {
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
