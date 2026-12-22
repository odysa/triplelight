//! Lift a selected wavelet leaf into a source mask. Distinct (S,P,O)
//! implies at most one match per row. A borrow through the row's bits
//! therefore transfers the mask to its end delimiter without select.
mod flow;
mod fork;
mod path;
mod stream;
use super::super::Relation;
use super::{inspect, Bits, Matrix, Span};
use crate::contract::Work;
pub(in super::super) use flow::SubjectFlow;
pub(in super::super) use path::RowPath;
use std::sync::OnceLock;

#[inline]
fn low(n: usize) -> u64 {
    if n == 0 {
        0
    } else {
        u64::MAX >> (64 - n)
    }
}

/// Position of a set bit in an 8-bit lane by population rank.
const SELECT: [[u8; 8]; 256] = {
    let mut table = [[0; 8]; 256];
    let mut b = 1usize;
    while b < 256 {
        let mut x = b;
        let mut i = 0;
        while x != 0 {
            table[b][i] = x.trailing_zeros() as u8;
            x &= x - 1;
            i += 1;
        }
        b += 1;
    }
    table
};

#[inline]
fn deposit(mut src: u64, positions: u64) -> u64 {
    const ONES: u64 = 0x0101_0101_0101_0101;
    const GUARD: u64 = ONES << 7;
    let pairs = positions - ((positions >> 1) & 0x5555_5555_5555_5555);
    let counts = (pairs & 0x3333_3333_3333_3333) + ((pairs >> 2) & 0x3333_3333_3333_3333);
    let prefix = ((counts + (counts >> 4)) & 0x0f0f_0f0f_0f0f_0f0f).wrapping_mul(ONES);
    let mut out = 0;
    while src != 0 {
        let rank = src.trailing_zeros() as u64;
        let shift = 8 * ((((rank * ONES) | GUARD) - prefix) & GUARD).count_ones();
        let skipped = ((prefix << 8) >> shift) & 255;
        let lane = ((positions >> shift) & 255) as usize;
        let bit = SELECT[lane][(rank - skipped) as usize];
        out |= 1 << (shift + bit as u32);
        src &= src - 1;
    }
    out
}

#[inline]
pub(in super::super) fn scatter(src: u64, positions: u64) -> u64 {
    if src.count_ones() <= 3 {
        deposit(src, positions)
    } else {
        stream::lane_deposit(src, positions)
    }
}

#[inline]
fn extract(mut src: u64, positions: u64) -> u64 {
    let mut out = 0;
    while src != 0 {
        let bit = src.isolate_lowest_one();
        out |= 1 << (positions & (bit - 1)).count_ones();
        src ^= bit;
    }
    out
}

pub(in super::super) struct Mask {
    n: usize,
    words: Vec<u64>,
}

impl Mask {
    pub(in super::super) fn pull(
        &self,
        parent: Span,
        w: &mut Work,
        mut plane: impl FnMut(usize, usize, &mut Work) -> u64,
    ) -> Self {
        let mut out = Mask::new(parent.len(), false, w);
        let mut rank = 0;
        for (i, start) in parent.clone().step_by(64).enumerate() {
            let width = (parent.end - start).min(64);
            let available = plane(start, width, w);
            let n = available.count_ones() as usize;
            if n == 0 {
                continue;
            }
            let all = low(n);
            let chosen = self.at(rank) & all;
            if chosen != 0 {
                out.words[i] = if chosen == all {
                    available
                } else {
                    deposit(chosen, available)
                };
            }
            rank += n;
        }
        debug_assert_eq!(rank, self.n);
        out
    }

    fn new(n: usize, full: bool, w: &mut Work) -> Self {
        // Charge a temporary position per logical bit, including zeros.
        w.buffered += n as u64;
        let mut words = vec![if full { u64::MAX } else { 0 }; n.div_ceil(64) + 1];
        words[n / 64] &= low(n % 64);
        Self { n, words }
    }

    #[inline]
    fn at(&self, i: usize) -> u64 {
        let x = self.words[i / 64] >> (i % 64);
        if i.is_multiple_of(64) {
            x
        } else {
            x | (self.words[i / 64 + 1] << (64 - i % 64))
        }
    }

    #[inline]
    fn append(&mut self, i: usize, x: u64) {
        self.words[i / 64] |= x << (i % 64);
        if !i.is_multiple_of(64) {
            self.words[i / 64 + 1] |= x >> (64 - i % 64);
        }
    }
}

impl Bits {
    pub(in super::super) fn slice(&self, start: usize, count: usize, w: &mut Work) -> u64 {
        if count == 0 {
            return 0;
        }
        let mut v = inspect(&self.words, start / 64, w) >> (start % 64);
        if start % 64 + count > 64 {
            v |= inspect(&self.words, start / 64 + 1, w) << (64 - start % 64);
        }
        v & low(count)
    }

    fn invert_mask(&self, parent: Span, one: bool, child: &Mask, w: &mut Work) -> Mask {
        child.pull(parent, w, |start, width, w| {
            let bits = self.slice(start, width, w);
            if one {
                bits
            } else {
                bits ^ low(width)
            }
        })
    }

