//! Each occurrence has one local source coordinate in vertical bit
//! planes. The first word of a chunk marks the last occurrences of
//! distinct targets. Subtraction propagates a selected source bit
//! exactly through the end of its own target, even across chunks.
use super::super::{
    image::{guard, Field, Input, Sink},
    packed::{lower, Draft, Packed},
};
use super::pruning::Mask;
use super::selector::{Circuit, Projection};
use crate::contract::Work;
use std::{io, ops::Range};

pub(super) struct Writer {
    bits: usize,
    data: Vec<u64>,
}

impl Writer {
    pub(super) fn new(bits: usize, count: usize) -> Self {
        Self {
            bits,
            data: vec![0; (bits + 1) * count.div_ceil(64)],
        }
    }

    pub(super) fn push(&mut self, at: usize, row: usize, last: bool) {
        let base = (at / 64) * (self.bits + 1);
        let mask = 1u64 << (at % 64);
        if last {
            self.data[base] |= mask;
        }
        for bit in 0..self.bits {
            if row >> bit & 1 != 0 {
                self.data[base + 1 + bit] |= mask;
            }
        }
    }

    /// The symbolic pass has already counted all terminal bits.
    pub(super) fn finish_known(self, terminals: usize) -> Stream {
        let mut ends = Draft::blank(self.data.len() / (self.bits + 1), terminals as u64);
        let mut sum = 0u64;
        for (i, words) in self.data.chunks_exact(self.bits + 1).enumerate() {
            sum += u64::from(words[0].count_ones());
            ends.put(i, sum);
        }
        debug_assert_eq!(sum, terminals as u64);
        Stream {
            bits: self.bits,
            data: self.data,
            ends: ends.finish(),
        }
    }

    pub(super) fn finish(self) -> Stream {
        let mut sum = 0;
        let ends: Vec<_> = self
            .data
            .chunks_exact(self.bits + 1)
            .map(|words| {
                sum += u64::from(words[0].count_ones());
                sum
            })
            .collect();
        Stream {
            bits: self.bits,
            data: self.data,
            ends: Packed::new(&ends),
        }
    }
}

pub(super) struct Stream {
    bits: usize,
    data: Vec<u64>,
    ends: Packed,
}

fn select(mut mask: u64, n: usize) -> usize {
    // Choose the nth one without looking at other chunks.
    let mut remaining = n;
    let mut pos = 0;
    for stride in [32, 16, 8, 4, 2, 1] {
        let low = (mask & ((1u64 << stride) - 1)).count_ones() as usize;
        if low <= remaining {
            remaining -= low;
            mask >>= stride;
            pos += stride;
        }
    }
    pos
}

impl Stream {
    pub(super) fn plane(&self, block: usize, bit: usize) -> u64 {
        debug_assert!(bit < self.bits);
        self.data[block * (self.bits + 1) + 1 + bit]
    }

    /// Use the packed words in order. The scanner must own the
    /// boundary word across neighboring source bands.
    pub(super) fn blocks(&self) -> impl ExactSizeIterator<Item = &[u64]> {
        self.data.chunks_exact(self.bits + 1)
    }

    pub(super) fn selected(
        &self,
        block: usize,
        live: u64,
        rows: &mut Projection,
        w: &mut Work,
    ) -> u64 {
        let at = block * (self.bits + 1) + 1;
        let mut cached = [0u64; super::choice::MAX_BITS];
        let planes = &mut cached[..self.bits];
        planes.copy_from_slice(&self.data[at..at + self.bits]);
        w.read_bytes += 8 * self.bits as u64;
        rows.matching(planes, live)
    }

