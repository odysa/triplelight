//! One checked predicate frame or projected tail per direction. No posting allocation
//! or graph-wide directory beyond the existing index fences.
mod projected;

use super::{
    BLOCK_ROWS, Cursor, DiskIndex, Hint, READ_INDEX, invalid, read_exact_at_traced, timed_read,
};
use crate::{Probe, block_codec, model::TermId};
use std::{cell::Cell, io};
use triplelight_core::storage::{FrameAccess, FrameWork};

const ROWS: usize = BLOCK_ROWS as usize;
const HEADER: usize = block_codec::header_len(3);
// Two columns with at most 32 bits per term. Eight zero padding bytes
// permit the last unaligned load even when its column has width zero.
const CAP: usize = HEADER + ROWS * 8;
type Row = [TermId; 3];

#[derive(Clone, Copy)]
struct Column {
    start: usize,
    base: u64,
    width: usize,
    mask: u64,
    rotate: u32,
}

impl Column {
    fn new(bytes: &[u8], n: usize, start: usize) -> Option<Self> {
        let flags = bytes[24 + n];
        let width = usize::from(flags & !block_codec::ROTATED);
        if width > 32 {
            return None;
        }
        let base = word(bytes, n * 8);
        base.checked_add((1u64 << width) - 1)?;
        Some(Self {
            start,
            base,
            width,
            mask: (1u64 << width) - 1,
            rotate: if flags & block_codec::ROTATED == 0 {
                0
            } else {
                block_codec::TAG_BITS
            },
        })
    }

    #[inline]
    fn at(self, bytes: &[u8], i: usize) -> TermId {
        let bit = self.width * i;
        let delta = (word(bytes, self.start + (bit >> 3)) >> (bit & 7)) & self.mask;
        TermId((self.base + delta).rotate_right(self.rotate))
    }
}

#[inline]
fn word(bytes: &[u8], at: usize) -> u64 {
    u64::from_le_bytes(bytes[at..at + 8].try_into().unwrap())
}

#[derive(Clone, Copy)]
struct Lane {
    previous: Row,
    last: Row,
    source: Column,
    tail: Column,
}

impl Lane {
    fn checked(bytes: &[u8], n: usize, previous: Row, last: Row) -> io::Result<Option<Self>> {
        if bytes[24] != 0 {
            return Ok(None);
        }
        let Some(source) = Column::new(bytes, 1, HEADER) else {
            return Ok(None);
        };
        let Some(tail) = Column::new(bytes, 2, HEADER + source.width * ROWS / 8) else {
            return Ok(None);
        };
        if word(bytes, 0) != last[0].0 || last[0].0 == 0 || tail.start + tail.width * ROWS / 8 != n
        {
            return Err(invalid("invalid predicate frame header"));
        }
        let lane = Self {
            previous,
            last,
            source,
            tail,
        };
        let mut prior = previous;
        for i in 0..ROWS {
            let row = lane.row(bytes, i);
            if prior >= row || row[1].0 == 0 || row[2].0 == 0 {
                return Err(invalid("invalid predicate frame ordering"));
            }
            prior = row;
        }
        if prior != last {
            return Err(invalid("invalid predicate frame fence"));
        }
        Ok(Some(lane))
    }

    fn covers(self, key: Row) -> bool {
        self.previous < key && key <= self.last
    }

    #[inline]
    fn row(self, bytes: &[u8], at: usize) -> Row {
        [
            self.last[0],
            self.source.at(bytes, at),
            self.tail.at(bytes, at),
        ]
    }

    /// All comparisons are on logical IDs, including rotated columns.
    fn locate(self, bytes: &[u8], key: Row) -> usize {
        debug_assert!(self.covers(key));
        // There is no term between two successive integer IDs. This
        // also handles the common uninterrupted posting continuation.
        if self.previous[..2] == key[..2] && self.previous[2].0.checked_add(1) == Some(key[2].0) {
            return 0;
        }
        let mut lo = 0;
        let mut hi = ROWS - 1;
        while lo < hi {
            let mid = (lo + hi) >> 1;
            let x = self.source.at(bytes, mid);
            if x < key[1] || x == key[1] && self.tail.at(bytes, mid) < key[2] {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        lo
    }
}

struct Packed<'a> {
    index: &'a DiskIndex<3>,
    ordinary: Hint<3>,
    bytes: [u8; CAP + 8],
    lane: Option<Lane>,
    access: FrameAccess,
    block: usize,
    at: usize,
    work: FrameWork,
    points: Cell<u64>,
}

/// The caller chooses a physical cursor, keeping the index independent
/// of higher-level traversal policy and query budget.
pub(crate) fn frame_probe<'g>(
    index: &'g DiskIndex<3>,
    access: FrameAccess,
    reserve: &mut dyn FnMut(usize) -> bool,
) -> Box<dyn Probe + 'g> {
    if matches!(
        access,
        FrameAccess::Projected | FrameAccess::ProjectedContinuation
    ) && let Some(scratch) = index.projection_scratch()
    {
        return projected::open(
            index,
            access == FrameAccess::ProjectedContinuation,
            scratch,
            reserve,
        );
    }
    if !index.supports_lanes() || !reserve(size_of::<Packed>() - size_of::<Cursor<3>>()) {
        return Box::new(index.cursor());
    }
    Box::new(Packed {
        index,
        ordinary: Hint::retained(),
        bytes: [0; CAP + 8],
        lane: None,
        access,
        block: 0,
        at: 0,
        work: FrameWork::default(),
        points: Cell::new(0),
    })
}