    /// A cut-aligned range contains complete groups. Mark each last
    /// position, subtract the selected bit, then extract the cleared
    /// markers. A selected group cannot borrow across its end.
    fn owners(&self, range: Span, groups: usize, selected: Mask, w: &mut Work) -> Mask {
        debug_assert_eq!(range.len(), selected.n);
        if selected.n == groups {
            return selected;
        }
        let mut out = Mask::new(groups, false, w);
        let mut borrow = false;
        let mut rank = 0;
        for (i, start) in range.clone().step_by(64).enumerate() {
            let count = (range.end - start).min(64);
            let last = range.end - start == count;
            let mut ends = self.slice(start + 1, count - last as usize, w);
            if last {
                ends |= 1 << (count - 1);
            }
            let (x, b) = ends.overflowing_sub(selected.words[i]);
            let (x, c) = x.overflowing_sub(borrow as u64);
            borrow = b || c;
            let hits = ends & !x;
            if hits != 0 {
                out.append(rank, extract(hits, ends));
            }
            rank += ends.count_ones() as usize;
        }
        debug_assert_eq!(rank, groups);
        debug_assert!(!borrow);
        out
    }
}

impl Matrix {
    pub(in super::super) fn selected_positions(
        &self,
        n: usize,
        code: usize,
        w: &mut Work,
        mut take: impl FnMut(usize, &mut Work),
    ) {
        let selected = self.lift(0..n, code, None, w);
        for (i, mut word) in selected.words.into_iter().enumerate() {
            while word != 0 {
                take(64 * i + word.trailing_zeros() as usize, w);
                word &= word - 1;
            }
        }
    }

    fn lift(&self, mut span: Span, code: usize, child: Option<Mask>, w: &mut Work) -> Mask {
        let route = self.path(code);
        let mut path = Vec::with_capacity(route.planes.len());
        for (d, bits) in route.planes.iter().enumerate() {
            let offset = route.shift(d);
            span = span.start - offset..span.end - offset;
            let bit = (route.code >> self.shift(d)) & 1;
            path.push((span.clone(), bit == 1));
            span = bits.split(span, w)[bit].clone();
        }
        w.buffered += 2 * path.len() as u64;
        let mut selected = child.unwrap_or_else(|| Mask::new(span.len(), true, w));
        debug_assert_eq!(selected.n, span.len());
        for (layer, (interval, one)) in route.planes.iter().zip(path).rev() {
            selected = layer.invert_mask(interval, one, &selected, w);
        }
        selected
    }
}

impl Relation {
    fn subject_mask(&self, (p, o): (usize, usize), w: &mut Work) -> Mask {
        let m = self.subjects.len();
        let groups = self.predicates.map(0..m, p, w);
        let edges = self.bands.starts().expand(groups.clone(), w);
        let matching = self.bands.flat().unwrap().lift(edges.clone(), o, None, w);
        let ps = self.bands.starts().owners(edges, groups.len(), matching, w);
        let sp = self.predicates.lift(0..m, p, Some(ps), w);
        self.subjects.owners(0..m, self.domain[0].len(), sp, w)
    }

    pub(in super::super) fn want_lift(&self, a: usize, b: usize) -> bool {
        // Do not displace either empty or dense-domain certificates.
        if self.forest.is_some()
            || self.bands.flat().is_none()
            || a.min(b) == 0
            || a.max(b) == self.domain[0].len()
            || self.bands.starts().len() > 1 << 24
        {
            return false;
        }
        static MODE: OnceLock<u8> = OnceLock::new();
        let mode = MODE.get_or_init(|| match std::env::var("TL_SUCCINCT_LIFT").as_deref() {
            Ok("all") => 2,
            Ok("auto") => 1,
            _ => 0,
        });
        *mode == 2 || (*mode == 1 && a.min(b) >= self.bands.starts().len().div_ceil(2048).max(128))
    }

    pub(in super::super) fn lifted_count(
        &self,
        a: (usize, usize),
        b: (usize, usize),
        w: &mut Work,
    ) -> u64 {
        let left = self.subject_mask(a, w);
        let right = self.subject_mask(b, w);
        left.words
            .iter()
            .zip(&right.words)
            .map(|(x, y)| (x & y).count_ones() as u64)
            .sum()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn deposit_and_extract_are_inverse_on_sublists() {
        let mut x = 0x3021_c0de_5022_cafeu64;
        for _ in 0..30000 {
            x ^= x << 13;
            x ^= x >> 7;
            x ^= x << 17;
            let src = x.rotate_left(23) & low(x.count_ones() as usize);
            let out = deposit(src, x);
            assert_eq!(out & !x, 0);
            assert_eq!(extract(out, x), src);
        }
    }

    #[test]
    fn weighted_ownership_across_unaligned_word_boundaries() {
        for start in [0, 1, 35, 63, 64, 121] {
            let mut cuts = Vec::new();
            let mut next = start;
            for k in [1, 1, 1, 205, 99, 64, 128, 33, 14, 7, 8, 129, 193] {
                cuts.push(next);
                next += k;
            }
            let bits = Bits::starts(next + 9, cuts.iter().copied());
            let mut w = Work::default();
            for pattern in 0..1usize << cuts.len() {
                let mut mask = Mask::new(next - start, false, &mut w);
                for (i, &s) in cuts.iter().enumerate() {
                    if (pattern >> i) & 1 == 0 {
                        continue;
                    }
                    let end = cuts.get(i + 1).copied().unwrap_or(next);
                    let pos = s - start + pattern % (end - s);
                    mask.append(pos, 1);
                }
                let labels = bits.owners(start..next, cuts.len(), mask, &mut w);
                assert_eq!(labels.words[0], pattern as u64);
            }
        }
    }
}
