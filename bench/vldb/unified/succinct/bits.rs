//! Stable binary partitions. The first matrix uses LSD ordering to induce
//! true PS ranks. The second uses MSD ordering for numeric range descent.
use super::image::{malformed, Decoder, Encoder};
mod build;
mod clipped;
pub(super) use build::Code;
mod fold;
pub(super) use fold::Fold;
mod sparse;
pub(super) use sparse::SupportRanks;
mod lift;
pub(super) use lift::{scatter, Mask, RowPath, SubjectFlow};
mod continuity;
pub(super) use continuity::SelectMeter;
mod packet;
mod transport;
mod windows;
use crate::contract::Work;
use std::{io, ops::Range};

pub(super) type Span = Range<usize>;
type OrdinalSink<'a> = dyn FnMut(usize, &mut Work) -> bool + 'a;

#[inline]
pub(super) fn inspect(a: &[u64], i: usize, w: &mut Work) -> u64 {
    w.read_bytes += 8;
    a[i]
}

const WORDS: usize = 8;
const STEP: usize = 64 * WORDS;
const FIELD: usize = 10;
const SPREAD: u64 = 1 + (1 << FIELD) + (1 << (2 * FIELD));
const GUARD: u64 = SPREAD << 9;
const BOUNDARIES: u64 = 128 + (256 << FIELD) + (384 << (2 * FIELD));

/// In an image with at most 2^32−1 bits, a sample has 32 spare bits.
/// Three 9-bit partial counts and their guards fit in that space.
fn subprefix(sample: u64, lane: usize) -> usize {
    if lane == 0 {
        0
    } else {
        ((sample >> ((lane - 1) * FIELD)) & 511) as usize
    }
}

/// One sample at the start of every nonempty 512-bit block.
pub(super) struct Bits {
    n: usize,
    ones: usize,
    words: Vec<u64>,
    samples: Vec<u64>,
    sparse: bool,
}

/// Sequential one-select after one random predecessor search. Each newly
/// touched word is charged once. The caller bounds the number of visits.
pub(super) struct Ones<'a> {
    words: &'a [u64],
    word: usize,
    remaining: u64,
}

impl Ones<'_> {
    pub(super) fn next(&mut self, w: &mut Work) -> usize {
        while self.remaining == 0 {
            self.word += 1;
            self.remaining = inspect(self.words, self.word, w);
        }
        let pos = self.word * 64 + self.remaining.trailing_zeros() as usize;
        self.remaining &= self.remaining - 1;
        pos
    }
}

