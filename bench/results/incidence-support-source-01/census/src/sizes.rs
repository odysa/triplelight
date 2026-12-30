//! Exact bit budgets for decodable list codes. Only numerical summaries
//! survive each 64-key seek page, including byte rounding and checkpoints.
use crate::{Mode, Result};
use std::io::Write;

#[inline]
pub(crate) fn width(x: u32) -> u32 {
    u32::BITS - x.leading_zeros()
}

#[inline]
pub(crate) fn gamma(x: u32) -> u32 {
    2 * x.ilog2() + 1
}

#[derive(Default)]
pub(crate) struct List {
    pub n: u32,
    after: u32,
    gap: u32,
    runs: u32,
    pending: u32,
    skew: u32,
    hot: u32,
}

impl List {
    #[inline]
    pub(crate) fn push(&mut self, p: u32, rank: u32) {
        let distance = p + 1 - self.after;
        let price = gamma(distance);
        self.gap += price;
        if self.n != 0 && distance == 1 {
            self.pending += 1;
        } else {
            if self.pending != 0 {
                self.runs += gamma(self.pending);
            }
            self.runs += price;
            self.pending = 1;
        }
        self.n += 1;
        self.after = p + 1;
        self.skew += gamma(rank + 1);
        self.hot += u32::from(rank < 8);
    }

    pub(crate) fn fixed(&self, p: u32) -> u32 {
        gamma(self.n) + self.n * width(p - 1)
    }

    pub(crate) fn gaps(&self) -> u32 {
        gamma(self.n) + self.gap
    }

    pub(crate) fn adaptive(&self, p: u32) -> u32 {
        // P is the number of predicates in the checked directory. Its
        // ordinals alone form a dense universe. Term IDs never use it.
        let w = width(p - 1);
        let low = (p / self.n).ilog2();
        let ef = self.n * (low + 1) + ((p - 1) >> low);
        let hot = self.hot * 4 + (self.n - self.hot) * (1 + w);
        let body = (self.n * w)
            .min(self.gap)
            .min(self.runs + gamma(self.pending))
            .min(ef)
            .min(self.skew)
            .min(hot)
            .min(p);
        3 + gamma(self.n) + body
    }
}

#[derive(Default)]
pub(crate) struct Degrees {
    natural: u32,
    counts: u32,
    gaps: u32,
    prior: u32,
}

impl Degrees {
    pub(crate) fn push(&mut self, position: u32, d: u32) {
        self.natural += gamma(d);
        if d != 1 {
            self.counts += 1;
            self.gaps += gamma(position - self.prior) + gamma(d - 1);
            self.prior = position;
        }
    }
    pub(crate) fn bits(&self) -> u32 {
        if self.counts == 0 {
            1
        } else {
            2 + self.natural.min(gamma(self.counts) + self.gaps)
        }
    }
}

#[derive(Clone, Copy, Default)]
struct Payload {
    total: u64,
    mini_bytes: u64,
    pad: u64,
    page: u32,
    segment: u32,
    longest: u32,
}

impl Payload {
    fn finish_segment(&mut self) {
        self.longest = self.longest.max(self.segment);
        self.segment = 0;
    }

    fn close(&mut self, len: u32) {
        self.finish_segment();
        if len > 8 {
            let saved = len.div_ceil(8) - 1;
            self.mini_bytes += 1 + u64::from((saved * width(self.longest)).div_ceil(8));
        }
        self.pad += u64::from((8 - self.page % 8) % 8);
        self.total += u64::from(self.page);
        self.page = 0;
        self.longest = 0;
    }
}

pub(crate) struct Pages<const N: usize> {
    keys: u64,
    pairs: u64,
    last: u64,
    key_bytes: u64,
    len: u32,
    widest: u32,
    variable: u32,
    payload: [Payload; N],
}

impl<const N: usize> Pages<N> {
    pub(crate) fn new() -> Self {
        Self {
            keys: 0,
            pairs: 0,
            last: 0,
            key_bytes: 0,
            len: 0,
            widest: 0,
            variable: 0,
            payload: [Payload::default(); N],
        }
    }

    pub(crate) fn number(&self) -> u32 {
        (self.keys / 64) as u32
    }

    pub(crate) fn push(&mut self, key: u64, count: u32, bits: [u32; N]) {
        if self.len != 0 {
            let gap = key - self.last - 1;
            let width = u64::BITS - gap.leading_zeros();
            self.widest = self.widest.max(width);
            self.variable += width.div_ceil(7).max(1);
        }
        self.last = key;
        self.keys += 1;
        self.pairs += u64::from(count);
        self.len += 1;
        for (slot, cost) in self.payload.iter_mut().zip(bits) {
            slot.page += cost;
            slot.segment += cost;
        }
        if self.len == 64 {
            self.close();
        } else if self.len.is_multiple_of(8) {
            for slot in &mut self.payload {
                slot.finish_segment();
            }
        }
    }

    pub(crate) fn close(&mut self) {
        if self.len == 0 {
            return;
        }
        if self.len > 1 {
            let fixed = (self.widest * (self.len - 1)).div_ceil(8);
            self.key_bytes += 1 + u64::from(fixed.min(self.variable));
        }
        for slot in &mut self.payload {
            slot.close(self.len);
        }
        self.variable = 0;
        self.widest = 0;
        self.len = 0;
    }

    pub(crate) fn report(
        &self,
        mode: Mode,
        plans: [(&str, u64); N],
        out: &mut impl Write,
    ) -> Result<()> {
        let pages = self.keys.div_ceil(64);
        let directory = 16 * pages + 8;
        for (body, (name, table)) in self.payload.iter().zip(plans) {
            let bytes = 128
                + directory
                + self.key_bytes
                + body.mini_bytes
                + (body.total + body.pad) / 8
                + table;
            writeln!(
                out,
                "size\t{}\t{name}\t{}\t{}\t{pages}\t{directory}\t{}\t{}\t{}\t{}\t{table}\t{bytes}",
                mode.name(),
                self.keys,
                self.pairs,
                self.key_bytes,
                body.mini_bytes,
                body.total,
                body.pad
            )?;
        }
        Ok(())
    }
}
