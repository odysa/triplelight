//! Bounded pullback of one high-O prefix. Each visited word requests
//! exactly as many child flags as it has eligible positions. Descendant
//! flags return in stable order and are deposited into the parent word.
//! There is no materialized mask at any depth.
use super::{deposit, inspect, low, Bits, Matrix, Span, Work};

/// A byte with k available slots has only 2^k legal packed inputs.
/// Summing over the 256 availability masks gives 3^8 output bytes.
const fn build_table() -> ([u16; 256], [u8; 6561]) {
    let mut base = [0; 256];
    let mut values = [0; 6561];
    let mut next = 0usize;
    let mut mask = 0usize;
    while mask < 256 {
        base[mask] = next as u16;
        let mut set = 0usize;
        loop {
            values[next] = set as u8;
            next += 1;
            set = set.wrapping_sub(mask) & mask;
            if set == 0 {
                break;
            }
        }
        mask += 1;
    }
    assert!(next == 6561);
    (base, values)
}
static TABLE: ([u16; 256], [u8; 6561]) = build_table();

#[inline]
pub(super) fn lane_deposit(mut packed: u64, mut available: u64) -> u64 {
    let mut word = 0;
    let mut shift = 0;
    while packed != 0 {
        let mask = available as u8;
        let n = mask.count_ones();
        let offset = (packed & ((1 << n) - 1)) as usize;
        let index = TABLE.0[mask as usize] as usize + offset;
        word |= (TABLE.1[index] as u64) << shift;
        shift += 8;
        available >>= 8;
        packed >>= n;
    }
    word
}

/// A nonaligned initial word has already been charged when its gate opened.
pub(super) fn future(range: &Span) -> u64 {
    8 * (range.end.div_ceil(64) - range.start.div_ceil(64)) as u64
}

#[derive(Default, Clone, Copy)]
pub(super) struct Gate {
    at: usize,
    word: u64,
    flip: u64,
}

impl Gate {
    pub(super) fn at(bits: &Bits, pos: usize, w: &mut Work) -> Self {
        let word = if pos.is_multiple_of(64) {
            0
        } else {
            inspect(&bits.words, pos / 64, w)
        };
        Self {
            at: pos,
            word,
            flip: 0,
        }
    }
    pub(super) fn binary(bits: &Bits, pos: usize, keep_one: bool, w: &mut Work) -> Self {
        let mut gate = Self::at(bits, pos, w);
        if !keep_one {
            gate.flip = u64::MAX;
        }
        gate
    }

    /// Cursor positions need not be aligned. Keep the last inspected
    /// word when a parent consumed only part of its stream.
    #[inline]
    pub(super) fn read(&mut self, plane: &Bits, n: usize, w: &mut Work) -> u64 {
        let index = self.at / 64;
        let offset = self.at % 64;
        if offset == 0 {
            self.word = inspect(&plane.words, index, w);
        }
        let mut bits = self.word >> offset;
        if offset + n > 64 {
            self.word = inspect(&plane.words, index + 1, w);
            bits |= self.word << (64 - offset);
        }
        self.at += n;
        (bits ^ self.flip) & low(n)
    }
}

fn pull<const TABLES: bool>(planes: &[Bits], gates: &mut [Gate], n: usize, w: &mut Work) -> u64 {
    let (head, rest) = gates.split_first_mut().unwrap();
    let eligible = head.read(&planes[0], n, w);
    if eligible == 0 || rest.is_empty() {
        return eligible;
    }
    let k = eligible.count_ones() as usize;
    let selected = pull::<TABLES>(&planes[1..], rest, k, w);
    if selected == 0 {
        0
    } else if selected == low(k) {
        eligible
    } else if TABLES {
        lane_deposit(selected, eligible)
    } else {
        deposit(selected, eligible)
    }
}

/// One fixed-size state vector per projected symbol. A constant
/// function has zero digit planes and accepts every source position.
pub(super) struct Prefix<'a> {
    planes: &'a [Bits],
    gates: [Gate; 32],
}

impl<'a> Prefix<'a> {
    fn new(matrix: &'a Matrix, interval: Span, window: (usize, u32), w: &mut Work) -> Option<Self> {
        Self::seed(matrix, interval, window, w, |_| {}).map(|(prefix, _)| prefix)
    }

    /// Return the exact terminal span as well as the source puller.
    /// A metered caller can price the remaining words at each depth.
    pub(super) fn seed(
        matrix: &'a Matrix,
        mut interval: Span,
        window: (usize, u32),
        w: &mut Work,
        mut visit: impl FnMut(&Span),
    ) -> Option<(Self, Span)> {
        let (remaining, base) = window;
        let route = matrix.path(base as usize);
        let depth = route.planes.len() - remaining;
        let mut gates = [Gate::default(); 32];
        debug_assert!(!matrix.lsd || remaining == 0);
        for (d, gate) in gates[..depth].iter_mut().enumerate() {
            let plane = &route.planes[d];
            let offset = route.shift(d);
            interval = interval.start - offset..interval.end - offset;
            *gate = Gate::at(plane, interval.start, w);
            visit(&interval);
            let b = (route.code >> matrix.shift(d)) & 1;
            gate.flip = if b == 0 { u64::MAX } else { 0 };
            interval = plane.split(interval, w)[b].clone();
            if interval.is_empty() {
                return None;
            }
            w.buffered += 1;
        }
        let terminal = interval.start + route.offset..interval.end + route.offset;
        Some((
            Self {
                planes: &route.planes[..depth],
                gates,
            },
            terminal,
        ))
    }