impl Bits {
    pub(super) fn ones_at(&self, i: usize, w: &mut Work) -> Ones<'_> {
        let pos = self.select(true, i, w);
        let word = pos / 64;
        Ones {
            words: &self.words,
            word,
            remaining: inspect(&self.words, word, w) & (u64::MAX << (pos % 64)),
        }
    }

    pub(super) fn replica(&self, out: &mut Encoder) -> io::Result<()> {
        out.replicas(&self.words)?;
        out.replicas(&self.samples)
    }

    pub(super) fn from_words(n: usize, words: Vec<u64>) -> Self {
        let mut ones = 0;
        let samples = words
            .chunks(WORDS)
            .map(|chunk| {
                let acc = ones;
                if n > u32::MAX as usize {
                    ones += chunk.iter().map(|v| v.count_ones() as usize).sum::<usize>();
                    return acc as u64;
                }
                let mut sample = (acc as u64) << 32;
                for lane in 0..4 {
                    for value in chunk.iter().skip(2 * lane).take(2) {
                        ones += value.count_ones() as usize;
                    }
                    if lane < 3 {
                        sample |= ((ones - acc) as u64) << (lane * FIELD);
                    }
                }
                sample
            })
            .collect();
        Self {
            n,
            ones,
            words,
            samples,
            sparse: false,
        }
    }

    pub fn starts(n: usize, positions: impl Iterator<Item = usize>) -> Self {
        let mut words = vec![0; n.div_ceil(64)];
        for i in positions {
            words[i / 64] |= 1 << (i % 64);
        }
        Self::from_words(n, words)
    }

    pub(super) fn stream_bytes(n: usize) -> u128 {
        8 * (n.div_ceil(64) as u128 + n.div_ceil(STEP) as u128)
    }

    pub fn len(&self) -> usize {
        self.n
    }

    pub(super) fn test(&self, i: usize, w: &mut Work) -> bool {
        inspect(&self.words, i / 64, w) >> (i % 64) & 1 != 0
    }

    pub(super) fn next_one(&self, i: usize, w: &mut Work) -> Option<usize> {
        if i >= self.n {
            return None;
        }
        let mut idx = i / 64;
        let mut word = inspect(&self.words, idx, w) & (u64::MAX << (i % 64));
        while word == 0 {
            idx += 1;
            if idx >= self.words.len() {
                return None;
            }
            word = inspect(&self.words, idx, w);
        }
        Some(idx * 64 + word.trailing_zeros() as usize)
    }

    pub(super) fn common(&self, other: &Self, w: &mut Work) -> u64 {
        if std::ptr::eq(self, other) {
            return self.ones as u64;
        }
        w.read_bytes += 16 * self.words.len() as u64;
        self.words
            .iter()
            .zip(&other.words)
            .map(|(a, b)| (a & b).count_ones() as u64)
            .sum()
    }

    pub(super) fn ones(&self) -> usize {
        self.ones
    }

    pub(super) fn directory(&self, out: &mut Encoder) -> io::Result<()> {
        out.directory(&self.words)?;
        out.directory(&self.samples)
    }

    pub fn valid_starts(&self, expected: usize) -> bool {
        self.ones == expected && (self.n == 0 || self.words[0] & 1 == 1)
    }

    fn packed_prefix(&self, word: usize, sample: u64, w: &mut Work) -> usize {
        let mut count = (sample >> 32) as usize + subprefix(sample, (word % WORDS) / 2);
        if word % 2 == 1 {
            count += inspect(&self.words, word - 1, w).count_ones() as usize;
        }
        count
    }

    fn ones_before_word(&self, word: usize, w: &mut Work) -> usize {
        if self.sparse {
            return self.sparse_prefix(word, w);
        }
        let block = word / WORDS;
        let sample = inspect(&self.samples, block, w);
        if self.n <= u32::MAX as usize {
            self.packed_prefix(word, sample, w)
        } else {
            let mut count = sample as usize;
            for i in block * WORDS..word {
                count += inspect(&self.words, i, w).count_ones() as usize;
            }
            count
        }
    }

    #[inline]
    pub(super) fn rank(&self, i: usize, w: &mut Work) -> usize {
        self.rank_word(i, w).0
    }

    /// A cut inside a word already purchases the entire payload.
    /// Return the word only when the ordinary rank would read it.
    fn rank_word(&self, i: usize, w: &mut Work) -> (usize, Option<u64>) {
        if i == self.n {
            return (self.ones, None);
        }
        if i == 0 {
            return (0, None);
        }
        let count = self.ones_before_word(i / 64, w);
        if i.is_multiple_of(64) {
            return (count, None);
        }
        let word = inspect(&self.words, i / 64, w);
        let rest = (word & ((1 << (i % 64)) - 1)).count_ones() as usize;
        (count + rest, Some(word))
    }

    /// Builder-only. Set positions in ordinal order, independent of the
    /// order in which a transposition emitted the delimiters.
    pub(super) fn positions(&self) -> impl Iterator<Item = usize> + '_ {
        self.words
            .iter()
            .copied()
            .enumerate()
            .flat_map(|(i, mut word)| {
                std::iter::from_fn(move || {
                    if word == 0 {
                        return None;
                    }
                    let position = i * 64 + word.trailing_zeros() as usize;
                    word &= word - 1;
                    Some(position)
                })
            })
    }

    /// Sequential delimiter enumeration for a bounded column scan.
    pub(super) fn cuts(&self, w: &mut Work) -> Vec<u32> {
        let mut cuts = Vec::with_capacity(self.ones + 1);
        for i in 0..self.words.len() {
            let mut bits = inspect(&self.words, i, w);
            while bits != 0 {
                cuts.push((64 * i + bits.trailing_zeros() as usize) as u32);
                bits &= bits - 1;
            }
        }
        cuts.push(self.n as u32);
        w.buffered += cuts.len() as u64;
        cuts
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
        self.split_word(r, w).0
    }

    fn split_word(&self, r: Span, w: &mut Work) -> ([Span; 2], Option<u64>) {
        let (l, word) = self.rank_word(r.start, w);
        let h = self.rank(r.end, w);
        let base = self.n - self.ones;
        ([r.start - l..r.end - h, base + l..base + h], word)
    }

    pub(super) fn select(&self, one: bool, index: usize, w: &mut Work) -> usize {
        self.selected(one, index, w).0
    }

    /// Return the final payload word as well as its exact hit. A cursor
    /// can consume the suffix without re-reading the word on activation.
    pub(super) fn selected(&self, one: bool, mut index: usize, w: &mut Work) -> (usize, u64) {
        let packed = self.n <= u32::MAX as usize;
        let step = if self.sparse { sparse::STEP } else { STEP };
        let prefix = |i: usize, w: &mut Work| {
            let sample = inspect(&self.samples, i, w);
            let count = if packed {
                (sample >> 32) as usize
            } else {
                sample as usize
            };
            (if one { count } else { i * step - count }, sample)
        };
        let (mut l, mut r) = (0, self.samples.len());
        let (mut skipped, mut sample) = (0, 0);
        // A linear guess is checked by predecessor inequalities. At most
        // two extra probes before deterministic binary search on skew.
        if packed && r > 4 {
            let total = if one { self.ones } else { self.n - self.ones };
            let guess = ((index as u64 * self.n as u64) / (total as u64 * step as u64)) as usize;
            let (c, v) = prefix(guess, w);
            if c <= index {
                l = guess;
                skipped = c;
                sample = v;
                if l + 1 < r {
                    let (next, v) = prefix(l + 1, w);
                    if next > index {
                        r = l + 1;
                    } else {
                        l += 1;
                        skipped = next;
                        sample = v;
                    }
                }
            } else {
                r = guess;
                let (last, v) = prefix(r - 1, w);
                if last <= index {
                    l = r - 1;
                    skipped = last;
                    sample = v;
                } else {
                    r -= 1;
                }
            }
        }
        while r - l > 1 {
            let mid = l + (r - l) / 2;
            let (count, v) = prefix(mid, w);
            if count > index {
                r = mid;
            } else {
                l = mid;
                skipped = count;
                sample = v;
            }
        }
        index -= skipped;
        let mut first = l * (step / 64);
        if packed && l == 0 && sample == 0 {
            sample = inspect(&self.samples, 0, w);
        }
        if self.sparse {
            first += sparse::local_word(sample, one, &mut index);
        } else if packed {
            let partials = sample & 0x3fff_ffff;
            let fields = if one { partials } else { BOUNDARIES - partials };
            // Each guarded field is nonnegative independently. A set
            // guard after subtraction means partial <= the residual rank.
            let lane = ((((index as u64 * SPREAD) | GUARD) - fields) & GUARD).count_ones() as usize;
            index -= subprefix(fields, lane);
            first += 2 * lane;
        }
        for j in first..self.words.len() {
            let word = inspect(&self.words, j, w);
            let mut candidates = if one { word } else { !word };
            let pop = candidates.count_ones() as usize;
            if index < pop {
                for _ in 0..index {
                    candidates &= candidates - 1;
                }
                return (j * 64 + candidates.trailing_zeros() as usize, word);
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

    /// Probe the current and next payload words for the adjacent set bit
    /// before buying a second select. This is bounded even on a long run.
    pub(super) fn adjacent(&self, i: usize, w: &mut Work) -> Span {
        if self.n == self.ones {
            return i..i + 1;
        }
        let start = self.cut(i, w);
        if i + 1 == self.ones {
            return start..self.n;
        }
        let j = start + 1;
        let word = j / 64;
        let mut value = inspect(&self.words, word, w) & (u64::MAX << (j % 64));
        if value != 0 {
            return start..word * 64 + value.trailing_zeros() as usize;
        }
        if word + 1 < self.words.len() {
            value = inspect(&self.words, word + 1, w);
            if value != 0 {
                return start..(word + 1) * 64 + value.trailing_zeros() as usize;
            }
        }
        start..self.cut(i + 1, w)
    }

    pub fn group(&self, i: usize, w: &mut Work) -> Span {
        self.expand(i..i + 1, w)
    }

    pub fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        out.payload(&self.words)?;
        out.directory(&self.samples)
    }

    pub fn decode(reader: &mut Decoder, n: usize) -> io::Result<Self> {
        reader.require(Self::stream_bytes(n))?;
        let bits = Self::from_words(n, reader.words(n.div_ceil(64))?);
        if !n.is_multiple_of(64) && bits.words.last().unwrap() >> (n % 64) != 0 {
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

pub(super) fn width(sigma: usize) -> usize {
    (usize::BITS - sigma.saturating_sub(1).leading_zeros()) as usize
}

/// Equal labels in a stable partition form an interval at the last level.
/// The within-interval offset encodes their order in the source stream.
pub(super) struct Matrix {
    layers: Vec<Bits>,
    lsd: bool,
    fold: Option<Box<Fold>>,
}

impl Matrix {
    pub fn new(input: Vec<usize>, sigma: usize, lsd: bool) -> Self {
        Self::compile(input, sigma, lsd, None)
    }

    fn compile(mut input: Vec<usize>, sigma: usize, lsd: bool, fold: Option<Fold>) -> Self {
        let levels = fold.map_or(width(sigma), Fold::levels);
        let mut layers = Vec::with_capacity(levels);
        let mut next = vec![0; input.len()];
        for depth in 0..levels {
            let shift = if lsd { depth } else { levels - 1 - depth };
            let range = fold.map_or(0..input.len(), |f| f.plane(depth, input.len()));
            let digits = &input[range.clone()];
            let bits = Bits::starts(
                digits.len(),
                digits
                    .iter()
                    .enumerate()
                    .filter_map(|(i, &code)| ((code >> shift) & 1 == 1).then_some(i)),
            );
            if depth + 1 < levels {
                let mut at = [range.start, range.end - bits.ones];
                for &code in digits {
                    let j = &mut at[(code >> shift) & 1];
                    next[*j] = code;
                    *j += 1;
                }
                std::mem::swap(&mut input, &mut next);
            }
            layers.push(bits);
        }
        Self {
            layers,
            lsd,
            fold: fold.map(Box::new),
        }
    }

    fn shift(&self, d: usize) -> usize {
        if self.lsd {
            d
        } else {
            self.layers.len() - 1 - d
        }
    }

    /// Invert the stable partitions in linear sweeps over consecutive
    /// bitvectors. The two scratch columns contain suffix codes only.
    pub(super) fn unpack(&self, n: usize, w: &mut Work) -> Vec<u32> {
        let mut suffix = vec![0u32; n];
        if self.layers.is_empty() {
            w.buffered += n as u64;
            return suffix;
        }
        let mut current = vec![0u32; n];
        self.seed(&mut suffix, &mut current, w, |x| x as u32);
        for (d, layer) in self.lower().iter().enumerate().rev() {
            let mut at = [0, n - layer.ones];
            let shift = self.shift(d);
            for (i, chunk) in current.chunks_mut(64).enumerate() {
                let mut bits = inspect(&layer.words, i, w);
                for dest in chunk {
                    let bit = (bits & 1) as usize;
                    *dest = suffix[at[bit]] | ((bit as u32) << shift);
                    at[bit] += 1;
                    bits >>= 1;
                }
            }
            w.buffered += n as u64;
            std::mem::swap(&mut current, &mut suffix);
        }
        self.close(&mut suffix, w, |x| x as u32);
        suffix
    }

    pub fn route(&self, mut i: usize, w: &mut Work) -> (usize, usize) {
        let mut code = 0;
        for (d, bits) in self.lower().iter().enumerate() {
            let (bit, next) = bits.forward(i, w);
            code |= bit << self.shift(d);
            i = next;
        }
        self.terminal(code, i, w)
    }

    pub fn back(&self, i: usize, w: &mut Work) -> (usize, usize) {
        let (mut code, mut i) = self.inverse_start(i, w);
        for (d, bits) in self.lower().iter().enumerate().rev() {
            let base = bits.n - bits.ones;
            let bit = i >= base;
            code |= (bit as usize) << self.shift(d);
            i = bits.select(bit, if bit { i - base } else { i }, w);
        }
        (self.label(code), i)
    }

    /// Absolute terminal cut immediately after all matching labels
    /// in [0, i). Includes the prefix of every other terminal label.
    pub fn boundary(&self, mut i: usize, code: usize, w: &mut Work) -> usize {
        let path = self.path(code);
        for (d, layer) in path.planes.iter().enumerate() {
            i -= path.shift(d);
            let count = layer.rank(i, w);
            i = if path.code >> self.shift(d) & 1 == 0 {
                i - count
            } else {
                layer.n - layer.ones + count
            };
        }
        i + path.offset
    }

    pub fn map(&self, interval: Span, code: usize, w: &mut Work) -> Span {
        self.map_by(interval, code, |_, plane, parent, bit| {
            plane.split(parent, w)[bit].clone()
        })
    }

    fn map_by(
        &self,
        mut interval: Span,
        code: usize,
        mut step: impl FnMut(usize, &Bits, Span, usize) -> Span,
    ) -> Span {
        let path = self.path(code);
        for (d, bits) in path.planes.iter().enumerate() {
            let offset = path.shift(d);
            let local = interval.start - offset..interval.end - offset;
            interval = step(d, bits, local, (path.code >> self.shift(d)) & 1);
        }
        interval.start + path.offset..interval.end + path.offset
    }

    /// Number less than the requested code in an arbitrary source interval.
    pub fn less(&self, r: Span, code: usize, w: &mut Work) -> usize {
        if code == 0 {
            return 0;
        }
        self.lower_rank(r, code, w).0
    }

    /// Partition around one symbol. The final live prefix certifies a hit.
    pub fn lower_rank(&self, r: Span, code: usize, w: &mut Work) -> (usize, bool) {
        let (n, position) = self.lower_terminal(r, code, w);
        (n, position.is_some())
    }

    pub(super) fn lower_terminal(
        &self,
        r: Span,
        code: usize,
        w: &mut Work,
    ) -> (usize, Option<usize>) {
        let (n, hits) = self.lower_span(r, code, w);
        (n, (!hits.is_empty()).then_some(hits.start))
    }

    /// Both monotone rank cuts of a repeated label. The terminal interval
    /// retains exactly the source order of the matching occurrences.
    pub(super) fn lower_span(&self, mut r: Span, code: usize, w: &mut Work) -> (usize, Span) {
        debug_assert!(!self.lsd);
        if code >= 1usize << self.layers.len() {
            return (r.len(), 0..0);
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
        (n, r)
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

    /// Equal labels in two strictly increasing groups. The two distinct
    /// terminal positions address different variable-weight child groups.
    /// A full high-digit range does not prove anything about its suffixes.
    pub(super) fn paired(
        &self,
        a: Span,
        b: Span,
        w: &mut Work,
        emit: &mut dyn FnMut(usize, usize, usize, &mut Work) -> bool,
    ) -> bool {
        self.matching(a, b, w, &mut |label, left, right, w| {
            debug_assert_eq!((left.len(), right.len()), (1, 1));
            emit(label, left.start, right.start, w)
        })
    }

    /// Numeric order of common symbols, retaining the entire range of
    /// occurrences in either operand, including repeated prefixes.
    pub(super) fn matching(
        &self,
        a: Span,
        b: Span,
        w: &mut Work,
        emit: &mut dyn FnMut(usize, Span, Span, &mut Work) -> bool,
    ) -> bool {
        fn visit(
            layers: &[Bits],
            a: Span,
            b: Span,
            base: usize,
            w: &mut Work,
            emit: &mut dyn FnMut(usize, Span, Span, &mut Work) -> bool,
        ) -> bool {
            if a.is_empty() || b.is_empty() {
                return true;
            }
            if let Some((head, tail)) = layers.split_first() {
                let [az, ao] = head.split(a, w);
                let [bz, bo] = head.split(b, w);
                visit(tail, az, bz, base, w, emit)
                    && visit(tail, ao, bo, base + (1 << tail.len()), w, emit)
            } else {
                emit(base, a, b, w)
            }
        }
        debug_assert!(!self.lsd);
        visit(&self.layers, a, b, 0, w, emit)
    }

    /// The source intervals must each contain distinct labels. A full child
    /// certifies all labels of its sibling operand in that numeric range.
    pub fn intersect(
        &self,
        a: Span,
        b: Span,
        w: &mut Work,
        mut emit: Option<&mut OrdinalSink>,
    ) -> u64 {
        debug_assert!(!self.lsd);
        fn descend(
            layers: &[Bits],
            a: Span,
            b: Span,
            base: usize,
            w: &mut Work,
            emit: &mut Option<&mut OrdinalSink>,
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

    pub(super) fn replica(&self, out: &mut Encoder) -> io::Result<()> {
        for layer in &self.layers {
            layer.replica(out)?;
        }
        Ok(())
    }

    pub fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        for layer in &self.layers {
            layer.encode(out)?;
        }
        Ok(())
    }

    pub fn decode(reader: &mut Decoder, n: usize, sigma: usize, lsd: bool) -> io::Result<Self> {
        reader.require(Bits::stream_bytes(n) * width(sigma) as u128)?;
        Ok(Self {
            layers: (0..width(sigma))
                .map(|_| Bits::decode(reader, n))
                .collect::<io::Result<_>>()?,
            lsd,
            fold: None,
        })
    }
}
