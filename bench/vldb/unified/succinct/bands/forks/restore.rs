//! Invert overlapping projections as a stable interleave of whole
//! packets. A fork merges two sorted runs and sets one parent marker.
//! Only the smaller child by *edge count* needs an evacuation buffer.
use super::{Bands, Bits, Level, Span, Work};

struct Packets<'a> {
    cuts: Option<&'a Bits>,
    remaining: Span,
    current: usize,
    base: usize,
    word: u64,
}

impl<'a> Packets<'a> {
    fn new(cuts: Option<&'a Bits>, range: Span, reverse: bool) -> Self {
        let current = if reverse { range.end } else { range.start };
        let remaining = if reverse {
            range
        } else {
            range.start + 1..range.end
        };
        Self {
            cuts,
            remaining,
            current,
            base: 0,
            word: 0,
        }
    }

    fn next<const REVERSE: bool>(&mut self, w: &mut Work) -> Span {
        let edge = self.current;
        let Some(cuts) = self.cuts else {
            return if REVERSE {
                self.current -= 1;
                self.current..edge
            } else {
                self.current += 1;
                edge..self.current
            };
        };
        while self.word == 0 && !self.remaining.is_empty() {
            let n = self.remaining.len().min(64);
            self.base = if REVERSE {
                self.remaining.end -= n;
                self.remaining.end
            } else {
                let at = self.remaining.start;
                self.remaining.start += n;
                at
            };
            self.word = cuts.slice(self.base, n, w);
        }
        if REVERSE {
            debug_assert_ne!(self.word, 0);
            let at = 63 - self.word.leading_zeros() as usize;
            self.word ^= 1u64 << at;
            self.current = self.base + at;
            self.current..edge
        } else {
            self.current = if self.word == 0 {
                self.remaining.end
            } else {
                let at = self.base + self.word.trailing_zeros() as usize;
                self.word &= self.word - 1;
                at
            };
            edge..self.current
        }
    }
}

impl Level {
    pub(super) fn shape(&self) -> (usize, usize) {
        match self {
            Self::Ternary(t) => t.shape(),
            Self::Both(n) => (*n, *n),
            Self::Choice(r) => (r.len(), r.len() - r.ones()),
            Self::Branch(l, _) => (l.len(), l.ones()),
        }
    }

    pub(super) fn merge_runs(
        &self,
        values: &mut [u32],
        tmp: &mut [u32],
        child: Option<&Bits>,
        bit: u32,
        w: &mut Work,
        boundaries: &mut Work,
    ) -> Bits {
        let n = values.len();
        let (count, left) = self.shape();
        let split = child.map_or(left, |c| c.cut(left, boundaries));
        let reverse = split > n - split;
        let mut l = Packets::new(child, 0..split, reverse);
        let mut r = Packets::new(child, split..n, reverse);
        let mut starts = vec![0u64; n.div_ceil(64)];
        if reverse {
            tmp[..n - split].copy_from_slice(&values[split..]);
            let mut at = n;
            self.digits::<true>(0..count, w, |_, a, b| {
                if b {
                    let src = r.next::<true>(boundaries);
                    at -= src.len();
                    for (to, &v) in values[at..at + src.len()]
                        .iter_mut()
                        .zip(&tmp[src.start - split..src.end - split])
                    {
                        *to = v | bit;
                    }
                }
                if a {
                    let src = l.next::<true>(boundaries);
                    at -= src.len();
                    debug_assert!(at >= src.start);
                    values.copy_within(src, at);
                }
                starts[at / 64] |= 1 << (at % 64);
            });
            debug_assert_eq!(at, 0);
        } else {
            tmp[..split].copy_from_slice(&values[..split]);
            let mut at = 0;
            self.digits::<false>(0..count, w, |_, a, b| {
                starts[at / 64] |= 1 << (at % 64);
                if a {
                    let src = l.next::<false>(boundaries);
                    let end = at + src.len();
                    values[at..end].copy_from_slice(&tmp[src]);
                    at = end;
                }
                if b {
                    let src = r.next::<false>(boundaries);
                    debug_assert!(at <= src.start);
                    for j in src {
                        values[at] = values[j] | bit;
                        at += 1;
                    }
                }
            });
            debug_assert_eq!(at, n);
        }
        // One logical delimiter position per edge, plus the rank samples.
        let marks = Bits::from_words(n, starts);
        w.buffered += (2 * n + split.min(n - split) + n.div_ceil(512)) as u64;
        debug_assert_eq!(marks.ones(), count);
        marks
    }
}

