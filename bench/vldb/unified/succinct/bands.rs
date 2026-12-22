//! A chain of stable transpositions. Each input row is a sorted, distinct
//! sequence of digits at this level. Its repeated high prefixes contract
//! into single digits. The corresponding suffix rows are stored in the
//! stable terminal order of those digits, not their source order.
mod credit;
pub(super) use credit::{Purchase, WindowMode};
mod excess;
mod forks;
pub(super) use forks::{Monotone, MonotoneWork, Pull};
mod isolate;
pub(super) use isolate::Mode as Moved;
mod object;
mod paired;
pub(super) use object::Orientation;
mod plan;
use excess::Excess;
mod query;
mod route;
mod terminal;
pub(super) use terminal::Terminal;
#[cfg(test)]
mod tests;

use super::bits::{width, Bits, Code, Matrix};
use super::image::{malformed, Decoder, Encoder};
use crate::contract::Work;
use std::io;

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum StreamKind {
    Singleton,
    Composed,
    Flat,
    Projected,
    Clipped,
}

enum Head {
    Clipped(Box<terminal::Tail>),
    Rows,
    Detached(Box<isolate::Detached>),
    Objects(usize),
    Paired(Box<paired::Paired>),
    Forks(Box<forks::Tree>),
}

pub(super) struct Bands {
    starts: Bits,
    labels: Matrix,
    head: Head,
    shift: usize,
    child: Option<Box<Bands>>,
    excess: Option<Box<Excess>>,
    navigation: route::Navigation,
}

fn reverse(x: usize, bits: usize) -> usize {
    x.reverse_bits() >> (usize::BITS as usize - bits)
}

fn offsets(mut counts: Vec<usize>) -> Vec<usize> {
    let mut start = 0;
    for c in &mut counts {
        let n = *c;
        *c = start;
        start += n;
    }
    counts
}

fn head(mask: u64) -> usize {
    if mask == 0 {
        0
    } else {
        (63 - mask.leading_zeros()) as usize
    }
}

impl Bands {
    pub(super) fn quote(sizes: &[usize]) -> (u128, u64) {
        plan::quote(sizes, false)
    }

    pub(super) fn build<C: Code>(
        input: Vec<C>,
        positions: Vec<usize>,
        alphabet: usize,
        policy: &str,
    ) -> Self {
        let n = input.len();
        let starts = Bits::starts(n, positions.into_iter());
        let bits = width(alphabet);
        let cuts = plan::choose(&input, &starts, bits, policy);
        Self::assemble(input, starts, bits, cuts, true)
    }

    fn assemble<C: Code>(
        mut input: Vec<C>,
        starts: Bits,
        bits: usize,
        cuts: u64,
        root: bool,
    ) -> Self {
        let shift = head(cuts);
        let width = bits - shift;
        if shift == 0 {
            return Self {
                starts,
                labels: C::finish(input, 1 << width, false),
                shift,
                child: None,
                excess: None,
                head: Head::Rows,
                navigation: Default::default(),
            };
        }
        // The MSD wavelet matrix finishes in reversed-digit order, stable
        // within a digit. Count edge mass in that order before scattering.
        let bucket = |x: usize| reverse(x, width);
        let mut counts = vec![0usize; 1 << width];
        for &x in &input {
            counts[bucket(x.value() >> shift)] += 1;
        }
        let mut cursor = offsets(counts);
        let n = input.len();
        let mut suffix = vec![C::default(); n];
        let mut packets = vec![0u64; n.div_ceil(64)];
        let mut children = vec![0u64; n.div_ceil(64)];
        let mut written = 0;
        let mut previous = usize::MAX;
        for i in 0..n {
            let value = input[i].value();
            let digit = value >> shift;
            let dest = &mut cursor[bucket(digit)];
            let first = starts.test(i, &mut Work::default());
            if first || digit != previous {
                if first {
                    packets[written / 64] |= 1 << (written % 64);
                }
                children[*dest / 64] |= 1 << (*dest % 64);
                input[written] = C::ordinal(digit);
                previous = digit;
                written += 1;
            }
            suffix[*dest] = C::ordinal(value & ((1 << shift) - 1));
            *dest += 1;
        }
        drop(cursor);
        input.truncate(written);
        packets.truncate(written.div_ceil(64));
        packets.shrink_to_fit();
        let starts_top = Bits::from_words(written, packets);
        let excess = if root {
            Excess::build(&starts, &starts_top)
        } else {
            None
        };
        drop(starts);
        let labels = C::finish(input, 1 << width, false);
        let child = Self::assemble(
            suffix,
            Bits::from_words(n, children),
            shift,
            cuts ^ (1 << shift),
            false,
        );
        Self {
            starts: starts_top,
            labels,
            shift,
            child: Some(Box::new(child)),
            excess,
            head: Head::Rows,
            navigation: Default::default(),
        }
    }

