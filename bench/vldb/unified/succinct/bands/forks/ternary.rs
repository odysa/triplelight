//! A projected row can have three outcomes. Use the most frequent as
//! the default. Rank residual outcomes only among exceptions. No child
//! bitmaps, child count directories or selector tables survive packing.
use super::super::super::bits::{scatter, RowPath, Span};
use super::super::Code;
use super::{malformed, Bits, Decoder, Encoder, Level, Work};
use std::io;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Basis {
    Left = 3,
    Right = 4,
    Both = 5,
    AllLeft = 6,
    AllRight = 7,
}

pub(super) struct Ternary {
    basis: Basis,
    exceptions: Bits,
    residual: Option<Bits>,
}

impl Basis {
    /// Return the basis and number of residual decisions. Require a
    /// mixed level. Uniform-child and all-fork levels are implicit.
    fn best(n: usize, left: usize, right: usize) -> (Self, usize) {
        let shared = left + right - n;
        debug_assert!(shared > 0 && shared < n);
        if left == n {
            (Self::AllLeft, 0)
        } else if right == n {
            (Self::AllRight, 0)
        } else if shared > n - left.min(right) {
            (Self::Both, n - shared)
        } else if left >= right {
            (Self::Left, right)
        } else {
            (Self::Right, left)
        }
    }

    fn sizes(self, n: usize, exceptions: usize, residual: usize) -> [usize; 2] {
        let main = n - exceptions;
        match self {
            Self::Left => [main + residual, exceptions],
            Self::Right => [exceptions, main + residual],
            Self::Both => [n - residual, main + residual],
            Self::AllLeft => [n, exceptions],
            Self::AllRight => [exceptions, n],
        }
    }

    fn direct(self, right: bool) -> bool {
        matches!(
            (self, right),
            (Self::Left | Self::AllLeft, true) | (Self::Right | Self::AllRight, false)
        )
    }
}

/// Count all right children without building any projected planes.
/// A code contributes to precisely those levels below the break from
/// its predecessor. The binary counters run in parallel across levels.
pub(super) fn profile<C: Code>(
    input: &[C],
    starts: &Bits,
    bits: usize,
) -> (Vec<usize>, Vec<usize>) {
    profile_by(input, starts, bits, |x| x)
}

pub(super) fn profile_by<C: Code>(
    input: &[C],
    starts: &Bits,
    bits: usize,
    transform: impl Fn(usize) -> usize,
) -> (Vec<usize>, Vec<usize>) {
    let mut preceding = 0;
    let mut changes = vec![0usize; bits + 1];
    let mut lanes = [0usize; usize::BITS as usize];
    for (i, v) in input.iter().enumerate() {
        let mut carry = transform(v.value());
        let delta = carry ^ preceding;
        preceding = carry;
        if !starts.test(i, &mut Work::default()) {
            let depth = (usize::BITS - delta.leading_zeros()) as usize;
            changes[depth] += 1;
            carry &= (1usize << depth) - 1;
        }
        let mut j = 0;
        while carry != 0 {
            let previous = lanes[j];
            lanes[j] ^= carry;
            carry &= previous;
            j += 1;
        }
    }
    let mut total = input.len();
    for size in &mut changes {
        total -= *size;
        *size = total;
    }
    let mut rights = vec![0usize; bits];
    for (j, word) in lanes.into_iter().enumerate() {
        for (k, r) in rights.iter_mut().enumerate() {
            *r |= ((word >> k) & 1) << j;
        }
    }
    (changes, rights)
}

impl Ternary {
    pub(super) fn bytes(n: usize, live: usize, right: usize) -> u128 {
        let (_, extra) = Basis::best(n, live - right, right);
        Bits::stream_bytes(n) + Bits::stream_bytes(extra)
    }