impl Bands {
    /// Unpack only the PS row payload. No SP owner or alternate order is
    /// constructed here. Charge old and new delimiters concurrently.
    pub(in super::super::super) fn restore_forks(
        &self,
        budget: usize,
        w: &mut Work,
    ) -> Option<(Vec<u32>, Bits, usize)> {
        if let Some(split) = self.detached() {
            return split.restore(budget, w);
        }
        self.restore_reserved(self.edges(), budget, w)
    }

    /// Keep the suffix of the allocation free for a later expansion.
    pub(in super::super) fn restore_reserved(
        &self,
        capacity: usize,
        budget: usize,
        w: &mut Work,
    ) -> Option<(Vec<u32>, Bits, usize)> {
        let projection = self.branch()?;
        let tree = projection.tree;
        let n = tree.edges;
        let slots = (Bits::stream_bytes(n) / 4) as usize;
        if capacity < n || capacity > u32::MAX as usize || capacity + n / 2 + 2 * slots > budget {
            return None;
        }
        let mut values = if capacity == n && tree.suffix > 0 {
            projection.suffix.restore(n, budget, w)
        } else {
            if tree.suffix == 0 {
                w.buffered += n as u64;
            }
            vec![0; capacity]
        };
        let mut tmp = vec![0; n / 2];
        if capacity != n && tree.suffix > 0 {
            projection
                .suffix
                .restore_into(&mut values[..n], &mut tmp, w);
        }
        let stored = (tree.suffix > 0).then_some(projection.packets);
        let mut marks = None;
        for (step, level) in tree.levels.iter().rev().enumerate() {
            let mut boundaries = Work::default();
            let cuts = marks.as_ref().or(stored);
            let parent = level.merge_runs(
                &mut values[..n],
                &mut tmp,
                cuts,
                1 << (tree.suffix + step),
                w,
                &mut boundaries,
            );
            if step == 0 {
                w.read_bytes += boundaries.read_bytes;
            }
            marks = Some(parent);
        }
        Some((values, marks.unwrap(), budget - slots))
    }
}

#[cfg(test)]
mod tests {
    use super::super::super::Orientation;
    use super::*;

    #[test]
    fn packet_cursors_agree_across_empty_words_and_unaligned_splits() {
        let boundaries = [
            0, 1, 62, 63, 64, 65, 120, 192, 201, 257, 258, 427, 550, 561, 562, 901,
        ];
        let bits = Bits::starts(901, boundaries[..boundaries.len() - 1].iter().copied());
        for i in 0..boundaries.len() - 1 {
            for j in i + 1..boundaries.len() {
                let selected = boundaries[i]..boundaries[j];
                let mut f = Packets::new(Some(&bits), selected.clone(), false);
                let mut b = Packets::new(Some(&bits), selected, true);
                let w = &mut Work::default();
                for c in boundaries[i..=j].windows(2) {
                    assert_eq!(f.next::<false>(w), c[0]..c[1]);
                }
                for c in boundaries[i..=j].windows(2).rev() {
                    assert_eq!(b.next::<true>(w), c[0]..c[1]);
                }
            }
        }
    }

    #[test]
    fn whole_run_interleaving_round_trips_each_projected_level() {
        for sigma in [2usize, 3, 15, 16, 17, 63, 64, 65, 513, 2051] {
            for mirrored in [false, true] {
                let mut data = Vec::new();
                let mut starts = Vec::new();
                for i in 0..137 {
                    starts.push(data.len());
                    for j in 0..sigma {
                        let x = if mirrored { sigma - 1 - j } else { j };
                        if i == 0
                            || i % sigma == x
                            || (x * 103 + i * 19) % 257 < 8
                            || x < sigma / 3 && i % 11 == 0
                        {
                            data.push(j);
                        }
                    }
                }
                let n = data.len();
                let exact = n + n / 2 + (Bits::stream_bytes(n) / 2) as usize;
                for depth in 1..=super::super::width(sigma) {
                    let b = Bands::forks(
                        data.clone(),
                        starts.clone(),
                        sigma,
                        Orientation::BranchDepth(depth),
                    );
                    let mut w = Work::default();
                    assert!(b.restore_forks(exact - 1, &mut w).is_none());
                    assert_eq!((w.read_bytes, w.buffered), (0, 0));
                    let (items, cuts, free) = b.restore_forks(exact, &mut w).unwrap();
                    assert_eq!(free, exact - (Bits::stream_bytes(n) / 4) as usize);
                    assert!(items.iter().map(|&x| x as usize).eq(data.iter().copied()));
                    assert_eq!(cuts.ones(), starts.len());
                    assert!(starts.iter().all(|&i| cuts.test(i, &mut w)));
                    assert_eq!((w.sorted, w.decoded), (0, 0));
                }
            }
        }
    }
}
