//! At most four working words per stripe. Stored lanes occupy whole
//! bytes, including at most seven zero bits on the right.
use super::LIMIT;
use crate::contract::Work;
use std::ops::Range;

#[derive(Default, Clone, Copy)]
pub(crate) struct Mask([u64; LIMIT / 64]);

pub(super) fn width(labels: usize) -> usize {
    (usize::BITS - (labels - 1).leading_zeros()) as usize
}

fn block(bytes: &[u8], i: usize, w: &mut Work) -> u64 {
    let mut buf = [0; 8];
    let raw = &bytes[i * 8..((i + 1) * 8).min(bytes.len())];
    buf[..raw.len()].copy_from_slice(raw);
    w.read_bytes += raw.len() as u64;
    u64::from_le_bytes(buf)
}

pub(super) fn mark(data: &mut [u8], i: usize) {
    data[i / 8] |= 1 << (i % 8);
}

pub(super) fn bit(data: &[u8], i: usize, w: &mut Work) -> bool {
    w.read_bytes += 1;
    data[i / 8] & (1 << (i % 8)) != 0
}

pub(super) fn canonical(lane: &[u8], bits: usize) -> bool {
    lane.len() == bits.div_ceil(8)
        && (bits.is_multiple_of(8) || lane.last().unwrap() >> (bits % 8) == 0)
}

impl Mask {
    pub(super) fn join(&mut self, other: Self) {
        for (a, b) in self.0.iter_mut().zip(other.0) {
            *a |= b;
        }
    }

    pub(super) fn hits(self, other: Self) -> bool {
        self.0
            .into_iter()
            .zip(other.0)
            .fold(0u64, |seen, (x, y)| seen | (x & y))
            != 0
    }

    pub(super) fn split(self, lane: Self) -> [Self; 2] {
        let mut zero = self;
        let mut one = self;
        for i in 0..self.0.len() {
            zero.0[i] &= !lane.0[i];
            one.0[i] &= lane.0[i];
        }
        [zero, one]
    }

    /// Pull an unaligned dense row in at most four word-sized pieces.
    pub(super) fn row(data: &[u8], start: usize, n: usize, w: &mut Work) -> Self {
        let mut out = Self::default();
        for (i, word) in out.0.iter_mut().take(n.div_ceil(64)).enumerate() {
            let lo = start + 64 * i;
            let width = (n - 64 * i).min(64);
            let block = &data[lo / 8..(lo + width).div_ceil(8)];
            w.read_bytes += block.len() as u64;
            let mut raw = [0; 16];
            raw[..block.len()].copy_from_slice(block);
            *word = (u128::from_le_bytes(raw) >> (lo % 8)) as u64 & (u64::MAX >> (64 - width));
        }
        out
    }

    pub(super) fn insert(&mut self, i: usize) {
        self.0[i / 64] |= 1u64 << (i % 64);
    }

    pub(super) fn contains(self, i: usize) -> bool {
        self.0[i / 64] & (1u64 << (i % 64)) != 0
    }

    pub(super) fn remove(&mut self, i: usize) {
        self.0[i / 64] &= !(1u64 << (i % 64));
    }

    /// Remove the first maximal run of set positions.
    pub(super) fn span(&mut self) -> Option<Range<usize>> {
        let start = self.next()?;
        let mut end = start + 1;
        while end < LIMIT {
            let word = &mut self.0[end / 64];
            let count = (*word >> (end % 64)).trailing_ones() as usize;
            if count == 0 {
                break;
            }
            *word &= !((u64::MAX >> (64 - count)) << (end % 64));
            end += count;
        }
        Some(start..end)
    }

    pub(super) fn interval(&mut self, r: Range<usize>) {
        if r.is_empty() {
            return;
        }
        for (i, word) in self
            .0
            .iter_mut()
            .enumerate()
            .take(r.end.div_ceil(64))
            .skip(r.start / 64)
        {
            let lo = r.start.saturating_sub(64 * i);
            let hi = (r.end - 64 * i).min(64);
            *word |= (u64::MAX << lo) & (u64::MAX >> (64 - hi));
        }
    }