    pub(super) fn save(&self, sink: &mut Sink) -> io::Result<()> {
        self.ends.save(sink, Field::Index)?;
        for &word in &self.data {
            sink.put(&word.to_le_bytes(), Field::Data)?;
        }
        Ok(())
    }
    pub(super) fn open(
        src: &mut Input,
        bits: usize,
        count: usize,
        distinct: usize,
    ) -> io::Result<Self> {
        let ends = Packed::open(src)?;
        let blocks = count.div_ceil(64);
        guard(ends.len() == blocks)?;
        let data: Vec<_> = src
            .take(8 * blocks * (bits + 1))?
            .as_chunks::<8>()
            .0
            .iter()
            .map(|b| u64::from_le_bytes(*b))
            .collect();
        let mut n = 0;
        for t in 0..blocks {
            let mask = data[t * (bits + 1)];
            if t + 1 == blocks {
                let top = (count - 1) % 64;
                guard(mask >> top == 1)?;
            }
            n += mask.count_ones() as usize;
            guard(ends.get(t, &mut Work::default()) == n as u64)?;
        }
        guard(n == distinct)?;
        Ok(Self { bits, data, ends })
    }

    pub(super) fn position(&self, q: usize, w: &mut Work) -> usize {
        if q == 0 {
            return 0;
        }
        let block = lower(0, self.ends.len(), |b| self.ends.get(b, w) < q as u64);
        let before = self.before(block, w);
        let end = self.terminal(block, w);
        64 * block + select(end, q - before - 1) + 1
    }

    fn before(&self, block: usize, w: &mut Work) -> usize {
        if block == 0 {
            0
        } else {
            self.ends.get(block - 1, w) as usize
        }
    }

    pub(super) fn terminal(&self, block: usize, w: &mut Work) -> u64 {
        w.read_bytes += 8;
        self.data[block * (self.bits + 1)]
    }

    pub(super) fn finish_at(&self, start: usize, w: &mut Work) -> usize {
        let mut block = start / 64;
        let mut bits = self.terminal(block, w) & (u64::MAX << (start % 64));
        while bits == 0 {
            block += 1;
            bits = self.terminal(block, w);
        }
        64 * block + bits.trailing_zeros() as usize + 1
    }

    pub(super) fn local(&self, slot: usize, w: &mut Work) -> usize {
        let at = (slot / 64) * (self.bits + 1);
        let mut row = 0;
        for i in 0..self.bits {
            row |= (((self.data[at + i + 1] >> (slot % 64)) & 1) as usize) << i;
        }
        w.read_bytes += 8 * self.bits as u64;
        row
    }

    pub(super) fn hits(&self, span: Range<usize>, first: usize, last: usize) -> Hits<'_> {
        let mask = (1 << self.bits) - 1;
        let a = first & mask;
        let b = last & mask;
        Hits {
            stream: self,
            masks: [None, None],
            span,
            a: a.min(b),
            b: a.max(b),
            borrow: false,
            pending: 0,
            ends: 0,
            before: 0,
        }
    }

    /// One visit per edge word. Mark the anchor's single occurrence
    /// per target and count every chosen witness of that same target.
    pub(super) fn fold(
        &self,
        span: Range<usize>,
        anchor: usize,
        mut selected: Circuit,
        w: &mut Work,
    ) -> u64 {
        let mut state = Fold::new();
        let mut total = 0;
        let mut cached = [0u64; super::choice::MAX_BITS];
        for block in span.start / 64..span.end.div_ceil(64) {
            let lo = span.start.saturating_sub(64 * block);
            let hi = (span.end - 64 * block).min(64);
            let live = (u64::MAX << lo) & (u64::MAX >> (64 - hi));
            let at = block * (self.bits + 1);
            let ends = self.data[at] & live;
            let planes = &mut cached[..self.bits];
            planes.copy_from_slice(&self.data[at + 1..at + 1 + self.bits]);
            w.read_bytes += 8 * (1 + self.bits) as u64;
            let mut marks = live;
            for (i, &p) in planes.iter().enumerate() {
                marks &= if anchor >> i & 1 != 0 { p } else { !p };
            }
            let witnesses = selected.evaluate(planes) & live;
            total += state.step(ends, marks, witnesses, 1 << lo);
        }
        debug_assert!(!state.borrow && state.deferred == 0);
        total
    }
}

/// A local ordinal iterator. Only the enumerating path loads target
/// ranks. Counting stays entirely on the bit planes and terminators.
pub(super) struct Hits<'a> {
    stream: &'a Stream,
    masks: [Option<Mask<'a>>; 2],
    span: Range<usize>,
    a: usize,
    b: usize,
    borrow: bool,
    pending: u64,
    ends: u64,
    before: usize,
}

