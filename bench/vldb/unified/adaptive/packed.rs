//! Fixed-width integer columns. Local endpoint labels are monotone,
//! so we pack label minus first label minus position. A consecutive
//! interval has zero-width gaps, including intervals ending at u64::MAX.
use super::image::{guard, Field, Input, Sink};
use crate::contract::Work;
use std::io;

#[derive(PartialEq, Eq)]
pub(super) struct Packed {
    len: usize,
    width: usize,
    words: Vec<u64>,
}

impl Packed {
    /// Charge the complete packed field up front. The accumulator
    /// consumes each stored word at most once, including split codes.
    pub(super) fn sweep(&self, w: &mut Work) -> impl ExactSizeIterator<Item = u64> + '_ {
        w.read_bytes += (5 + 8 * self.words.len()) as u64;
        let width = self.width;
        let mask = (1u128 << width) - 1;
        let mut bits = 0;
        let mut pending = 0u128;
        let mut words = self.words.iter();
        (0..self.len).map(move |_| {
            if bits < width {
                pending |= u128::from(*words.next().unwrap()) << bits;
                bits += 64;
            }
            let value = (pending & mask) as u64;
            pending >>= width;
            bits -= width;
            value
        })
    }

    pub(super) fn new(values: &[u64]) -> Self {
        let max = values.iter().copied().max().unwrap_or(0);
        Self::with_limit(values, max)
    }

    pub(super) fn with_limit(values: &[u64], max: u64) -> Self {
        debug_assert!(values.iter().all(|&v| v <= max));
        let width = 64 - max.leading_zeros() as usize;
        let mut words = vec![0; (values.len() * width).div_ceil(64)];
        if width != 0 {
            for (i, &v) in values.iter().enumerate() {
                let at = i * width;
                let shift = at % 64;
                words[at / 64] |= v << shift;
                if shift + width > 64 {
                    words[at / 64 + 1] |= v >> (64 - shift);
                }
            }
        }
        Self {
            len: values.len(),
            width,
            words,
        }
    }

    pub(super) fn len(&self) -> usize {
        self.len
    }

    pub(super) fn get(&self, i: usize, work: &mut Work) -> u64 {
        debug_assert!(i < self.len);
        work.read_bytes += 1;
        if self.width == 0 {
            return 0;
        }
        let at = i * self.width;
        let shift = at % 64;
        let mut v = self.words[at / 64] >> shift;
        work.read_bytes += 8;
        if shift + self.width > 64 {
            v |= self.words[at / 64 + 1] << (64 - shift);
            work.read_bytes += 8;
        }
        v & (u64::MAX >> (64 - self.width))
    }

    pub(super) fn save(&self, sink: &mut Sink, role: Field) -> io::Result<()> {
        sink.u32(self.len)?;
        sink.put(&[self.width as u8], Field::Frame)?;
        for w in &self.words {
            sink.put(&w.to_le_bytes(), role)?;
        }
        Ok(())
    }

    pub(super) fn open(src: &mut Input) -> io::Result<Self> {
        let len = src.u32()?;
        let width = usize::from(src.u8()?);
        guard(width <= 64)?;
        let words = src
            .take((len * width).div_ceil(64) * 8)?
            .as_chunks::<8>()
            .0
            .iter()
            .map(|s| u64::from_le_bytes(*s))
            .collect();
        Ok(Self { len, width, words })
    }
}

pub(super) struct Axis {
    first: u64,
    gaps: Packed,
}

impl Axis {
    pub(super) fn sweep_bytes(&self) -> u64 {
        13 + 8 * self.gaps.words.len() as u64
    }

    /// Lower bound on the work of rank(). Its 13-byte header
    /// supplies the base, number of labels and packed gap width.
    pub(super) fn probe_floor(&self, id: u64, in_bounds: bool) -> u64 {
        if self.gaps.width == 0 {
            return 13 + 9 * u64::from(id.saturating_sub(self.first) < self.len() as u64);
        }
        if id <= self.first {
            return 13 + 17;
        }
        let steps = (self.len() + 1).ilog2();
        13 + 17 * (u64::from(steps) + u64::from(in_bounds))
    }

