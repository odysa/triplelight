//! A shifted gap keeps the SP→PS permutation alphabetic. Only low
//! predicates whose q has two preimages need to visit the high bit.
use super::{inspect, malformed, width, Bits, Code, Decoder, Matrix, Span, SupportRanks, Work};
use std::io;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(in super::super) struct Fold {
    first: u32,
    active: u32,
    half: u16,
    extra: u16,
    pivot: u16,
}

impl Fold {
    pub(in super::super) fn requested(
        mode: &str,
        m: usize,
        sigma: usize,
        labels: impl Iterator<Item = usize>,
    ) -> Option<Self> {
        let ranks = std::env::var("TL_SUCCINCT_RANK").unwrap_or_default();
        Self::choose(m, sigma, labels, mode, &ranks)
    }

    fn choose(
        m: usize,
        sigma: usize,
        labels: impl Iterator<Item = usize>,
        mode: &str,
        ranks: &str,
    ) -> Option<Self> {
        if !matches!(mode, "adaptive" | "first" | "last")
            || m > u32::MAX as usize
            || !(3..=super::super::P_LIMIT).contains(&sigma)
            || sigma.is_power_of_two()
        {
            return None;
        }
        let half = 1 << (width(sigma) - 1);
        let window = 2 * (sigma - half);
        let mut counts = vec![0usize; sigma];
        for p in labels {
            counts[p] += 1;
        }
        let mut first = 0;
        let mut active = counts[..window].iter().sum::<usize>();
        let mut best = (0, first, active);
        if mode != "first" {
            for t in 0..sigma - window {
                first += counts[t];
                active = active - counts[t] + counts[t + window];
                if mode == "last" || active < best.2 {
                    best = (t + 1, first, active);
                }
            }
        }
        let (t, first, active) = best;
        // The central layer stays dense. Include the complete header
        // delta and the loss of any previously sparse samples.
        let old = SupportRanks::choose(m, sigma, ranks);
        let new = SupportRanks::choose(m, half, ranks);
        let lost = old.mask().count_ones() - new.mask().count_ones();
        let delta = m.div_ceil(super::STEP) - m.div_ceil(super::sparse::STEP);
        let saved = Bits::stream_bytes(m) + 8 * u128::from(old.mask() != 0);
        let paid = Bits::stream_bytes(active) + 16 + 8 * u128::from(lost) * delta as u128;
        (paid < saved).then_some(Self {
            first: first as u32,
            active: active as u32,
            half: half as u16,
            extra: (sigma - half) as u16,
            pivot: t as u16,
        })
    }

    pub(in super::super) fn low_alphabet(self) -> usize {
        self.half.into()
    }

    pub(in super::super) fn header(self, ranks: SupportRanks) -> [u64; 2] {
        [
            ranks.mask() | (u64::from(self.pivot) << 32),
            u64::from(self.first) | (u64::from(self.active) << 32),
        ]
    }

    pub(in super::super) fn restore(
        reader: &mut Decoder,
        m: usize,
        [subjects, sigma]: [usize; 2],
        [profile, cuts]: [u64; 2],
    ) -> io::Result<(Bits, Matrix)> {
        if m > u32::MAX as usize
            || !(3..=super::super::P_LIMIT).contains(&sigma)
            || sigma.is_power_of_two()
        {
            return Err(malformed());
        }
        let half = 1 << (width(sigma) - 1);
        let extra = sigma - half;
        let t = (profile >> 32) as usize;
        let first = cuts as u32 as usize;
        let active = (cuts >> 32) as usize;
        if t > half - extra
            || first < t
            || active < 2 * extra
            || first + active + (half - extra - t) > m
        {
            return Err(malformed());
        }
        let fold = Self {
            first: first as u32,
            active: active as u32,
            half: half as u16,
            extra: extra as u16,
            pivot: t as u16,
        };
        let ranks = SupportRanks::checked(profile & u64::from(u32::MAX), m, half)?;
        let (marks, mut matrix) = ranks.restore(reader, m, [subjects, half])?;
        let top = Bits::decode(reader, active)?;
        if !(extra..=active - extra).contains(&top.ones) {
            return Err(malformed());
        }
        // Verify every implied symbol. Every q must be present. In the
        // clipped interval its adjacent cuts must bound both polarities.
        let w = &mut Work::default();
        let mut left = 0;
        for q in 0..half {
            let right = matrix.boundary(m, q, w);
            if right <= left
                || (q == t && left != first)
                || (q + 1 == t + extra && right != first + active)
            {
                return Err(malformed());
            }
            if (t..t + extra).contains(&q) {
                if right > first + active {
                    return Err(malformed());
                }
                let ones = top.rank(right - first, w) - top.rank(left - first, w);
                if ones == 0 || ones == right - left {
                    return Err(malformed());
                }
            }
            left = right;
        }
        matrix.layers.push(top);
        matrix.fold = Some(Box::new(fold));
        Ok((marks, matrix))
    }

