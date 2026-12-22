//! Within a fixed predicate, the ith subject rank is at least i.
//! Encode the nondecreasing differences, sampling every 64th one.
//! A pathological gap can refuse just one select to the original X.
use super::super::super::super::bits::scatter;
use super::{masks, pages, Cost, Monotone, PackedWork, Predicates, Relation, Span, Work};
use std::mem::size_of;
mod slab;
#[cfg(test)]
mod tests;
use slab::Slab;

const NONE: u32 = u32::MAX;
const STEP: usize = 64;
const SCAN: usize = 8;

#[derive(Default, PartialEq, Eq)]
struct Shape {
    slab: Option<usize>,
    words: usize,
    anchors: usize,
}

#[derive(Clone, Copy, Default)]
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
            self.anchors += if self.slab.is_some() {
                Slab::count(g, gap >> shift)
            } else {
                g.div_ceil(STEP)
            };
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
    slab: Option<Slab>,
    words: Vec<u64>,
    samples: Vec<u32>,
}

impl Data {
    fn new(shape: &Shape) -> Self {
        Self {
            slab: shape.slab.map(Slab::new),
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
            if let Some(slab) = &mut self.slab {
                slab.record(bin, rank, position, &mut self.samples, price);
            } else if rank.is_multiple_of(STEP) {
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
        let (first, mut rest, mut mask, words) = if let Some(slab) = &self.slab {
            let (first, rest) = slab.locate(bin, rank, &self.samples, price);
            (first, rest, u64::MAX, slab::WORDS)
        } else {
            let start = self.samples[bin.sample as usize + rank / STEP] as usize;
            price.anchors += 1;
            let rest = rank % STEP;
            if rest == 0 {
                return Some(start - rank);
            }
            (start / 64, rest, u64::MAX << (start % 64), SCAN)
        };
        for j in first..first + words {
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
        assert!(self.slab.is_none(), "unary target escaped its owning slab");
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

pub(in super::super) struct Quote {
    shape: Shape,
    leaves: bool,
}

impl Quote {
    pub(in super::super) fn new(
        index: &Relation,
        leaves: bool,
        slab: bool,
        w: &mut Work,
    ) -> Option<Self> {
        let m = index.subjects.len();
        let s = index.domain[0].len();
        let mut shape = Shape {
            slab: slab.then_some(s),
            ..Shape::default()
        };
        if leaves {
            // The prefix splitting recursion visits disjoint leaves in
            // a nonnumeric order. Both width sums ignore leaf order.
            let mut count = 0;
            let mut total = 0;
            let mut valid = true;
            index.predicates.owner_intervals(0..m, w, |span| {
                if span.is_empty() || span.len() > s || span.end > m {
                    valid = false;
                    return;
                }
                count += 1;
                total += span.len();
                shape.assign(s, span);
            });
            if !valid || count != index.domain[1].len() || total != m {
                return None;
            }
        } else {
            Predicates::intervals(
                index,
                w,
                |p, w| index.p_rows(p, w),
                |_, span| {
                    shape.assign(s, span);
                },
            )?;
        }
        Some(Self { shape, leaves })
    }
    pub(in super::super) fn slots(&self, index: &Relation) -> (usize, usize) {
        let live = self
            .shape
            .slots(index.subjects.len(), index.domain[1].len());
        (
            live + Monotone::source_bytes(&index.subjects, &index.predicates) / 4,
            live,
        )
    }
}

impl Packed {
    pub(in super::super) fn new(
        index: &Relation,
        quote: Quote,
        cost: &mut Cost,
        w: &mut Work,
    ) -> Option<Self> {
        let s = index.domain[0].len();
        let p_count = index.domain[1].len();
        let mut shape = Shape {
            slab: quote.shape.slab,
            ..Shape::default()
        };
        let mut bins = Vec::with_capacity(p_count);
        let early = if quote.leaves {
            w.buffered += p_count as u64;
            bins.resize(
                p_count,
                Bin {
                    base: NONE,
                    ..Bin::default()
                },
            );
            None
        } else {
            Some(Predicates::build(
                index,
                w,
                |p, w| index.p_rows(p, w),
                |span| bins.push(shape.assign(s, span)),
            )?)
        };
        let mut data = Data::new(&quote.shape);
        let mut last = None;
        let mut valid = true;
        let stats = Monotone::source(
            &index.subjects,
            &index.predicates,
            w,
            |key, span, i, subject| {
                if !valid {
                    return;
                }
                let p = if let Some(table) = &early {
                    table.at(i) as usize
                } else {
                    if key >= p_count {
                        valid = false;
                        return;
                    }
                    if i == span.start {
                        // This leaf is the sole writer of the predicate's
                        // data. Preserve its numeric PS address in the bin.
                        if bins[key].base != NONE {
                            valid = false;
                            return;
                        }
                        bins[key] = shape.assign(s, span.clone());
                    }
                    key
                };
                let bin = bins[p];
                valid = match last {
                    Some((q, row, t)) if p == q => row + 1 == i && t < subject,
                    _ => i == bin.base as usize,
                };
                last = Some((p, i, subject));
                valid = valid && data.put(bin, i, subject, &mut cost.packed);
            },
        );
        if !valid || shape != quote.shape {
            return None;
        }
        let predicates = match early {
            Some(prepared) => prepared,
            None => Predicates::build(
                index,
                w,
                |p, _| {
                    let bin = bins[p];
                    let start = bin.base as usize;
                    start..start + s - bin.gap as usize
                },
                |_| {},
            )?,
        };
        cost.observe(index, &stats);
        cost.packed.words = shape.words as u64;
        cost.packed.samples = shape.anchors as u64;
        w.buffered += bins.len() as u64 + cost.packed.stores;
        Some(Self {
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