    pub(super) fn pack(l: Bits, r: Bits) -> Level {
        let n = l.len();
        let (basis, extra) = Basis::best(n, l.ones(), r.ones());
        if Bits::stream_bytes(extra) >= Bits::stream_bytes(n) {
            return Level::Branch(l, r);
        }
        let w = &mut Work::default();
        let (exceptions, residual) = match basis {
            Basis::AllLeft => (r, None),
            Basis::AllRight => (l, None),
            Basis::Left | Basis::Right => {
                let (carrier, other) = if basis == Basis::Left { (r, l) } else { (l, r) };
                let selected = carrier
                    .positions()
                    .enumerate()
                    .filter_map(|(j, i)| other.test(i, w).then_some(j));
                let sub = Bits::starts(extra, selected);
                (carrier, Some(sub))
            }
            Basis::Both => {
                let unary = Bits::starts(n, (0..n).filter(|&i| l.test(i, w) != r.test(i, w)));
                let selected = unary
                    .positions()
                    .enumerate()
                    .filter_map(|(j, i)| r.test(i, w).then_some(j));
                let sub = Bits::starts(extra, selected);
                (unary, Some(sub))
            }
        };
        Level::Ternary(Box::new(Self {
            basis,
            exceptions,
            residual,
        }))
    }

    fn sizes(&self) -> [usize; 2] {
        self.basis.sizes(
            self.exceptions.len(),
            self.exceptions.ones(),
            self.residual.as_ref().map_or(0, Bits::ones),
        )
    }

    pub(super) fn shape(&self) -> (usize, usize) {
        (self.exceptions.len(), self.sizes()[0])
    }

    fn prefix(&self, i: usize, right: bool, w: &mut Work) -> usize {
        let e = self.exceptions.rank(i, w);
        if self.basis.direct(right) {
            return e;
        }
        let q = self.residual.as_ref().map_or(0, |b| b.rank(e, w));
        self.basis.sizes(i, e, q)[right as usize]
    }

    pub(super) fn cut(&self, i: usize, right: bool, w: &mut Work) -> usize {
        let count = self.prefix(i, right, w);
        if right {
            self.sizes()[0] + count
        } else {
            count
        }
    }

    /// Called only on a proper, nonempty subset of the source rows.
    pub(super) fn gate<'a>(
        &'a self,
        rows: &Span,
        right: bool,
        path: &mut RowPath<'a>,
        w: &mut Work,
    ) {
        if self.basis.direct(right) {
            path.push(&self.exceptions, rows, true, w);
        } else {
            let omit_one = self.basis == Basis::Both && !right;
            path.reject(
                &self.exceptions,
                self.residual
                    .as_ref()
                    .expect("proper child requires residual"),
                rows,
                omit_one,
                w,
            );
        }
    }

    pub(super) fn words(&self, base: usize, n: usize, w: &mut Work) -> [u64; 2] {
        let mask = u64::MAX >> (64 - n);
        let x = self.exceptions.slice(base, n, w);
        let q = if x == 0 {
            0
        } else if let Some(bits) = &self.residual {
            let offset = self.exceptions.rank(base, w);
            scatter(bits.slice(offset, x.count_ones() as usize, w), x)
        } else {
            x
        };
        let other = mask ^ x ^ q;
        match self.basis {
            Basis::Left | Basis::AllLeft => [other, x],
            Basis::Right | Basis::AllRight => [x, other],
            Basis::Both => [mask ^ q, other],
        }
    }

    pub(super) fn parent(&self, slot: usize, w: &mut Work) -> usize {
        let (n, left) = self.shape();
        let right = slot >= left;
        let target = if right { slot - left } else { slot };
        if self.basis.direct(right) {
            return self.exceptions.select(true, target, w);
        }
        if self.residual.is_none() {
            return target;
        }
        let (mut lo, mut hi) = (0, n.div_ceil(64));
        let mut before = 0;
        while lo + 1 < hi {
            let mid = (lo + hi) / 2;
            let rank = self.prefix(mid * 64, right, w);
            if rank <= target {
                lo = mid;
                before = rank;
            } else {
                hi = mid;
            }
        }
        let first = lo * 64;
        let positions = self.words(first, (n - first).min(64), w)[right as usize];
        first + scatter(1 << (target - before), positions).trailing_zeros() as usize
    }

    pub(super) fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        out.header(&[self.basis as u64])?;
        self.exceptions.encode(out)?;
        if let Some(bits) = &self.residual {
            bits.encode(out)?;
        }
        Ok(())
    }

    pub(super) fn decode(
        input: &mut Decoder,
        count: usize,
        tag: u64,
    ) -> io::Result<(Level, usize)> {
        let basis = match tag {
            3 => Basis::Left,
            4 => Basis::Right,
            5 => Basis::Both,
            6 => Basis::AllLeft,
            7 => Basis::AllRight,
            _ => return Err(malformed()),
        };
        let exceptions = Bits::decode(input, count)?;
        let residual = (tag <= 5)
            .then(|| Bits::decode(input, exceptions.ones()))
            .transpose()?;
        let item = Self {
            basis,
            exceptions,
            residual,
        };
        let [l, r] = item.sizes();
        if l + r <= count || l + r >= 2 * count || Basis::best(count, l, r).0 != basis {
            return Err(malformed());
        }
        Ok((Level::Ternary(Box::new(item)), l + r))
    }
}