    pub(super) fn region(self) -> Span {
        let start = self.first as usize;
        start..start + self.active as usize
    }

    fn code(self, p: usize) -> usize {
        let r = self.extra as usize;
        if p < self.pivot as usize + r {
            p
        } else {
            p + self.low_alphabet() - r
        }
    }

    fn label(self, code: usize) -> usize {
        if code < self.low_alphabet() {
            code
        } else {
            code - self.low_alphabet() + self.extra as usize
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
        &self.layers[..self.layers.len() - usize::from(self.fold.is_some())]
    }

    pub(super) fn terminal(&self, q: usize, i: usize, w: &mut Work) -> (usize, usize) {
        self.terminal_by(q, i, |bits, pos| bits.forward(pos, w))
    }

    pub(super) fn terminal_by(
        &self,
        q: usize,
        i: usize,
        step: impl FnOnce(&Bits, usize) -> (usize, usize),
    ) -> (usize, usize) {
        let Some(f) = self.fold() else { return (q, i) };
        let range = f.region();
        let (high, next) = if range.contains(&i) {
            let (bit, j) = step(self.layers.last().unwrap(), i - range.start);
            (bit, j + range.start)
        } else {
            (usize::from(i >= range.end), i)
        };
        (q + high * f.extra as usize, next)
    }

    pub(super) fn inverse_start(&self, i: usize, w: &mut Work) -> (usize, usize) {
        self.inverse_by(i, |bits, high, rank| bits.select(high, rank, w))
    }

    pub(super) fn inverse_by(
        &self,
        i: usize,
        step: impl FnOnce(&Bits, bool, usize) -> usize,
    ) -> (usize, usize) {
        let Some(f) = self.fold() else { return (0, i) };
        let range = f.region();
        if !range.contains(&i) {
            return (usize::from(i >= range.end) * f.low_alphabet(), i);
        }
        let top = self.layers.last().unwrap();
        let j = i - range.start;
        let zeros = top.n - top.ones;
        let high = j >= zeros;
        let pos = step(top, high, if high { j - zeros } else { j });
        (usize::from(high) * f.low_alphabet(), pos + range.start)
    }

    pub(super) fn label(&self, code: usize) -> usize {
        self.fold().map_or(code, |f| f.label(code))
    }

    pub(super) fn path(&self, label: usize) -> Path<'_> {
        let Some(f) = self.fold() else {
            return Path {
                code: label,
                planes: &self.layers,
                offset: 0,
            };
        };
        let t = f.pivot as usize;
        let paired = (t..t + 2 * f.extra as usize).contains(&label);
        Path {
            code: f.code(label),
            planes: if paired { &self.layers } else { self.lower() },
            offset: if paired { f.first as usize } else { 0 },
        }
    }

    /// Initialize an already-zero temporary label column in the order
    /// just before the final partition. The exterior needs no payload.
    pub(super) fn seed<T: Copy>(&self, out: &mut [T], w: &mut Work, cast: impl Fn(usize) -> T) {
        let Some(f) = self.fold() else { return };
        let region = f.region();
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
}

impl Path<'_> {
    pub(super) fn shift(&self, depth: usize) -> usize {
        if depth + 1 == self.planes.len() {
            self.offset
        } else {
            0
        }
    }
}

#[cfg(test)]
mod tests;