fn propagate(ends: u64, marks: u64, borrow: &mut bool) -> u64 {
    let (v, a) = ends.overflowing_sub(marks);
    let (v, b) = v.overflowing_sub(u64::from(*borrow));
    *borrow = a || b;
    v ^ ends
}

/// A target straddling a word boundary has either seen its anchor
/// already or may see it later. Only a borrow and a population are
/// needed. No positions of deferred witnesses are retained.
struct Fold {
    borrow: bool,
    deferred: u64,
    starts_here: bool,
}

impl Fold {
    fn new() -> Self {
        Self {
            borrow: false,
            deferred: 0,
            starts_here: true,
        }
    }

    fn step(&mut self, ends: u64, marks: u64, witnesses: u64, first: u64) -> u64 {
        let starts = (ends << 1) | if self.starts_here { first } else { 0 };
        self.starts_here = ends >> 63 != 0;
        let suffix = propagate(ends, marks, &mut self.borrow);
        let mut prior = false;
        let prefix =
            propagate(starts.reverse_bits(), marks.reverse_bits(), &mut prior).reverse_bits();
        let mut count = u64::from((witnesses & (prefix | suffix)).count_ones());
        if prior {
            count += self.deferred;
        }
        if ends == 0 {
            self.deferred += u64::from(witnesses.count_ones());
        } else {
            let tail = witnesses
                .checked_shr(64 - ends.leading_zeros())
                .unwrap_or(0);
            self.deferred = u64::from(tail.count_ones());
        }
        count
    }
}

impl<'a> Hits<'a> {
    pub(super) fn pruned(mut self, mask: Option<Mask<'a>>) -> Self {
        self.masks[0] = mask;
        self
    }
    pub(super) fn combined(mut self, a: &Self, b: &Self) -> Self {
        if a.masks[0].is_some() && b.masks[0].is_some() {
            self.masks = [a.masks[0], b.masks[0]];
        }
        self
    }
    fn next_block(&mut self, w: &mut Work) -> Option<usize> {
        let first = self.span.start / 64;
        let Some(mask) = self.masks[0] else {
            return Some(first);
        };
        let a = mask.next(first, w);
        let b = self.masks[1].and_then(|other| other.next(first, w));
        let block = match (a, b) {
            (Some(x), Some(y)) => x.min(y),
            (Some(x), None) | (None, Some(x)) => x,
            (None, None) => return None,
        };
        if block * 64 >= self.span.end {
            return None;
        }
        if block > first {
            // Empty chunks do not generate a borrow. They cancel an
            // incoming borrow exactly when a terminal intervenes.
            if self.borrow && self.stream.before(block, w) != self.stream.before(first, w) {
                self.borrow = false;
            }
            self.span.start = block * 64;
        }
        Some(block)
    }

    fn chunk(&mut self, w: &mut Work) -> Option<(usize, u64)> {
        while !self.span.is_empty() {
            let block = self.next_block(w)?;
            let start = block * 64;
            let limit = (start + 64).min(self.span.end);
            let live = (u64::MAX << (self.span.start - start)) & (u64::MAX >> (start + 64 - limit));
            self.span.start = limit;
            let at = block * (self.stream.bits + 1);
            let (mut lower, mut upper) = (live, live);
            for bit in 0..self.stream.bits {
                let plane = self.stream.data[at + bit + 1];
                w.read_bytes += 8;
                lower &= if (self.a >> bit) & 1 != 0 {
                    plane
                } else {
                    !plane
                };
                upper &= if (self.b >> bit) & 1 != 0 {
                    plane
                } else {
                    !plane
                };
                if lower | upper == 0 {
                    break;
                }
            }
            let result = if self.a == self.b {
                lower
            } else if lower != 0 || self.borrow {
                let ends = self.stream.terminal(block, w) & live;
                propagate(ends, lower, &mut self.borrow) & upper
            } else {
                0
            };
            if result != 0 {
                return Some((block, result));
            }
        }
        debug_assert!(!self.borrow);
        None
    }