impl DiskIndex<3> {
    /// The directory alone can certify that both boundary keys
    /// belong to this posting, before any additional I/O.
    fn continuation(&self, block: usize, key: Row) -> Option<usize> {
        let previous = self.last_keys[block];
        (previous[..2] == key[..2]
            && previous[2].0.checked_add(1) == Some(key[2].0)
            && self.last_keys.get(block + 1)?[..2] == key[..2])
            .then_some(block + 1)
    }

    fn read_lane(
        &self,
        key: Row,
        i: usize,
        bytes: &mut [u8; CAP + 8],
        work: &mut FrameWork,
    ) -> io::Result<Option<Lane>> {
        let Some(&last) = self.last_keys.get(i) else {
            return Ok(None);
        };
        if i == 0 || (i as u64 + 1) * BLOCK_ROWS > self.rows {
            return Ok(None);
        }
        let previous = self.last_keys[i - 1];
        if previous[0] != key[0] || last[0] != key[0] {
            return Ok(None);
        }
        let meta = &self.blocks[i];
        let n = meta.length as usize;
        if !(HEADER..=CAP).contains(&n) {
            return Ok(None);
        }
        work.reads += 1;
        timed_read(READ_INDEX, || {
            read_exact_at_traced(&self.file, &mut bytes[..n], meta.offset, self.trace_slot)?;
            if block_codec::crc32c(&bytes[..n]) != meta.checksum {
                return Err(invalid("index block checksum mismatch"));
            }
            Lane::checked(bytes, n, previous, last)
        })
    }

    /// A full-predicate seek accepts mixed postings. Continuations
    /// instead require an uninterrupted transition to the next block.
    /// Never modify hint state during speculation.
    fn fetch_lane(
        &self,
        key: Row,
        access: FrameAccess,
        after: Option<usize>,
        bytes: &mut [u8; CAP + 8],
        work: &mut FrameWork,
    ) -> io::Result<Option<(usize, Lane)>> {
        let block = match access {
            FrameAccess::Predicate | FrameAccess::Projected => {
                self.last_keys.partition_point(|row| row < &key)
            }
            FrameAccess::Continuation | FrameAccess::ProjectedContinuation => {
                let Some(i) = after.and_then(|i| self.continuation(i, key)) else {
                    return Ok(None);
                };
                i
            }
        };
        Ok(self
            .read_lane(key, block, bytes, work)?
            .map(|lane| (block, lane)))
    }
}

impl Packed<'_> {
    /// A displaced root, short list or new prefix keeps the cached path.
    fn after(&self, key: Row) -> Option<usize> {
        if !matches!(
            self.access,
            FrameAccess::Continuation | FrameAccess::ProjectedContinuation
        ) || key[2].0 < 2
        {
            return None;
        }
        match self.lane {
            Some(_) => (self.at + 1 == ROWS).then_some(self.block),
            None => self.ordinary.at_fence(),
        }
    }
}

impl Probe for Packed<'_> {
    fn count(&mut self, prefix: &[TermId]) -> io::Result<u64> {
        self.index
            .range_from(&mut self.ordinary, prefix)
            .map(|r| r.end - r.start)
    }

    fn seek(&mut self, prefix: &[TermId], target: TermId) -> io::Result<Option<TermId>> {
        let [p, x] = prefix else {
            return self
                .index
                .seek_value_from(&mut self.ordinary, prefix, target);
        };
        let key = [*p, *x, target];
        if !self.lane.is_some_and(|lane| lane.covers(key)) {
            let after = self.after(key);
            // Invalidate the old view before the first possible overwrite.
            self.lane = None;
            if let Some((i, lane)) =
                self.index
                    .fetch_lane(key, self.access, after, &mut self.bytes, &mut self.work)?
            {
                self.block = i;
                self.lane = Some(lane);
            }
        }
        let Some(lane) = self.lane else {
            return self
                .index
                .seek_value_from(&mut self.ordinary, prefix, target);
        };
        self.at = lane.locate(&self.bytes, key);
        self.work.seeks += 1;
        let row = lane.row(&self.bytes, self.at);
        Ok((row[..2] == *prefix).then_some(row[2]))
    }

    fn next_in_frame(&mut self, prefix: &[TermId; 2], last: TermId) -> Option<Option<TermId>> {
        let Some(lane) = self.lane else {
            return self.ordinary.next_in_frame(prefix, last);
        };
        if self.at + 1 >= ROWS || lane.row(&self.bytes, self.at) != [prefix[0], prefix[1], last] {
            return None;
        }
        self.at += 1;
        self.work.advances += 1;
        let row = lane.row(&self.bytes, self.at);
        Some((row[..2] == *prefix).then_some(row[2]))
    }

    fn in_frame(&self, prefix: &[TermId; 2], key: TermId) -> Option<bool> {
        let Some(lane) = self.lane else {
            return self.ordinary.in_frame(prefix, key);
        };
        let target = [prefix[0], prefix[1], key];
        if !lane.covers(target) {
            return None;
        }
        self.points.set(self.points.get() + 1);
        Some(lane.row(&self.bytes, lane.locate(&self.bytes, target)) == target)
    }

    fn frame_work(&self) -> FrameWork {
        FrameWork {
            members: self.points.get(),
            ..self.work
        }
    }
}

#[cfg(test)]
mod tests;