#[cfg(test)]
mod tests {
    use super::super::super::plan;
    use super::*;
    use std::collections::BTreeSet;

    #[test]
    fn one_histogram_counts_distinct_right_children_at_every_depth() {
        for bits in 1..=14 {
            let mut values = vec![];
            let mut starts = vec![];
            for i in 0..17 {
                starts.push(values.len());
                for x in 0..1usize << bits {
                    if x == i % (1 << bits) || (x * 153 + i * 29) % 101 < 9 {
                        values.push(x);
                    }
                }
            }
            let marker = Bits::starts(values.len(), starts.iter().copied());
            let (sizes, r) = profile(&values, &marker, bits);
            assert_eq!(sizes, plan::sizes(&values, &marker, bits));
            starts.push(values.len());
            for (k, &actual) in r.iter().enumerate() {
                let expected = starts
                    .windows(2)
                    .map(|row| {
                        values[row[0]..row[1]]
                            .iter()
                            .map(|&x| x >> k)
                            .filter(|x| x & 1 != 0)
                            .collect::<BTreeSet<_>>()
                            .len()
                    })
                    .sum::<usize>();
                assert_eq!(actual, expected);
            }
        }
    }

    #[test]
    fn mixed_trit_bases_preserve_each_rank_select_and_word_window() {
        let n = 4389;
        for (basis, frequencies) in [
            (Basis::Left, [17, 5, 1]),
            (Basis::Right, [1, 17, 7]),
            (Basis::Both, [3, 2, 8]),
            (Basis::AllLeft, [1, 0, 4]),
            (Basis::AllRight, [0, 1, 7]),
        ] {
            let state = |i: usize| {
                let x = (i * 61 + 77) % frequencies.iter().sum::<usize>();
                if x < frequencies[0] {
                    1
                } else if x < frequencies[0] + frequencies[1] {
                    2
                } else {
                    3
                }
            };
            let plane = |b| Bits::starts(n, (0..n).filter(|&i| state(i) & b != 0));
            let dense = Level::Branch(plane(1), plane(2));
            let Level::Ternary(bits) = Ternary::pack(plane(1), plane(2)) else {
                panic!("expected ternary")
            };
            assert_eq!(bits.basis, basis);
            let w = &mut Work::default();
            for i in 0..=n {
                for right in [false, true] {
                    assert_eq!(bits.cut(i, right, w), dense.cut(i, right, w));
                }
                if i < n {
                    let width = (n - i).min(64);
                    let [l, r] = bits.words(i, width, w);
                    for j in 0..width {
                        assert_eq!((l >> j & 1) + 2 * (r >> j & 1), state(i + j));
                    }
                }
            }
            for i in 0..dense.cut(n, true, w) {
                assert_eq!(bits.parent(i, w), dense.parent(i, w));
            }
        }
    }
}