    pub(super) fn next(&mut self, w: &mut Work) -> Option<usize> {
        if self.pending == 0 {
            let (block, hits) = self.chunk(w)?;
            self.pending = hits;
            self.before = self.stream.before(block, w);
            self.ends = self.stream.terminal(block, w);
        }
        let preceding = (1u64 << self.pending.trailing_zeros()) - 1;
        self.pending &= self.pending - 1;
        Some(self.before + (self.ends & preceding).count_ones() as usize)
    }

    pub(super) fn count(&mut self, w: &mut Work) -> u64 {
        let mut count = u64::from(self.pending.count_ones());
        while let Some((_, hits)) = self.chunk(w) {
            count += u64::from(hits.count_ones());
        }
        count
    }
}

#[test]
fn exhaust_every_eight_bit_partition_and_distinct_origin_subset() {
    for ends in 128..256u64 {
        for marks in 0..256u64 {
            let mut marked = false;
            let mut valid = true;
            let mut truth = 0;
            for i in 0..8 {
                let bit = 1 << i;
                if marks & bit != 0 {
                    valid &= !marked;
                    marked = true;
                }
                if marked {
                    truth |= bit;
                }
                if ends & bit != 0 {
                    marked = false;
                }
            }
            if valid {
                let mut borrow = false;
                assert_eq!(propagate(ends, marks, &mut borrow), truth);
                assert!(!borrow);
            }
        }
    }
    let mut borrow = false;
    assert_eq!(propagate(0, 1 << 63, &mut borrow), 1 << 63);
    assert!(borrow);
    assert_eq!(propagate(0, 0, &mut borrow), u64::MAX);
    assert!(borrow);
    assert_eq!(propagate(7, 4, &mut borrow), 5);
    assert!(!borrow);
}

#[test]
fn every_small_partition_anchor_and_witness_subset() {
    for ends in 128..256u64 {
        for marks in 0..256u64 {
            let (mut first, mut active, mut covered, mut valid) = (0, false, 0u64, true);
            for i in 0..8 {
                if marks & (1 << i) != 0 {
                    valid &= !active;
                    active = true;
                }
                if ends & (1 << i) != 0 {
                    if active {
                        covered |= (1u64 << (i + 1)) - (1u64 << first);
                    }
                    first = i + 1;
                    active = false;
                }
            }
            if valid {
                for chosen in 0..256u64 {
                    let got = Fold::new().step(ends, marks, chosen, 1);
                    assert_eq!(got, u64::from((chosen & covered).count_ones()));
                }
            }
        }
    }
}

#[test]
fn deferred_prefixes_across_words_match_a_segment_oracle() {
    let mut seed = 6731u64;
    let mut random = || {
        seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
        seed >> 32
    };
    for start in 0..64 {
        for _ in 0..64 {
            let n = 300 + random() as usize % 1700;
            let mut ends = vec![0u64; n.div_ceil(64)];
            let mut marks = ends.clone();
            let witnesses: Vec<_> = ends.iter().map(|_| (random() << 32) | random()).collect();
            let mut lo = start;
            let mut expected = 0;
            while lo < n {
                let hi = n.min(lo + 1 + random() as usize % 190);
                ends[(hi - 1) / 64] |= 1 << ((hi - 1) % 64);
                if random() % 3 != 0 {
                    let mark = lo + random() as usize % (hi - lo);
                    marks[mark / 64] |= 1 << (mark % 64);
                    for i in lo..hi {
                        expected += (witnesses[i / 64] >> (i % 64)) & 1;
                    }
                }
                lo = hi;
            }
            let mut state = Fold::new();
            let mut actual = 0;
            for i in 0..ends.len() {
                let lo = if i == 0 { start } else { 0 };
                let live = (u64::MAX << lo) & (u64::MAX >> (64 - (n - i * 64).min(64)));
                actual += state.step(ends[i], marks[i], witnesses[i] & live, 1 << lo);
            }
            assert_eq!(actual, expected);
            assert_eq!(state.deferred, 0);
            assert!(!state.borrow);
        }
    }
}
