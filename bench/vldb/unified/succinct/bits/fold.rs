//! An interval of consecutive low keys may have multiple preimages.
//! Its higher digits occupy just that interval at every local level.
use super::{inspect, malformed, width, Bits, Code, Decoder, Matrix, Span, SupportRanks, Work};
use std::ops::{BitOr, Shl};

mod plan;
mod wire;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(in super::super) struct Fold {
    first: u32,
    active: u32,
    half: u16,
    extra: u16,
    pivot: u16,
    depth: u8,
}

impl Fold {
    pub(in super::super) fn low_alphabet(self) -> usize {
        self.half.into()
    }

    fn levels_low(self) -> usize {
        self.half.trailing_zeros() as usize
    }

    // For the first label, an omitted end rank enters the local range
    // only when t=0. A single column occupies its entire first plane.
    // Later local planes always separate at least labels 0 and T.
    pub(super) fn initial_local(self) -> usize {
        if self.pivot == 0 {
            self.depth as usize - usize::from(self.lanes() == 1)
        } else {
            0
        }
    }

    pub(super) fn levels(self) -> usize {
        self.levels_low() + self.depth as usize
    }

    fn lanes(self) -> usize {
        (self.extra as usize).div_ceil((1 << self.depth) - 1)
    }

    fn window(self) -> usize {
        self.lanes() + self.extra as usize
    }

    pub(super) fn region(self) -> Span {
        let start = self.first as usize;
        start..start + self.active as usize
    }

    pub(super) fn plane(self, d: usize, n: usize) -> Span {
        if d < self.levels_low() {
            0..n
        } else {
            self.region()
        }
    }

    fn code(self, p: usize) -> usize {
        let t = self.pivot as usize;
        if p < t {
            p
        } else if p >= t + self.window() {
            p - self.extra as usize
        } else {
            let r = p - t;
            t + r % self.lanes() + self.low_alphabet() * (r / self.lanes())
        }
    }

    fn label(self, code: usize) -> usize {
        let q = code & (self.low_alphabet() - 1);
        if q >= self.pivot as usize + self.lanes() {
            q + self.extra as usize
        } else {
            q + (code >> self.levels_low()) * self.lanes()
        }
    }
}

impl Matrix {
    pub(in super::super) fn fold(&self) -> Option<Fold> {
        self.fold.as_deref().copied()
    }

    pub(in super::super) fn predicates<C: Code>(
        mut labels: Vec<C>,
        sigma: usize,
        fold: Option<Fold>,
    ) -> Self {
        if let Some(f) = fold {
            for p in &mut labels {
                *p = C::ordinal(f.code(p.value()));
            }
        }
        C::compile(labels, sigma, true, fold)
    }

    pub(super) fn lower(&self) -> &[Bits] {
        &self.layers[..self.fold().map_or(self.layers.len(), Fold::levels_low)]
    }

    pub(super) fn terminal(&self, q: usize, i: usize, w: &mut Work) -> (usize, usize) {
        self.terminal_by(q, i, |_, bits, _, pos| bits.forward(pos, w))
    }

    pub(super) fn terminal_by(
        &self,
        mut code: usize,
        mut i: usize,
        mut step: impl FnMut(usize, &Bits, usize, usize) -> (usize, usize),
    ) -> (usize, usize) {
        let Some(f) = self.fold() else {
            return (code, i);
        };
        let range = f.region();
        if range.contains(&i) {
            i -= range.start;
            for (d, bits) in self.layers.iter().enumerate().skip(f.levels_low()) {
                let (bit, j) = step(d, bits, f.label(code), i);
                code |= bit << d;
                i = j;
            }
            i += range.start;
        }
        (f.label(code), i)
    }

    pub(super) fn inverse_start(&self, i: usize, w: &mut Work) -> (usize, usize) {
        self.inverse_by(i, |_, bits, high, rank| bits.select(high, rank, w))
    }

    pub(super) fn inverse_by(
        &self,
        mut i: usize,
        mut step: impl FnMut(usize, &Bits, bool, usize) -> usize,
    ) -> (usize, usize) {
        let Some(f) = self.fold() else { return (0, i) };
        let range = f.region();
        if !range.contains(&i) {
            return (0, i);
        }
        let mut code = 0;
        i -= range.start;
        for d in (f.levels_low()..self.layers.len()).rev() {
            let bits = &self.layers[d];
            let zeros = bits.n - bits.ones;
            let high = i >= zeros;
            code |= usize::from(high) << d;
            i = step(d, bits, high, if high { i - zeros } else { i });
        }
        (code, i + range.start)
    }

    pub(in super::super) fn label(&self, code: usize) -> usize {
        self.fold().map_or(code, |f| f.label(code))
    }

    pub(super) fn path(&self, label: usize) -> Path<'_> {
        let Some(f) = self.fold() else {
            return Path {
                code: label,
                planes: &self.layers,
                offset: 0,
                entry: 0,
            };
        };
        let t = f.pivot as usize;
        let paired = (t..t + f.window()).contains(&label);
        Path {
            code: f.code(label),
            planes: if paired { &self.layers } else { self.lower() },
            offset: if paired { f.first as usize } else { 0 },
            entry: f.levels_low(),
        }
    }

    /// Start a bulk inverse at the lower levels. For multiple clipped
    /// planes use stable merges with the caller's existing scratch.
    pub(super) fn seed<T: Copy + From<u8> + BitOr<Output = T> + Shl<usize, Output = T>>(
        &self,
        out: &mut [T],
        tmp: &mut [T],
        w: &mut Work,
        cast: impl Fn(usize) -> T,
    ) {
        let Some(f) = self.fold() else { return };
        let region = f.region();
        if f.multiple() {
            let active = &mut out[region];
            for d in (f.levels_low()..self.layers.len()).rev() {
                self.layers[d].merge(active, tmp, d, w);
            }
            return;
        }
        let k = f.low_alphabet();
        out[region.end..].fill(cast(k));
        let top = self.layers.last().unwrap();
        for (i, chunk) in out[region.clone()].chunks_mut(64).enumerate() {
            let mut bits = inspect(&top.words, i, w);
            for target in chunk {
                *target = cast((bits as usize & 1) * k);
                bits >>= 1;
            }
        }
        w.buffered += (out.len() - region.start) as u64;
    }

    pub(super) fn close<T: Copy + Into<u32>>(
        &self,
        out: &mut [T],
        w: &mut Work,
        cast: impl Fn(usize) -> T,
    ) {
        if let Some(f) = self.fold() {
            for cell in out.iter_mut() {
                *cell = cast(f.label((*cell).into() as usize));
            }
            w.buffered += out.len() as u64;
        }
    }
}

pub(super) struct Path<'a> {
    pub(super) code: usize,
    pub(super) planes: &'a [Bits],
    pub(super) offset: usize,
    entry: usize,
}

impl Path<'_> {
    pub(super) fn shift(&self, depth: usize) -> usize {
        if depth == self.entry {
            self.offset
        } else {
            0
        }
    }
}

#[cfg(test)]
mod tests;