    pub(super) fn starts(&self) -> &Bits {
        &self.starts
    }

    pub(super) fn rows_first(&self) -> bool {
        matches!(self.head, Head::Rows)
    }

    pub(super) fn flat(&self) -> Option<&Matrix> {
        (self.child.is_none() && self.rows_first()).then_some(&self.labels)
    }

    pub(super) fn edges(&self) -> usize {
        if let Some(split) = self.detached() {
            return split.edges();
        }

        if let Some(tree) = self.tree() {
            return tree.edges();
        }
        self.child
            .as_ref()
            .map_or_else(|| self.starts.len(), |next| next.edges())
    }

    pub(super) fn cuts(&self) -> u64 {
        self.child
            .as_ref()
            .map_or(0, |next| next.cuts() | (1 << self.shift))
    }

    /// A child has exactly one group per parent digit. Reading its
    /// delimiter first reveals the length of the parent without a header.
    pub(super) fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        if let Some(tail) = self.clip() {
            return tail.encode(out);
        }
        if let Some(split) = self.detached() {
            return split.encode(out);
        }
        if self.is_forked() {
            return self.encode_tree(out);
        }
        if self.is_paired() {
            return self.encode_pair(out);
        }
        if let Some(next) = &self.child {
            next.encode(out)?;
        }
        self.starts.encode(out)?;
        self.labels.encode(out)?;
        if let Some(excess) = &self.excess {
            excess.encode(out)?;
        }
        Ok(())
    }

    pub(super) fn decode(
        input: &mut Decoder,
        n: usize,
        groups: usize,
        alphabet: usize,
        cuts: u64,
    ) -> io::Result<Self> {
        let bits = width(alphabet);
        if !plan::valid(bits, cuts) {
            return Err(malformed());
        }
        let mut result = Self::read(input, n, bits, cuts)?;
        if !result.starts.valid_starts(groups) {
            return Err(malformed());
        }
        result.excess = Excess::decode(input, groups, n - result.starts.len())?;
        Ok(result)
    }

    fn read(input: &mut Decoder, n: usize, bits: usize, cuts: u64) -> io::Result<Self> {
        let shift = head(cuts);
        let child = if shift == 0 {
            None
        } else {
            Some(Box::new(Self::read(input, n, shift, cuts ^ (1 << shift))?))
        };
        let m = child.as_ref().map_or(n, |next| next.starts.ones());
        let starts = Bits::decode(input, m)?;
        if n > 0 && (m == 0 || !starts.valid_starts(starts.ones())) {
            return Err(malformed());
        }
        let labels = Matrix::decode(input, m, 1 << (bits - shift), false)?;
        Ok(Self {
            starts,
            labels,
            shift,
            child,
            excess: None,
            head: Head::Rows,
            navigation: Default::default(),
        })
    }

    /// Translate the child columns back to parent order with the same
    /// stable scatter as construction. No per-occurrence select is needed.
    pub(super) fn unpack(&self, bits: usize, w: &mut Work) -> (Vec<u32>, Vec<u32>) {
        let Some(next) = &self.child else {
            return (
                self.labels.unpack(self.starts.len(), w),
                self.starts.cuts(w),
            );
        };
        let (values, delimiters) = next.unpack(self.shift, w);
        let digits = self.labels.unpack(self.starts.len(), w);
        let width = bits - self.shift;
        let bucket = |x: u32| reverse(x as usize, width);
        let mut freq = vec![0usize; 1 << width];
        for &a in &digits {
            freq[bucket(a)] += 1;
        }
        w.buffered += freq.len() as u64;
        let mut cursor = offsets(freq);
        let mut cuts = self.starts.cuts(w);
        let mut out = Vec::with_capacity(values.len());
        let mut group = 0;
        for (i, &a) in digits.iter().enumerate() {
            if i == cuts[group] as usize {
                cuts[group] = out.len() as u32;
                group += 1;
            }
            let pos = &mut cursor[bucket(a)];
            let lo = delimiters[*pos] as usize;
            let hi = delimiters[*pos + 1] as usize;
            *pos += 1;
            out.extend(values[lo..hi].iter().map(|v| (a << self.shift) | v));
        }
        cuts[group] = out.len() as u32;
        w.buffered += out.len() as u64;
        (out, cuts)
    }
}
