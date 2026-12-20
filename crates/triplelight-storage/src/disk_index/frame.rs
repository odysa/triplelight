//! One checked V5 predicate frame per direction. No posting allocation
//! or graph-wide directory beyond the existing index fences.
use super::{BLOCK_ROWS, Cursor, DiskIndex, READ_INDEX, invalid, read_exact_at_traced, timed_read};
use crate::{Probe, block_codec, model::TermId};
use std::{cell::Cell, io};
use triplelight_core::storage::FrameWork;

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
        let width = usize::from(flags & 127);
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
            rotate: if flags & 128 == 0 { 0 } else { 4 },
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
    ordinary: Cursor<'a, 3>,
    bytes: [u8; CAP + 8],
    lane: Option<Lane>,
    at: usize,
    work: FrameWork,
    points: Cell<u64>,
}

impl DiskIndex<3> {
    pub(crate) fn frame_probe(
        &self,
        reserve: &mut dyn FnMut(usize) -> bool,
    ) -> Box<dyn Probe + '_> {
        if !self.compressed
            || self.legacy_sha256.is_some()
            || self.osp.is_some()
            || !reserve(size_of::<Packed>() - size_of::<Cursor<3>>())
        {
            return Box::new(self.cursor());
        }
        Box::new(Packed {
            ordinary: self.cursor(),
            bytes: [0; CAP + 8],
            lane: None,
            at: 0,
            work: FrameWork::default(),
            points: Cell::new(0),
        })
    }
}

impl Packed<'_> {
    fn load(&mut self, key: Row) -> io::Result<Option<Lane>> {
        let index = self.ordinary.index;
        let i = index.last_keys.partition_point(|row| row < &key);
        let Some(&last) = index.last_keys.get(i) else {
            return Ok(None);
        };
        if i == 0 || (i as u64 + 1) * BLOCK_ROWS > index.rows {
            return Ok(None);
        }
        let previous = index.last_keys[i - 1];
        if previous[0] != key[0] || last[0] != key[0] {
            return Ok(None);
        }
        let meta = &index.blocks[i];
        let n = meta.length as usize;
        if !(HEADER..=CAP).contains(&n) {
            return Ok(None);
        }
        self.work.reads += 1;
        timed_read(READ_INDEX, || {
            read_exact_at_traced(
                &index.file,
                &mut self.bytes[..n],
                meta.offset,
                index.trace_slot,
            )?;
            if block_codec::crc32c(&self.bytes[..n]) != meta.checksum {
                return Err(invalid("index block checksum mismatch"));
            }
            Lane::checked(&self.bytes, n, previous, last)
        })
    }
}

impl Probe for Packed<'_> {
    fn count(&mut self, prefix: &[TermId]) -> io::Result<u64> {
        self.ordinary.count(prefix)
    }

    fn seek(&mut self, prefix: &[TermId], target: TermId) -> io::Result<Option<TermId>> {
        let [p, x] = prefix else {
            return self.ordinary.seek_value(prefix, target);
        };
        let key = [*p, *x, target];
        if !self.lane.is_some_and(|lane| lane.covers(key)) {
            // Invalidate the old view before the first possible overwrite.
            self.lane = None;
            self.lane = self.load(key)?;
        }
        let Some(lane) = self.lane else {
            return self.ordinary.seek_value(prefix, target);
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