    pub(super) fn intersect(&mut self, limits: Range<usize>) {
        let mut allowed = Self::default();
        allowed.interval(limits);
        for (a, b) in self.0.iter_mut().zip(allowed.0) {
            *a &= b;
        }
    }

    pub(super) fn filter(&mut self, lane: &[u8], one: bool, w: &mut Work) {
        for (i, v) in self.0.iter_mut().enumerate() {
            if *v != 0 {
                let bits = block(lane, i, w);
                *v &= if one { bits } else { !bits };
            }
        }
    }

    pub(super) fn count(self) -> usize {
        self.0.into_iter().map(|x| x.count_ones() as usize).sum()
    }

    pub(crate) fn word(&mut self) -> Option<(usize, u64)> {
        let i = self.0.iter().position(|&x| x != 0)?;
        Some((64 * i, std::mem::take(&mut self.0[i])))
    }

    pub(crate) fn next(&mut self) -> Option<usize> {
        let i = self.0.iter().position(|&x| x != 0)?;
        let v = &mut self.0[i];
        let id = i * 64 + v.trailing_zeros() as usize;
        *v &= *v - 1;
        Some(id)
    }
}

/// Ends of nonempty owner runs. A missing lane denotes equal lengths.
#[derive(Clone, Copy)]
pub(super) struct Runs<'a> {
    n: usize,
    labels: usize,
    lane: Option<&'a [u8]>,
}

impl<'a> Runs<'a> {
    pub(super) fn new(n: usize, labels: usize, lane: Option<&'a [u8]>) -> Self {
        Self { n, labels, lane }
    }

    pub(super) fn valid(self) -> bool {
        let Some(bits) = self.lane else {
            return self.n.is_multiple_of(self.labels);
        };
        canonical(bits, self.n)
            && bits.iter().map(|x| x.count_ones() as usize).sum::<usize>() == self.labels
            && bit(bits, self.n - 1, &mut Work::default())
    }

    /// Enumerate nonempty intervals once, in owner order.
    pub(super) fn visit(self, w: &mut Work, mut emit: impl FnMut(usize, Range<usize>)) {
        let Some(bits) = self.lane else {
            let step = self.n / self.labels;
            for i in 0..self.labels {
                emit(i, i * step..(i + 1) * step);
            }
            return;
        };
        let mut boundaries = Mask::default();
        boundaries.interval(0..self.n);
        boundaries.filter(bits, true, w);
        let mut start = 0;
        let mut owner = 0;
        while let Some(end) = boundaries.next() {
            emit(owner, start..end + 1);
            start = end + 1;
            owner += 1;
        }
        debug_assert_eq!(owner, self.labels);
    }

    pub(super) fn owner(self, i: usize, w: &mut Work) -> usize {
        if let Some(lane) = self.lane {
            let mut count = 0;
            for j in 0..i.div_ceil(64) {
                let bits = block(lane, j, w);
                count += (bits << (64 - (i - 64 * j).min(64))).count_ones() as usize;
            }
            count
        } else {
            i / (self.n / self.labels)
        }
    }

    pub(super) fn interval(self, rank: usize, w: &mut Work) -> Range<usize> {
        let Some(lane) = self.lane else {
            let size = self.n / self.labels;
            return rank * size..(rank + 1) * size;
        };
        let mut remaining = rank;
        let mut start = 0;
        for j in 0..self.n.div_ceil(64) {
            let mut bits = block(lane, j, w);
            let k = bits.count_ones() as usize;
            if k <= remaining {
                if k > 0 {
                    start = 64 * j + 64 - bits.leading_zeros() as usize;
                }
                remaining -= k;
                continue;
            }
            while remaining > 0 {
                start = 64 * j + bits.trailing_zeros() as usize + 1;
                bits &= bits - 1;
                remaining -= 1;
            }
            return start..64 * j + bits.trailing_zeros() as usize + 1;
        }
        unreachable!("validated positive degree runs")
    }
}
