//! Fixed-width integer columns. Local endpoint labels are monotone,
//! so we pack label minus first label minus position. A consecutive
//! interval has zero-width gaps, including intervals ending at u64::MAX.
mod axis;
mod draft;
pub(super) use draft::Draft;
mod margins;
mod messages;
pub(super) use margins::{Cursor, Ordered, Window};
pub(crate) use margins::{Grouping, Natural, RunOrder, Traversal};
pub(super) use messages::Receiver;
#[cfg(test)]
mod tests;
use super::image::{guard, Field, Input, Sink};
use crate::contract::Work;
pub(crate) use axis::Synthesis;
pub(super) use axis::{local_bytes, Axis, Endpoints, Layout, SlotRanks};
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
        self.save_tagged(sink, role, (self.len, self.width as u8), &[])
    }

    fn save_tagged(
        &self,
        sink: &mut Sink,
        role: Field,
        (count, tag): (usize, u8),
        links: &[u8],
    ) -> io::Result<()> {
        sink.u32(count)?;
        sink.put(&[tag], Field::Frame)?;
        sink.put(links, Field::Index)?;
        self.save_words(sink, role)
    }

    fn save_words(&self, sink: &mut Sink, role: Field) -> io::Result<()> {
        for w in &self.words {
            sink.put(&w.to_le_bytes(), role)?;
        }
        Ok(())
    }

    pub(super) fn open(src: &mut Input) -> io::Result<Self> {
        let len = src.u32()?;
        let width = usize::from(src.u8()?);
        Self::body(src, len, width)
    }

    fn body(src: &mut Input, len: usize, width: usize) -> io::Result<Self> {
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