    pub(super) fn sweep(&self, w: &mut Work) -> impl ExactSizeIterator<Item = u64> + '_ {
        w.read_bytes += 8;
        let base = self.first;
        self.gaps
            .sweep(w)
            .enumerate()
            .map(move |(i, gap)| base + i as u64 + gap)
    }

    pub(super) fn new(values: &[u64]) -> Self {
        let first = values[0];
        let gaps: Vec<_> = values
            .iter()
            .enumerate()
            .map(|(i, &v)| v - first - i as u64)
            .collect();
        Self {
            first,
            gaps: Packed::new(&gaps),
        }
    }

    pub(super) fn len(&self) -> usize {
        self.gaps.len
    }

    pub(super) fn base(&self) -> u64 {
        self.first
    }

    pub(super) fn id(&self, rank: usize, work: &mut Work) -> u64 {
        work.read_bytes += 8;
        self.first + rank as u64 + self.gaps.get(rank, work)
    }

    pub(super) fn aligned(&self, other: &Self, work: &mut Work) -> bool {
        if std::ptr::eq(self, other) {
            return true;
        }
        work.read_bytes += 18;
        self.first == other.first && self.gaps.width == 0 && other.gaps.width == 0
    }

    pub(super) fn lower(&self, value: u64, work: &mut Work) -> usize {
        work.read_bytes += 13;
        if self.gaps.width == 0 || value <= self.first {
            return value.saturating_sub(self.first).min(self.len() as u64) as usize;
        }
        lower(0, self.len(), |i| self.id(i, work) < value)
    }

    pub(super) fn rank(&self, value: u64, work: &mut Work) -> Option<usize> {
        let i = self.lower(value, work);
        (i < self.len() && self.id(i, work) == value).then_some(i)
    }

    pub(super) fn save(&self, sink: &mut Sink) -> io::Result<()> {
        sink.put(&self.first.to_le_bytes(), Field::Data)?;
        self.gaps.save(sink, Field::Data)
    }

    pub(super) fn open(src: &mut Input) -> io::Result<Self> {
        let first = src.u64()?;
        let gaps = Packed::open(src)?;
        guard(gaps.len > 0 && gaps.get(0, &mut Work::default()) == 0)?;
        if gaps.width > 0 {
            let mut prior = 0;
            for i in 0..gaps.len {
                let current = gaps.get(i, &mut Work::default());
                guard(prior <= current)?;
                prior = current;
            }
        }
        let last = gaps.len - 1;
        guard(
            first
                .checked_add(last as u64)
                .and_then(|n| n.checked_add(gaps.get(last, &mut Work::default())))
                .is_some(),
        )?;
        Ok(Self { first, gaps })
    }
}

pub(super) fn lower(mut lo: usize, mut hi: usize, mut before: impl FnMut(usize) -> bool) -> usize {
    while lo < hi {
        let mid = lo + (hi - lo) / 2;
        if before(mid) {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    lo
}

pub(super) fn ones(mut word: u64) -> impl Iterator<Item = usize> {
    std::iter::from_fn(move || {
        if word == 0 {
            return None;
        }
        let i = word.trailing_zeros() as usize;
        word &= word - 1;
        Some(i)
    })
}

#[test]
fn sequential_reservoir_charges_each_word_once_at_all_widths() {
    let mut seed = 0x2cba6c3946d16e2du64;
    for bits in 0..=64 {
        let limit = ((1u128 << bits) - 1) as u64;
        for n in [0, 1, 2, 63, 64, 65, 127, 128, 129] {
            let values: Vec<_> = (0..n)
                .map(|_| {
                    seed = seed.rotate_left(19).wrapping_mul(0x9e3779b97f4a7c15);
                    seed & limit
                })
                .collect();
            let field = Packed::with_limit(&values, limit);
            let mut w = Work::default();
            let got: Vec<_> = field.sweep(&mut w).collect();
            assert_eq!(values, got);
            assert_eq!(w.read_bytes, 5 + 8 * (n * bits as u64).div_ceil(64));
        }
    }
}

#[test]
fn rank_floor_includes_successors_missing_ids_and_endpoint_extremes() {
    for n in 1usize..=2048 {
        for dense in [false, true] {
            let step = if dense { 1 } else { 97 };
            let labels: Vec<_> = (0..n as u64).map(|i| 3 + step * i).collect();
            let axis = Axis::new(&labels);
            let mut w = Work::default();
            assert!(axis.sweep(&mut w).eq(labels.iter().copied()));
            assert_eq!(w.read_bytes, axis.sweep_bytes());
            let last = labels[n - 1];
            for key in [
                0,
                1,
                2,
                3,
                4,
                5,
                last / 2,
                last - 1,
                last,
                last + 1,
                u64::MAX,
            ] {
                let before = w.read_bytes;
                let result = axis.rank(key, &mut w);
                assert_eq!(result, labels.binary_search(&key).ok());
                let actual = w.read_bytes - before;
                assert!(axis.probe_floor(key, false) <= actual);
                if (3..=last).contains(&key) {
                    assert!(axis.probe_floor(key, true) <= actual);
                }
            }
        }
    }
}
