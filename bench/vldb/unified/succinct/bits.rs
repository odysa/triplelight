//! Stable binary partitions. The first matrix uses LSD ordering to induce
//! true PS ranks. The second uses MSD ordering for numeric range descent.
use super::image::{malformed, Decoder, Encoder};
use crate::contract::Work;
use std::{io, ops::Range};

pub(super) type Span = Range<usize>;

#[inline]
fn inspect(a: &[u64], i: usize, w: &mut Work) -> u64 {
    w.read_bytes += 8;
    a[i]
}

pub(super) enum Alphabet {
    Interval { base: u64, len: usize },
    List(Vec<u64>),
}

impl Alphabet {
    pub fn sorted(ids: Vec<u64>) -> Self {
        match ids.as_slice() {
            [base, ..] if ids[ids.len() - 1] - base == ids.len() as u64 - 1 => Self::Interval {
                base: *base,
                len: ids.len(),
            },
            _ => Self::List(ids),
        }
    }

    pub fn distinct(mut ids: Vec<u64>) -> Self {
        ids.sort_unstable();
        ids.dedup();
        ids.shrink_to_fit();
        Self::sorted(ids)
    }

    pub fn len(&self) -> usize {
        match self {
            Self::Interval { len, .. } => *len,
            Self::List(v) => v.len(),
        }
    }

    pub fn get(&self, i: usize, w: &mut Work) -> u64 {
        match self {
            Self::Interval { base, .. } => base + i as u64,
            Self::List(v) => inspect(v, i, w),
        }
    }

    pub fn lower(&self, id: u64, w: &mut Work) -> usize {
        match self {
            Self::Interval { base, len } => id.saturating_sub(*base).min(*len as u64) as usize,
            Self::List(v) => v.partition_point(|&x| {
                w.read_bytes += 8;
                x < id
            }),
        }
    }

    pub fn lookup(&self, id: u64, w: &mut Work) -> Option<usize> {
        let i = self.lower(id, w);
        (i < self.len() && self.get(i, w) == id).then_some(i)
    }

    pub fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        match self {
            Self::Interval { base, len } => {
                out.header(&[1, *len as u64])?;
                out.directory(&[*base])
            }
            Self::List(v) => {
                out.header(&[0, v.len() as u64])?;
                out.directory(v)
            }
        }
    }

    pub fn decode(reader: &mut Decoder, limit: usize) -> io::Result<Self> {
        let mode = reader.word()?;
        let len = reader.number()?;
        if len > limit || (len == 0) != (limit == 0) {
            return Err(malformed());
        }
        match mode {
            0 => {
                let ids = reader.words(len)?;
                if ids.windows(2).any(|w| w[0] >= w[1]) {
                    return Err(malformed());
                }
                Ok(Self::List(ids))
            }
            1 if len != 0 => {
                let base = reader.word()?;
                base.checked_add(len as u64 - 1).ok_or_else(malformed)?;
                Ok(Self::Interval { base, len })
            }
            _ => Err(malformed()),
        }
    }
}

const WORDS: usize = 8;
const STEP: usize = 64 * WORDS;

/// One sample at the start of every nonempty 512-bit block.
pub(super) struct Bits {
    n: usize,
    ones: usize,
    words: Vec<u64>,
    samples: Vec<u64>,
}

impl Bits {
    fn from_words(n: usize, words: Vec<u64>) -> Self {
        let mut ones = 0;
        let samples = words
            .chunks(WORDS)
            .map(|chunk| {
                let acc = ones as u64;
                ones += chunk.iter().map(|v| v.count_ones() as usize).sum::<usize>();
                acc
            })
            .collect();
        Self {
            n,
            ones,
            words,
            samples,
        }
    }

    pub fn starts(n: usize, positions: impl Iterator<Item = usize>) -> Self {
        let mut words = vec![0; n.div_ceil(64)];
        for i in positions {
            words[i / 64] |= 1 << (i % 64);
        }
        Self::from_words(n, words)
    }

    pub fn len(&self) -> usize {
        self.n
    }

    pub fn valid_starts(&self, expected: usize) -> bool {
        self.ones == expected && (self.n == 0 || self.words[0] & 1 == 1)
    }

    fn ones_before_word(&self, word: usize, w: &mut Work) -> usize {
        let block = word / WORDS;
        let mut count = inspect(&self.samples, block, w) as usize;
        for i in block * WORDS..word {
            count += inspect(&self.words, i, w).count_ones() as usize;
        }
        count
    }

