//! Aligned windows of RDF IDs. A high-level jump every 4,096 values
//! bounds successor work in an arbitrarily long gap. A common origin
//! makes intersection independent of the original frame boundaries.
use crate::model::TermId;
use std::io;

const STRIDE: usize = 64;

pub(super) struct Words {
    base: u64,
    bits: Vec<u64>,
    jumps: Vec<u32>,
    count: u64,
}

fn zeros<T: Default + Clone>(n: usize) -> Option<Vec<T>> {
    let mut result = Vec::new();
    result.try_reserve_exact(n).ok()?;
    if result.capacity() != n {
        return None;
    }
    result.resize(n, T::default());
    Some(result)
}

pub(super) struct Layout {
    base: u64,
    words: usize,
    jumps: usize,
}

/// Both complete and progressive projections admit the same dense spans.
pub(super) fn dense_span(lo: TermId, hi: TermId, count: u64) -> Option<(u64, usize)> {
    let base = lo.0 >> 6;
    let words = (hi.0 >> 6).checked_sub(base)? + 1;
    // Reject very sparse ID spans. Two bitmap words cost the same
    // payload as two raw IDs. Keep at least a factor of two margin.
    if words > count / 2 || words >= u64::from(u32::MAX) {
        return None;
    }
    Some((base, usize::try_from(words).ok()?))
}

impl Layout {
    pub(super) fn new(lo: TermId, hi: TermId, count: u64) -> Option<Self> {
        let (base, words) = dense_span(lo, hi, count)?;
        Some(Self {
            base,
            words,
            jumps: words.div_ceil(STRIDE) + 1,
        })
    }

    pub(super) fn bytes(&self) -> Option<usize> {
        self.words
            .checked_mul(8)?
            .checked_add(self.jumps.checked_mul(4)?)
    }

    pub(super) fn build(
        self,
        count: u64,
        check: &dyn Fn(),
        fill: impl FnOnce(&mut dyn FnMut(u64, u64) -> io::Result<()>) -> io::Result<()>,
    ) -> io::Result<Option<Words>> {
        let Some(mut bits) = zeros::<u64>(self.words) else {
            return Ok(None);
        };
        let Some(mut jumps) = zeros::<u32>(self.jumps) else {
            return Ok(None);
        };
        fill(&mut |word, mask| {
            let target = word
                .checked_sub(self.base)
                .and_then(|n| usize::try_from(n).ok())
                .and_then(|n| bits.get_mut(n))
                .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidData, "tail out of bounds"))?;
            *target |= mask;
            Ok(())
        })?;
        let mut next = self.words as u32;
        jumps[self.jumps - 1] = next;
        for i in (0..self.jumps - 1).rev() {
            if i.is_multiple_of(STRIDE) {
                check()
            }
            let start = i * STRIDE;
            let chunk = &bits[start..self.words.min(start + STRIDE)];
            if let Some(n) = chunk.iter().position(|&word| word != 0) {
                next = (start + n) as u32
            }
            jumps[i] = next;
        }
        Ok(Some(Words {
            base: self.base,
            bits,
            jumps,
            count,
        }))
    }
}

impl Words {
    pub(super) fn len(&self) -> u64 {
        self.count
    }

    pub(super) fn contains(&self, key: TermId) -> bool {
        self.mask(key.0 >> 6) & (1 << (key.0 & 63)) != 0
    }

    pub(super) fn mask(&self, word: u64) -> u64 {
        word.checked_sub(self.base)
            .and_then(|n| usize::try_from(n).ok())
            .and_then(|n| self.bits.get(n))
            .copied()
            .unwrap_or(0)
    }

    pub(super) fn seek(&self, target: TermId) -> Option<TermId> {
        let key = target.0.max(self.base << 6);
        let at = usize::try_from((key >> 6) - self.base).ok()?;
        let first = *self.bits.get(at)? & (u64::MAX << (key & 63));
        let decode = |pos: usize, bits: u64| {
            TermId(((self.base + pos as u64) << 6) | u64::from(bits.trailing_zeros()))
        };
        if first != 0 {
            return Some(decode(at, first));
        }
        let group = at / STRIDE + 1;
        let limit = self.bits.len().min(group * STRIDE);
        let index = self.bits[at + 1..limit]
            .iter()
            .position(|&x| x != 0)
            .map_or_else(|| self.jumps[group] as usize, |n| at + 1 + n);
        self.bits.get(index).map(|&w| decode(index, w))
    }

    pub(super) fn visit(&self, emit: &mut dyn FnMut(TermId)) {
        for (i, &word) in self.bits.iter().enumerate() {
            expand(self.base + i as u64, word, emit)
        }
    }

    /// Work only on the overlap. Intersect two lists without constructing
    /// any intermediate, then AND any remaining filters into each word.
    pub(super) fn common(
        lists: &[&Self],
        check: &dyn Fn(),
        mut emit: Option<&mut dyn FnMut(TermId)>,
    ) -> u64 {
        let lo = lists.iter().map(|v| v.base).max().unwrap();
        let hi = lists
            .iter()
            .map(|v| v.base + v.bits.len() as u64)
            .min()
            .unwrap();
        if hi <= lo {
            return 0;
        }
        let mut slices = [&[][..]; super::LISTS];
        for (list, slot) in lists.iter().zip(&mut slices) {
            *slot = &list.bits[(lo - list.base) as usize..(hi - list.base) as usize];
        }
        let a = slices[0];
        let b = slices[1];
        let rest = &slices[2..lists.len()];
        let mut n = 0;
        for (j, (aa, bb)) in a.chunks(STRIDE).zip(b.chunks(STRIDE)).enumerate() {
            check();
            let begin = j * STRIDE;
            if emit.is_none() && rest.is_empty() {
                n += aa
                    .iter()
                    .zip(bb)
                    .map(|(x, y)| (x & y).count_ones() as u64)
                    .sum::<u64>();
                continue;
            }
            for (i, (x, y)) in aa.iter().zip(bb).enumerate() {
                let mut word = x & y;
                for other in rest {
                    word &= other[begin + i]
                }
                n += u64::from(word.count_ones());
                if let Some(f) = &mut emit {
                    expand(lo + (begin + i) as u64, word, *f)
                }
            }
        }
        n
    }
}

fn expand(word: u64, mut mask: u64, emit: &mut dyn FnMut(TermId)) {
    while mask != 0 {
        emit(TermId((word << 6) | u64::from(mask.trailing_zeros())));
        mask &= mask - 1;
    }
}
