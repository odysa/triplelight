//! Stable source walks. A strict miss purchases the original scalar operation.
//! The optional inverse extension spends only guaranteed savings already earned.
use super::{inspect, Bits, Matrix, Span, Work};

const BANKS: usize = 16;
const LAYERS: usize = 16;

#[derive(Default, Clone, Copy)]
struct Forward {
    suffix: u64,
    next: u32,
    ones: u32,
}

impl Forward {
    /// next=0 and an empty suffix represent the known empty prefix. A
    /// collision is safe because a coordinate identifies its exact rank
    /// in this layer, irrespective of the caller's predicate history.
    #[inline]
    fn step(&mut self, bits: &Bits, i: usize, w: &mut Work) -> (usize, usize) {
        debug_assert!(bits.n <= u32::MAX as usize && i < bits.n);
        if self.next as usize != i {
            let word = inspect(&bits.words, i / 64, w);
            let below = (1u64 << (i % 64)) - 1;
            let before = bits.ones_before_word(i / 64, w);
            self.ones = before as u32 + (word & below).count_ones();
            self.suffix = word >> (i % 64);
        } else if i.is_multiple_of(64) {
            self.suffix = inspect(&bits.words, i / 64, w);
        }
        let one = (self.suffix & 1) as usize;
        let before = self.ones as usize;
        self.next = (i + 1) as u32;
        self.ones += one as u32;
        self.suffix >>= 1;
        let next = if one == 0 {
            i - before
        } else {
            bits.n - bits.ones + before
        };
        (one, next)
    }
}

mod select;
use select::Inverse;
pub(in super::super) use select::SelectMeter;

impl Bits {
    pub(in super::super) fn strict_cuts<'a>(
        &'a self,
        w: &mut Work,
        meter: &'a mut SelectMeter,
    ) -> impl FnMut(usize, &mut Work) -> usize + 'a {
        let mut cursor = Inverse::default();
        w.buffered += 1;
        move |s, w| {
            if s == self.ones {
                self.n
            } else if s == 0 || self.n == self.ones {
                s
            } else {
                cursor.step(self, true, s, meter, w)
            }
        }
    }

    pub(in super::super) fn strict_owners(
        &self,
        w: &mut Work,
    ) -> impl FnMut(usize, &mut Work) -> usize + '_ {
        let mut carry = self.owner_cursor(w);
        move |i, w| {
            if self.n == self.ones {
                i
            } else if i + 1 == self.n || (i + 1).is_multiple_of(64) {
                // Scalar rank at an endpoint can skip its payload word.
                self.owner(i, w)
            } else {
                carry(i, w)
            }
        }
    }
}

impl Matrix {
    fn clipped_carry(&self, direction: &str) -> bool {
        self.fold.is_some()
            && std::env::var("TL_SUCCINCT_FOLD_CARRY")
                .is_ok_and(|mode| mode == "both" || mode == direction)
    }

    /// Each of the first five layers has a distinct cursor per low-bit
    /// prefix. Subsequent layers multiplex their prefixes modulo BANKS.
    pub(in super::super) fn strict_route(
        &self,
        w: &mut Work,
    ) -> impl FnMut(usize, &mut Work) -> (usize, usize) + '_ {
        debug_assert!(self.lsd && self.layers.len() <= LAYERS);
        let mut banks = [[Forward::default(); BANKS]; LAYERS];
        let carry = self.clipped_carry("forward");
        w.buffered += (LAYERS * BANKS) as u64;
        move |mut i, w| {
            let mut key = 0;
            for (d, layer) in self.lower().iter().enumerate() {
                let cursor = &mut banks[d][key % BANKS];
                let (bit, target) = cursor.step(layer, i, w);
                key |= bit << d;
                i = target;
            }
            if carry {
                self.terminal_by(key, i, |d, layer, branch, local| {
                    banks[d][branch % BANKS].step(layer, local, w)
                })
            } else {
                self.terminal(key, i, w)
            }
        }
    }

    pub(in super::super) fn strict_back<'a>(
        &'a self,
        w: &mut Work,
        meter: &'a mut SelectMeter,
    ) -> impl FnMut(usize, &mut Work) -> (usize, usize) + 'a {
        self.strict_mapped(w, meter, None).1
    }

    pub(in super::super) fn strict_mapped<'a>(
        &'a self,
        w: &mut Work,
        meter: &'a mut SelectMeter,
        fixed: Option<(Span, usize)>,
    ) -> (
        Option<Span>,
        impl FnMut(usize, &mut Work) -> (usize, usize) + 'a,
    ) {
        let carry = self.clipped_carry("inverse");
        let policy = carry
            .then(|| std::env::var("TL_SUCCINCT_FOLD_CREDIT").ok())
            .flatten();
        let bind = fixed
            .as_ref()
            .and_then(|_| std::env::var("TL_SUCCINCT_PREFIX_BIND").ok());
        self.back_policy(
            w,
            meter,
            carry,
            policy.as_deref().unwrap_or_default(),
            fixed,
            bind.as_deref().unwrap_or_default(),
        )
    }

    fn back_policy<'a>(
        &'a self,
        w: &mut Work,
        meter: &'a mut SelectMeter,
        carry: bool,
        policy: &str,
        fixed: Option<(Span, usize)>,
        bind: &str,
    ) -> (
        Option<Span>,
        impl FnMut(usize, &mut Work) -> (usize, usize) + 'a,
    ) {
        debug_assert!(self.layers.len() <= 32);
        let mut cursors = [Inverse::default(); 32];
        let extra = if carry && matches!(policy, "interior" | "both") {
            self.fold().map_or(0, |f| f.initial_local())
        } else {
            0
        };
        let initial =
            meter.fund_initial(&mut cursors[..self.layers.len()], self.lower().len(), extra);
        let mut relay =
            carry && initial && self.fold.is_some() && matches!(policy, "relay" | "both");
        w.buffered += cursors.len() as u64;
        let mapped = fixed.map(|(span, label)| {
            debug_assert!(!initial);
            if matches!(bind, "left" | "affine" | "both" | "guarded" | "reserve") {
                self.map_by(span, label, |d, bits, parent, bit| {
                    cursors[d].bind(bits, parent, bit, bind, w)
                })
            } else {
                self.map(span, label, w)
            }
        });
        (mapped, move |i, w| {
            let scalar = (!carry).then(|| self.inverse_start(i, w));
            let mut select = |d: usize, layer: &Bits, one: bool, rank: usize| {
                if relay {
                    debug_assert!(!one);
                    Inverse::relay(&mut cursors, d, rank);
                }
                cursors[d].step(layer, one, rank, meter, w)
            };
            let (mut key, mut i) = scalar.unwrap_or_else(|| self.inverse_by(i, &mut select));
            for (d, layer) in self.lower().iter().enumerate().rev() {
                let base = layer.n - layer.ones;
                let one = i >= base;
                let r = if one { i - base } else { i };
                i = select(d, layer, one, r);
                key |= (one as usize) << self.shift(d);
            }
            relay = false;
            (self.label(key), i)
        })
    }
}

#[cfg(test)]
mod tests;
