//! Membership in the local subject support. Sparse rows store either the
//! positive ranks or the excluded ranks. COUNT never expands the complement.
use super::{malformed, Bits, Decoder, Encoder};
use crate::contract::Work;
use std::io;

const NEGATIVE: u64 = 1 << 63;

#[derive(Clone, Copy)]
pub(super) enum Form {
    Dense,
    List { negative: bool },
}

fn width(n: usize) -> usize {
    match n {
        0..=256 => 8,
        257..=65536 => 16,
        _ if n as u64 <= 1u64 << 32 => 32,
        _ => 64,
    }
}

impl Form {
    /// The reported words exclude one common tag per signed row.
    pub(super) fn best(n: usize, degree: usize) -> (usize, Self) {
        let dense = n.div_ceil(64) + n.div_ceil(512);
        let list = degree.min(n - degree).div_ceil(64 / width(n));
        if list < dense {
            (
                list,
                Self::List {
                    negative: degree > n - degree,
                },
            )
        } else {
            (dense, Self::Dense)
        }
    }
}

pub(super) struct Accumulator {
    n: usize,
    words: Vec<u64>,
    form: Form,
    prev: usize,
    count: usize,
}

impl Accumulator {
    pub(super) fn new(n: usize, degree: usize, signed: bool) -> Self {
        let form = if signed {
            Form::best(n, degree).1
        } else {
            Form::Dense
        };
        let entries = match form {
            Form::Dense => n.div_ceil(64),
            Form::List { .. } => degree.min(n - degree).div_ceil(64 / width(n)),
        };
        Self {
            n,
            words: vec![0; entries],
            form,
            prev: 0,
            count: 0,
        }
    }

    fn pack(&mut self, rank: usize) {
        let b = width(self.n);
        let lanes = 64 / b;
        self.words[self.count / lanes] |= (rank as u64) << (b * (self.count % lanes));
        self.count += 1;
    }

    pub(super) fn push(&mut self, rank: usize) {
        debug_assert!(rank >= self.prev && rank < self.n);
        match self.form {
            Form::Dense => self.words[rank / 64] |= 1 << (rank % 64),
            Form::List { negative: false } => self.pack(rank),
            Form::List { negative: true } => {
                for hole in self.prev..rank {
                    self.pack(hole);
                }
            }
        }
        self.prev = rank + 1;
    }

    pub(super) fn finish(mut self) -> Members {
        match self.form {
            Form::Dense => Members::Dense(Bits::from_words(self.n, self.words)),
            Form::List { negative } => {
                if negative {
                    for hole in self.prev..self.n {
                        self.pack(hole);
                    }
                }
                Members::List(Ranks {
                    n: self.n,
                    negative,
                    count: self.count,
                    words: self.words,
                })
            }
        }
    }
}

pub(super) struct Ranks {
    n: usize,
    negative: bool,
    count: usize,
    words: Vec<u64>,
}

impl Ranks {
    fn get(&self, i: usize, w: &mut Work) -> usize {
        let b = width(self.n);
        let lanes = 64 / b;
        w.read_bytes += 8;
        let word = self.words[i / lanes];
        ((word >> (b * (i % lanes))) & (u64::MAX >> (64 - b))) as usize
    }

    fn lower(&self, x: usize, w: &mut Work) -> usize {
        let (mut l, mut h) = (0, self.count);
        while l < h {
            let mid = (l + h) / 2;
            if self.get(mid, w) < x {
                l = mid + 1;
            } else {
                h = mid;
            }
        }
        l
    }

    fn next(&self, mut x: usize, w: &mut Work) -> Option<usize> {
        if x >= self.n {
            return None;
        }
        let mut i = self.lower(x, w);
        if !self.negative {
            return (i < self.count).then(|| self.get(i, w));
        }
        while i < self.count && self.get(i, w) == x {
            x += 1;
            i += 1;
        }
        (x < self.n).then_some(x)
    }

    fn decode(input: &mut Decoder, tag: u64, n: usize) -> io::Result<Self> {
        let count = usize::try_from(tag & !NEGATIVE).map_err(|_| malformed())?;
        let negative = tag & NEGATIVE != 0;
        if count > n / 2 {
            return Err(malformed());
        }
        let b = width(n);
        let lanes = 64 / b;
        let words = input.words(count.div_ceil(lanes))?;
        let last = b * (count % lanes);
        if last != 0 && words.last().unwrap() >> last != 0 {
            return Err(malformed());
        }
        let row = Self {
            n,
            count,
            negative,
            words,
        };
        let mut prev = None;
        let mut work = Work::default();
        for i in 0..count {
            let x = row.get(i, &mut work);
            if x >= n || prev.is_some_and(|y| y >= x) {
                return Err(malformed());
            }
            prev = Some(x);
        }
        Ok(row)
    }