    #[inline]
    pub(super) fn take<const TABLES: bool>(&mut self, n: usize, w: &mut Work) -> u64 {
        if self.planes.is_empty() {
            return low(n);
        }
        pull::<TABLES>(self.planes, &mut self.gates[..self.planes.len()], n, w)
    }
}

type Sink<'a> = dyn FnMut(usize, &mut Work) -> bool + 'a;

impl Matrix {
    pub(in super::super::super) fn project_prefix(
        &self,
        region: Span,
        window: (usize, u32),
        tables: bool,
        w: &mut Work,
        mut take: impl FnMut(usize, &mut Work),
    ) {
        let Some(mut state) = Prefix::new(self, region.clone(), window, w) else {
            return;
        };
        for first in region.clone().step_by(64) {
            let n = (region.end - first).min(64);
            let mut mask = if tables {
                state.take::<true>(n, w)
            } else {
                state.take::<false>(n, w)
            };
            while mask != 0 {
                take(first + mask.trailing_zeros() as usize, w);
                mask &= mask - 1;
            }
        }
    }

    /// Synchronize two stable partitions over the same owner range.
    /// Each pull consumes exactly n positions even when its partner
    /// reports zero hits. Neither terminal list is materialized.
    pub(in super::super::super) fn synchronized<const TABLES: bool>(
        left: (&Self, usize),
        right: (&Self, usize),
        region: Span,
        w: &mut Work,
        mut emit: Option<&mut Sink>,
    ) -> u64 {
        if region.is_empty() {
            return 0;
        }
        let Some(mut a) = Prefix::new(left.0, region.clone(), (0, left.1 as u32), w) else {
            return 0;
        };
        let Some(mut b) = Prefix::new(right.0, region.clone(), (0, right.1 as u32), w) else {
            return 0;
        };
        let mut count = 0;
        for first in region.clone().step_by(64) {
            let n = (region.end - first).min(64);
            let mut joint = a.take::<TABLES>(n, w) & b.take::<TABLES>(n, w);
            if let Some(f) = emit.as_mut() {
                while joint != 0 {
                    count += 1;
                    if !f(first + joint.trailing_zeros() as usize, w) {
                        return count;
                    }
                    joint &= joint - 1;
                }
            } else {
                count += joint.count_ones() as u64;
            }
        }
        count
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn deposit_table_covers_every_mask_and_submask() {
        for mask in 0..=255u64 {
            for packed in 0..1 << mask.count_ones() {
                assert_eq!(deposit(packed, mask), lane_deposit(packed, mask));
                assert_eq!(
                    deposit(packed << 3, (mask << 56) | 7),
                    lane_deposit(packed << 3, (mask << 56) | 7)
                );
            }
        }
    }

    #[test]
    fn recursive_pull_matches_direct_window_filter() {
        let input = (0..691).map(|i| (i * 79 + i / 7) % 157).collect::<Vec<_>>();
        let matrix = Matrix::new(input.clone(), 157, false);
        for region in [0..691, 1..490, 65..89, 273..547, 639..691] {
            for rest in 0..8 {
                for high in (0..256).step_by(1 << rest) {
                    let expected = region
                        .clone()
                        .filter(|&i| input[i] >> rest == high >> rest)
                        .collect::<Vec<_>>();
                    for tables in [false, true] {
                        let mut actual = Vec::new();
                        matrix.project_prefix(
                            region.clone(),
                            (rest, high as u32),
                            tables,
                            &mut Work::default(),
                            |i, _| actual.push(i),
                        );
                        assert_eq!(actual, expected, "{region:?} {rest} {high}");
                    }
                }
            }
        }
    }

    fn compare<const TABLES: bool>(
        a: (&Matrix, usize),
        b: (&Matrix, usize),
        range: Span,
        expected: &[usize],
    ) {
        let mut w = Work::default();
        assert_eq!(
            Matrix::synchronized::<TABLES>(a, b, range.clone(), &mut w, None),
            expected.len() as u64
        );
        assert_eq!((w.decoded, w.sorted), (0, 0));
        assert!(w.buffered <= 64);
        for limit in [1, 2, 17, usize::MAX] {
            let mut actual = vec![];
            let n = Matrix::synchronized::<TABLES>(
                a,
                b,
                range.clone(),
                &mut Work::default(),
                Some(&mut |i, _| {
                    actual.push(i);
                    actual.len() < limit
                }),
            );
            assert_eq!(n, actual.len() as u64);
            assert_eq!(actual, expected[..limit.min(expected.len())]);
        }
    }

    #[test]
    fn synchronous_pullback_aligns_partial_words_constant_functions_and_empty_masks() {
        let n = 2049;
        for (x, y) in [(1, 1), (1, 17), (5, 8), (7, 6), (65, 257)] {
            let u: Vec<_> = (0..n).map(|i| (i * 3 + i / 11) % x).collect();
            let v: Vec<_> = (0..n).map(|i| (i * 17 + i / 13) % y).collect();
            let a = Matrix::new(u.clone(), x, false);
            let b = Matrix::new(v.clone(), y, false);
            for (p, q) in [(0, 0), (x / 2, y / 3), (x - 1, y - 1), (u[971], v[971])] {
                for range in [0..0, 0..n, 1..67, 63..64, 511..518, 61..2028, 971..n, n..n] {
                    let expected: Vec<_> =
                        range.clone().filter(|&i| u[i] == p && v[i] == q).collect();
                    compare::<false>((&a, p), (&b, q), range.clone(), &expected);
                    compare::<true>((&a, p), (&b, q), range, &expected);
                }
            }
        }
    }
}