    #[inline]
    fn rank(&self, i: usize, w: &mut Work) -> usize {
        if i == self.n {
            return self.ones;
        }
        if i == 0 {
            return 0;
        }
        let mut count = self.ones_before_word(i / 64, w);
        if i % 64 != 0 {
            count +=
                (inspect(&self.words, i / 64, w) & ((1 << (i % 64)) - 1)).count_ones() as usize;
        }
        count
    }

    pub fn owner(&self, i: usize, w: &mut Work) -> usize {
        self.rank(i + 1, w) - 1
    }

    fn forward(&self, i: usize, w: &mut Work) -> (usize, usize) {
        let word = inspect(&self.words, i / 64, w);
        let b = (word >> (i % 64) & 1) as usize;
        let ones =
            self.ones_before_word(i / 64, w) + (word & ((1 << (i % 64)) - 1)).count_ones() as usize;
        (
            b,
            if b == 0 {
                i - ones
            } else {
                self.n - self.ones + ones
            },
        )
    }

    fn split(&self, r: Span, w: &mut Work) -> [Span; 2] {
        let l = self.rank(r.start, w);
        let h = self.rank(r.end, w);
        let base = self.n - self.ones;
        [r.start - l..r.end - h, base + l..base + h]
    }

    fn select(&self, one: bool, mut index: usize, w: &mut Work) -> usize {
        let prefix = |i: usize, w: &mut Work| {
            let c = inspect(&self.samples, i, w) as usize;
            if one {
                c
            } else {
                i * STEP - c
            }
        };
        let (mut l, mut r) = (0, self.samples.len());
        let mut skipped = 0;
        while r - l > 1 {
            let mid = l + (r - l) / 2;
            let count = prefix(mid, w);
            if count > index {
                r = mid;
            } else {
                l = mid;
                skipped = count;
            }
        }
        index -= skipped;
        for j in l * WORDS..self.words.len() {
            let word = inspect(&self.words, j, w);
            let mut candidates = if one { word } else { !word };
            let pop = candidates.count_ones() as usize;
            if index < pop {
                for _ in 0..index {
                    candidates &= candidates - 1;
                }
                return j * 64 + candidates.trailing_zeros() as usize;
            }
            index -= pop;
        }
        unreachable!("select beyond last rank")
    }

    pub fn cut(&self, group: usize, w: &mut Work) -> usize {
        if group == self.ones {
            self.n
        } else if group == 0 || self.n == self.ones {
            group
        } else {
            self.select(true, group, w)
        }
    }

    pub fn expand(&self, r: Span, w: &mut Work) -> Span {
        self.cut(r.start, w)..self.cut(r.end, w)
    }

    pub fn group(&self, i: usize, w: &mut Work) -> Span {
        self.expand(i..i + 1, w)
    }

    pub fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        out.payload(&self.words)?;
        out.directory(&self.samples)
    }

    pub fn decode(reader: &mut Decoder, n: usize) -> io::Result<Self> {
        let bits = Self::from_words(n, reader.words(n.div_ceil(64))?);
        if n % 64 != 0 && bits.words.last().unwrap() >> (n % 64) != 0 {
            return Err(malformed());
        }
        for &expected in &bits.samples {
            if reader.word()? != expected {
                return Err(malformed());
            }
        }
        Ok(bits)
    }
}

fn width(sigma: usize) -> usize {
    (usize::BITS - sigma.saturating_sub(1).leading_zeros()) as usize
}

/// Equal labels in a stable partition form an interval at the last level.
/// The within-interval offset encodes their order in the source stream.
pub(super) struct Matrix {
    layers: Vec<Bits>,
    lsd: bool,
}

impl Matrix {
    pub fn new(mut input: Vec<usize>, sigma: usize, lsd: bool) -> Self {
        let levels = width(sigma);
        let mut layers = Vec::with_capacity(levels);
        let mut next = vec![0; input.len()];
        for depth in 0..levels {
            let shift = if lsd { depth } else { levels - 1 - depth };
            let bits = Bits::starts(
                input.len(),
                input
                    .iter()
                    .enumerate()
                    .filter_map(|(i, &code)| ((code >> shift) & 1 == 1).then_some(i)),
            );
            if depth + 1 < levels {
                let mut at = [0, bits.n - bits.ones];
                for &code in &input {
                    let j = &mut at[(code >> shift) & 1];
                    next[*j] = code;
                    *j += 1;
                }
                std::mem::swap(&mut input, &mut next);
            }
            layers.push(bits);
        }
        Self { layers, lsd }
    }

    fn shift(&self, d: usize) -> usize {
        if self.lsd {
            d
        } else {
            self.layers.len() - 1 - d
        }
    }

    pub fn route(&self, mut i: usize, w: &mut Work) -> (usize, usize) {
        let mut code = 0;
        for (d, bits) in self.layers.iter().enumerate() {
            let (bit, next) = bits.forward(i, w);
            code |= bit << self.shift(d);
            i = next;
        }
        (code, i)
    }