    /// Count common stored exceptions or positives with no unpacked array.
    fn common(&self, other: &Self, w: &mut Work) -> u64 {
        let mut i = 0;
        let mut j = 0;
        let mut common = 0;
        while i < self.count && j < other.count {
            let x = self.get(i, w);
            let y = other.get(j, w);
            i += (x <= y) as usize;
            j += (y <= x) as usize;
            common += (x == y) as usize;
        }
        (match (self.negative, other.negative) {
            (false, false) => common,
            (false, true) => self.count - common,
            (true, false) => other.count - common,
            (true, true) => self.n - self.count - (other.count - common),
        }) as u64
    }
}

pub(super) enum Members {
    Dense(Bits),
    List(Ranks),
}

impl Members {
    pub(super) fn storage(&self) -> (usize, usize) {
        match self {
            Self::Dense(bits) => (0, bits.len().div_ceil(64) + bits.len().div_ceil(512)),
            Self::List(a) => (1 + a.negative as usize, a.words.len()),
        }
    }

    pub(super) fn ones(&self) -> usize {
        match self {
            Self::Dense(bits) => bits.ones(),
            Self::List(a) => {
                if a.negative {
                    a.n - a.count
                } else {
                    a.count
                }
            }
        }
    }

    pub(super) fn test(&self, i: usize, w: &mut Work) -> bool {
        match self {
            Self::Dense(bits) => bits.test(i, w),
            Self::List(a) => {
                let j = a.lower(i, w);
                a.negative ^ (j < a.count && a.get(j, w) == i)
            }
        }
    }

    pub(super) fn next_one(&self, i: usize, w: &mut Work) -> Option<usize> {
        match self {
            Self::Dense(bits) => bits.next_one(i, w),
            Self::List(a) => a.next(i, w),
        }
    }

    pub(super) fn common(&self, other: &Self, w: &mut Work) -> u64 {
        if std::ptr::eq(self, other) {
            return self.ones() as u64;
        }
        match (self, other) {
            (Self::Dense(a), Self::Dense(b)) => a.common(b, w),
            (Self::List(a), Self::List(b)) => a.common(b, w),
            (Self::List(a), Self::Dense(b)) | (Self::Dense(b), Self::List(a)) => {
                let hits = (0..a.count).filter(|&i| b.test(a.get(i, w), w)).count();
                (if a.negative { b.ones() - hits } else { hits }) as u64
            }
        }
    }

    pub(super) fn encode(&self, out: &mut Encoder, signed: bool) -> io::Result<()> {
        match self {
            Self::Dense(bits) => {
                if signed {
                    out.header(&[0])?;
                }
                bits.encode(out)
            }
            Self::List(a) => {
                debug_assert!(signed);
                let tag = a.count as u64 | if a.negative { NEGATIVE } else { 0 };
                out.header(&[tag])?;
                out.payload(&a.words)
            }
        }
    }

    pub(super) fn decode(input: &mut Decoder, n: usize, signed: bool) -> io::Result<Self> {
        let tag = if signed { input.word()? } else { 0 };
        if tag == 0 {
            Ok(Self::Dense(Bits::decode(input, n)?))
        } else {
            Ok(Self::List(Ranks::decode(input, tag, n)?))
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn signed_supports_agree_with_explicit_sets_across_lane_widths() {
        let mut w = Work::default();
        for n in [1usize, 2, 13, 63, 64, 65, 201, 256, 257, 999, 65536, 65537] {
            let sets: Vec<Vec<bool>> = (0..7)
                .map(|pattern| {
                    (0..n)
                        .map(|i| match pattern {
                            0 => true,
                            1 => i == n - 1,
                            2 => i.is_multiple_of(3),
                            3 => i % 257 == 0,
                            4 => i % 257 != 17,
                            5 => i % 139 < 2,
                            _ => i % 127 > 2 || i == 0,
                        })
                        .collect()
                })
                .collect();
            let rows: Vec<_> = sets
                .iter()
                .map(|set| {
                    let degree = set.iter().filter(|&&present| present).count();
                    let mut accumulator = Accumulator::new(n, degree, true);
                    for (i, &present) in set.iter().enumerate() {
                        if present {
                            accumulator.push(i);
                        }
                    }
                    let row = accumulator.finish();
                    assert_eq!(row.ones(), degree);
                    let mut next = None;
                    assert_eq!(row.next_one(n, &mut w), None);
                    for i in (0..n).rev() {
                        if set[i] {
                            next = Some(i);
                        }
                        assert_eq!(row.test(i, &mut w), set[i]);
                        assert_eq!(row.next_one(i, &mut w), next);
                    }
                    row
                })
                .collect();
            for (i, a) in rows.iter().enumerate() {
                for (j, b) in rows.iter().enumerate() {
                    let expect = sets[i]
                        .iter()
                        .zip(&sets[j])
                        .filter(|(x, y)| **x && **y)
                        .count();
                    assert_eq!(a.common(b, &mut w), expect as u64);
                }
            }
        }
    }
}
