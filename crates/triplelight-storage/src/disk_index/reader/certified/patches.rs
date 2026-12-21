//! Small, epoch-scoped exceptions to the unit-step proof. No row or
//! frame checksum is replaced until the complete rank has been checked.
use super::{BLOCK_ROWS, TermId};
use std::{io, sync::OnceLock};

const SLOTS: usize = 256;
const PROBES: usize = 8;
const EXCEPTIONS: usize = 8;

// Each nonzero position identifies the first ID after a jump. Position
// zero terminates the list. The jump stores the excess over a unit step.
#[derive(Clone, Copy)]
struct Patch {
    rank: u32,
    entries: [[u8; 3]; EXCEPTIONS],
}

impl Patch {
    fn build(rank: usize, id: impl Fn(usize) -> TermId) -> Option<Self> {
        let rank = u32::try_from(rank).ok()?;
        let mut entries = [[0; 3]; EXCEPTIONS];
        let mut next = entries.iter_mut();
        let mut previous = id(0).0;
        for position in 1..=u8::MAX {
            let current = id(usize::from(position)).0;
            let excess = current.checked_sub(previous)?.checked_sub(1)?;
            if excess != 0 {
                let [a, b] = u16::try_from(excess).ok()?.to_le_bytes();
                *next.next()? = [position, a, b];
            }
            previous = current;
        }
        Some(Self { rank, entries })
    }

    fn jumps(&self) -> impl Iterator<Item = (u64, u64)> + '_ {
        self.entries
            .iter()
            .take_while(|e| e[0] != 0)
            .map(|&[at, a, b]| (u64::from(at), u64::from(u16::from_le_bytes([a, b]))))
    }
}

pub(super) struct Table(Vec<OnceLock<Patch>>);

impl Table {
    pub(super) fn charge() -> usize {
        SLOTS * size_of::<OnceLock<Patch>>() + size_of::<Self>() + 64
    }

    pub(super) fn new() -> Option<Box<Self>> {
        let mut slots = Vec::new();
        slots.try_reserve_exact(SLOTS).ok()?;
        if slots.capacity() != SLOTS {
            return None;
        }
        slots.resize_with(SLOTS, OnceLock::new);
        Some(Box::new(Self(slots)))
    }

    fn slots(&self, rank: u32) -> impl Iterator<Item = &OnceLock<Patch>> {
        let base = (rank.wrapping_mul(0x9e37_79b9) >> 24) as usize;
        (0..PROBES).map(move |i| &self.0[(base + i) % SLOTS])
    }

    // A writer only fills a vacant slot. A reader that encounters a
    // concurrent installation may miss and fall back to checked data.
    pub(super) fn publish(&self, rank: usize, id: impl Fn(usize) -> TermId) -> bool {
        let Some(item) = Patch::build(rank, id) else {
            return false;
        };
        for slot in self.slots(item.rank) {
            if slot.get().is_none() && slot.set(item).is_ok() {
                return true;
            }
            if slot.get().is_some_and(|entry| entry.rank == item.rank) {
                return false;
            }
        }
        false
    }

    pub(super) fn recover(&self, rank: usize, last: TermId) -> Option<Interval<'_>> {
        let rank = u32::try_from(rank).ok()?;
        for slot in self.slots(rank) {
            let item = slot.get()?;
            if item.rank == rank {
                let slack: u64 = item.jumps().map(|(_, excess)| excess).sum();
                let first = last.0.checked_sub((BLOCK_ROWS - 1) + slack)?;
                return Some(Interval {
                    first,
                    patch: Some(item),
                });
            }
        }
        None
    }
}

/// The immutable end fence and the checked list determine every subject.
/// Only the sparse posting sink expands individual positions. The bitmap
/// and count consumers receive strictly increasing, nonempty words.
#[derive(Clone, Copy)]
pub(in crate::disk_index) struct Interval<'a> {
    first: u64,
    patch: Option<&'a Patch>,
}

impl Interval<'_> {
    pub(super) fn dense(last: TermId) -> Self {
        Self {
            first: last.0 - (BLOCK_ROWS - 1),
            patch: None,
        }
    }

    pub(in crate::disk_index::reader) fn source(self) -> super::Proof {
        if self.patch.is_some() {
            super::Proof::Patched
        } else {
            super::Proof::Dense
        }
    }

    pub(in crate::disk_index) fn id(self, i: usize) -> u64 {
        let i = i as u64;
        let offset: u64 = self
            .patch
            .into_iter()
            .flat_map(Patch::jumps)
            .take_while(|&(at, _)| at <= i)
            .map(|(_, excess)| excess)
            .sum();
        self.first + i + offset
    }

    pub(in crate::disk_index) fn words(
        self,
        mut add: impl FnMut(u64, u64) -> io::Result<()>,
    ) -> io::Result<()> {
        let Some(patch) = self.patch else {
            return run(self.first, self.first + (BLOCK_ROWS - 1), add);
        };
        let mut pending = None;
        let mut emit = |word, bits| {
            if let Some((previous, mask)) = &mut pending
                && *previous == word
            {
                *mask |= bits;
            } else if let Some((previous, mask)) = pending.replace((word, bits)) {
                add(previous, mask)?;
            }
            Ok(())
        };
        let mut first = self.first;
        let mut start = 0;
        for (position, excess) in patch.jumps() {
            let last = first + (position - start - 1);
            run(first, last, &mut emit)?;
            first = last + 1 + excess;
            start = position;
        }
        run(first, first + (BLOCK_ROWS - 1 - start), &mut emit)?;
        if let Some((word, mask)) = pending {
            add(word, mask)?;
        }
        Ok(())
    }
}

fn run(first: u64, last: u64, mut add: impl FnMut(u64, u64) -> io::Result<()>) -> io::Result<()> {
    let (lo, hi) = (first >> 6, last >> 6);
    for word in lo..=hi {
        let mut bits = u64::MAX;
        if word == lo {
            bits <<= first & 63;
        }
        if word == hi {
            bits &= u64::MAX >> (63 - (last & 63));
        }
        add(word, bits)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests;
