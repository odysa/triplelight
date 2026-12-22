//! Within a fixed predicate, the ith subject rank is at least i.
//! Encode the nondecreasing differences, sampling every 64th one.
//! A pathological gap can refuse just one select to the original X.
use super::super::super::super::bits::scatter;
use super::{masks, pages, Cost, Monotone, PackedWork, Predicates, Relation, Span, Work};
use std::mem::size_of;
#[cfg(test)]
mod tests;

const NONE: u32 = u32::MAX;
const STEP: usize = 64;
const SCAN: usize = 8;

#[derive(Default)]
struct Shape {
    words: usize,
    anchors: usize,
}

#[derive(Clone, Copy)]
#[repr(C)]
struct Bin {
    base: u32,
    gap: u32,
    low: u32,
    high: u32,
    sample: u32,
    shift: u32,
}

impl Shape {
    // For m<=u32::MAX, P<=65536 and S<=m, the shifts are at most 31.
    // Unary length is <3g for each g-row bin. Words are bounded by
    // 34m/64 + 2P and anchors by m/64 + P, both below u32::MAX.
    fn assign(&mut self, subjects: usize, span: Span) -> Bin {
        let g = span.len();
        let gap = subjects - g;
        let shift = ((gap + 1) / g).max(1).ilog2();
        let low = self.words;
        self.words += (g * shift as usize).div_ceil(64);
        let high = self.words;
        let sample = if gap >> shift == 0 {
            NONE
        } else {
            let start = self.anchors;
            self.words += (g + (gap >> shift)).div_ceil(64);
            self.anchors += g.div_ceil(STEP);
            start as u32
        };
        Bin {
            base: span.start as u32,
            gap: gap as u32,
            low: low as u32,
            high: high as u32,
            sample,
            shift,
        }
    }

    fn slots(&self, groups: usize, predicates: usize) -> usize {
        2 * self.words
            + self.anchors
            + predicates * (size_of::<Bin>() / 4)
            + pages(groups)
            + 2 * masks(groups, predicates)
    }
}

struct Data {
    words: Vec<u64>,
    samples: Vec<u32>,
}

impl Data {
    fn new(shape: &Shape) -> Self {
        Self {
            words: vec![0; shape.words],
            samples: vec![0; shape.anchors],
        }
    }

    fn put(&mut self, bin: Bin, i: usize, s: u32, price: &mut PackedWork) -> bool {
        let rank = i - bin.base as usize;
        let Some(gap) = s.checked_sub(rank as u32) else {
            return false;
        };
        if gap > bin.gap {
            return false;
        }
        let d = bin.shift as usize;
        if d != 0 {
            let low = u64::from(gap) & ((1 << d) - 1);
            let offset = rank * d;
            let word = bin.low as usize + offset / 64;
            let bit = offset % 64;
            self.words[word] |= low << bit;
            price.stores += 1;
            if bit + d > 64 {
                self.words[word + 1] |= low >> (64 - bit);
                price.stores += 1;
            }
        }
        if bin.sample != NONE {
            let position = rank + (gap as usize >> d);
            self.words[bin.high as usize + position / 64] |= 1 << (position % 64);
            price.stores += 1;
            if rank.is_multiple_of(STEP) {
                self.samples[bin.sample as usize + rank / STEP] = position as u32;
                price.stores += 1;
            }
        }
        true
    }

    #[inline]
    fn upper(&self, bin: Bin, rank: usize, price: &mut PackedWork) -> Option<usize> {
        if bin.sample == NONE {
            return Some(0);
        }
        let start = self.samples[bin.sample as usize + rank / STEP] as usize;
        price.anchors += 1;
        let mut rest = rank % STEP;
        if rest == 0 {
            return Some(start - rank);
        }
        let mut mask = u64::MAX << (start % 64);
        for j in start / 64..start / 64 + SCAN {
            let word = self.words[bin.high as usize + j] & mask;
            price.upper += 1;
            let count = word.count_ones() as usize;
            if rest < count {
                let bit = scatter(1 << rest, word).trailing_zeros() as usize;
                return Some(64 * j + bit - rank);
            }
            rest -= count;
            mask = u64::MAX;
        }
        None
    }

    #[inline]
    fn get(&self, bin: Bin, i: usize, price: &mut PackedWork) -> Option<u32> {
        let rank = i - bin.base as usize;
        let high = self.upper(bin, rank, price)?;
        let d = bin.shift as usize;
        let mut low = 0;
        if d != 0 {
            let offset = rank * d;
            let word = bin.low as usize + offset / 64;
            let bit = offset % 64;
            low = self.words[word] >> bit;
            price.lower += 1;
            if bit + d > 64 {
                low |= self.words[word + 1] << (64 - bit);
                price.lower += 1;
            }
            low &= (1 << d) - 1;
        }
        Some((rank + (high << d) + low as usize) as u32)
    }
}

pub(in super::super) struct Packed {
    predicates: Predicates,
    bins: Vec<Bin>,
    data: Data,
}

impl Packed {
    pub(in super::super) fn charge(index: &Relation, w: &mut Work) -> Option<(usize, usize)> {
        let mut shape = Shape::default();
        Predicates::intervals(index, w, |_, span| {
            shape.assign(index.domain[0].len(), span);
        })?;
        let live = shape.slots(index.subjects.len(), index.domain[1].len());
        Some((
            live + Monotone::source_bytes(&index.subjects, &index.predicates) / 4,
            live,
        ))
    }

    pub(in super::super) fn new(
        index: &Relation,
        live: usize,
        cost: &mut Cost,
        w: &mut Work,
    ) -> Option<Self> {
        let mut shape = Shape::default();
        let mut bins = Vec::with_capacity(index.domain[1].len());
        let predicates = Predicates::build(index, w, |span| {
            bins.push(shape.assign(index.domain[0].len(), span))
        })?;
        if shape.slots(index.subjects.len(), bins.len()) != live {
            return None;
        }
        let mut data = Data::new(&shape);
        let mut last = None;
        let mut valid = true;
        let stats = Monotone::source(&index.subjects, &index.predicates, w, |i, s| {
            let p = predicates.at(i);
            let bin = bins[p as usize];
            valid &= match last {
                Some((q, row, t)) if p == q => row + 1 == i && t < s,
                _ => i == bin.base as usize,
            };
            last = Some((p, i, s));
            valid = valid && data.put(bin, i, s, &mut cost.packed);
        });
        cost.observe(index, &stats);
        cost.packed.words = shape.words as u64;
        cost.packed.samples = shape.anchors as u64;
        w.buffered += bins.len() as u64 + cost.packed.stores;
        valid.then_some(Self {
            predicates,
            bins,
            data,
        })
    }

    #[inline]
    pub(in super::super) fn resolve(
        &self,
        index: &Relation,
        ordinal: u32,
        object: u32,
        cost: &mut Cost,
        w: &mut Work,
    ) -> [u32; 3] {
        let i = ordinal as usize;
        let p = self.predicates.at(i);
        let s = self
            .data
            .get(self.bins[p as usize], i, &mut cost.packed)
            .unwrap_or_else(|| {
                let before = w.read_bytes;
                let (s, check) = index.label(i, w);
                debug_assert_eq!(p as usize, check);
                cost.packed.fallback += 1;
                cost.packed.reads += w.read_bytes - before;
                s as u32
            });
        [s, p, object]
    }
}