    pub fn back(&self, mut i: usize, w: &mut Work) -> (usize, usize) {
        let mut code = 0;
        for (d, bits) in self.layers.iter().enumerate().rev() {
            let base = bits.n - bits.ones;
            let bit = i >= base;
            code |= (bit as usize) << self.shift(d);
            i = bits.select(bit, if bit { i - base } else { i }, w);
        }
        (code, i)
    }

    /// Absolute terminal cut immediately after all matching labels
    /// in [0, i). Includes the prefix of every other terminal label.
    pub fn boundary(&self, mut i: usize, code: usize, w: &mut Work) -> usize {
        for (d, layer) in self.layers.iter().enumerate() {
            let count = layer.rank(i, w);
            i = if code >> self.shift(d) & 1 == 0 {
                i - count
            } else {
                layer.n - layer.ones + count
            };
        }
        i
    }

    pub fn map(&self, mut interval: Span, code: usize, w: &mut Work) -> Span {
        for (d, bits) in self.layers.iter().enumerate() {
            interval = bits.split(interval, w)[(code >> self.shift(d)) & 1].clone();
        }
        interval
    }

    /// Number less than the requested code in an arbitrary source interval.
    pub fn less(&self, mut r: Span, code: usize, w: &mut Work) -> usize {
        debug_assert!(!self.lsd);
        if code == 0 {
            return 0;
        }
        if code >= 1usize << self.layers.len() {
            return r.len();
        }
        let mut n = 0;
        for (d, bits) in self.layers.iter().enumerate() {
            let [zero, one] = bits.split(r, w);
            if code >> self.shift(d) & 1 == 0 {
                r = zero;
            } else {
                n += zero.len();
                r = one;
            }
            if r.is_empty() {
                break;
            }
        }
        n
    }

    /// Enumerate present symbols in numeric order with their terminal spans.
    pub fn leaves(
        &self,
        r: Span,
        codes: &Span,
        w: &mut Work,
        emit: &mut dyn FnMut(usize, Span, &mut Work) -> bool,
    ) -> bool {
        debug_assert!(!self.lsd);
        fn descend(
            layers: &[Bits],
            r: Span,
            base: usize,
            codes: &Span,
            w: &mut Work,
            emit: &mut dyn FnMut(usize, Span, &mut Work) -> bool,
        ) -> bool {
            if r.is_empty() || base >= codes.end || base + (1 << layers.len()) <= codes.start {
                return true;
            }
            if let Some((head, tail)) = layers.split_first() {
                let [zero, one] = head.split(r, w);
                descend(tail, zero, base, codes, w, emit)
                    && descend(tail, one, base + (1 << tail.len()), codes, w, emit)
            } else {
                emit(base, r, w)
            }
        }
        descend(&self.layers, r, 0, codes, w, emit)
    }

    /// The source intervals must each contain distinct labels. A full child
    /// certifies all labels of its sibling operand in that numeric range.
    pub fn intersect(
        &self,
        a: Span,
        b: Span,
        w: &mut Work,
        mut emit: Option<&mut dyn FnMut(usize, &mut Work) -> bool>,
    ) -> u64 {
        debug_assert!(!self.lsd);
        fn descend(
            layers: &[Bits],
            a: Span,
            b: Span,
            base: usize,
            w: &mut Work,
            emit: &mut Option<&mut dyn FnMut(usize, &mut Work) -> bool>,
            n: &mut u64,
        ) -> bool {
            if a.is_empty() || b.is_empty() {
                return true;
            }
            if emit.is_none() && (a == b || a.len().max(b.len()) == 1usize << layers.len()) {
                *n += a.len().min(b.len()) as u64;
                return true;
            }
            if let Some((head, tail)) = layers.split_first() {
                let [az, ao] = head.split(a, w);
                let [bz, bo] = head.split(b, w);
                descend(tail, az, bz, base, w, emit, n)
                    && descend(tail, ao, bo, base + (1 << tail.len()), w, emit, n)
            } else {
                *n += 1;
                emit.as_mut().unwrap()(base, w)
            }
        }
        let mut n = 0;
        descend(&self.layers, a, b, 0, w, &mut emit, &mut n);
        n
    }

    pub fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        for layer in &self.layers {
            layer.encode(out)?;
        }
        Ok(())
    }

    pub fn decode(reader: &mut Decoder, n: usize, sigma: usize, lsd: bool) -> io::Result<Self> {
        Ok(Self {
            layers: (0..width(sigma))
                .map(|_| Bits::decode(reader, n))
                .collect::<io::Result<_>>()?,
            lsd,
        })
    }
}
