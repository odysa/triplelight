//! Ordered local slots can be certified by visiting the stored
//! posting permutation in forward order. The decoder has already
//! verified that its domain is a bijection and checked cycle shortcuts.
use super::super::Spans;
use super::{group, invalid, Column, Map};
use crate::contract::Work;
use std::io;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Validation {
    #[default]
    Original,
    Heads,
    Ready,
    Smaller,
}

#[derive(Debug, Default, PartialEq, Eq)]
pub struct Certificate {
    pub samples: Option<super::SampleAudit>,
    pub method: Validation,
    pub workspace: usize,
    pub owner_checks: usize,
    pub incidence_bytes: u64,
    #[cfg(feature = "footprint")]
    pub decode_bytes: u64,
    #[cfg(feature = "footprint")]
    pub check_bytes: u64,
}

enum Order {
    Single,
    Heads(Vec<u32>),
    Ready {
        available: Vec<u64>,
        starts: Vec<u64>,
        prior: Vec<u32>,
    },
}

impl Order {
    fn new(c: usize, h: usize, d: usize, method: Validation, record: &mut Certificate) -> Self {
        let words = c.div_ceil(64);
        let bits = if d < c { 20 * words } else { 8 * words };
        record.method = match method {
            Validation::Smaller if 4 * h < bits => Validation::Heads,
            Validation::Smaller => Validation::Ready,
            m => m,
        };
        if c == h {
            return Self::Single;
        }
        if record.method == Validation::Heads {
            record.workspace = 4 * h;
            return Self::Heads(Vec::with_capacity(h));
        }
        record.workspace = bits;
        let ranked = if d < c { words } else { 0 };
        Self::Ready {
            available: vec![0; words],
            starts: vec![0; ranked],
            prior: vec![0; ranked],
        }
    }
    fn head(&mut self, begin: usize) {
        match self {
            Self::Single => {}
            Self::Heads(next) => next.push(begin as u32),
            Self::Ready { available, .. } => available[begin / 64] |= 1 << (begin % 64),
        }
    }
    fn seal(&mut self) {
        if let Self::Ready {
            available,
            starts,
            prior,
        } = self
        {
            if starts.is_empty() {
                return;
            }
            starts.copy_from_slice(available);
            let mut count = 0;
            for (n, mask) in prior.iter_mut().zip(starts) {
                *n = count;
                count += mask.count_ones();
            }
        }
    }

    // When a label has only one posting its owner interval cannot
    // overlap another interval of that label. Only slot order matters.
    fn take(
        &mut self,
        i: usize,
        c: usize,
        offsets: &Column,
        repeated: bool,
        w: &mut Work,
    ) -> io::Result<usize> {
        match self {
            Self::Single => Ok(i),
            Self::Heads(next) => {
                let h = group(offsets, c, i, w);
                if next[h] as usize != i {
                    return Err(invalid());
                }
                next[h] += 1;
                Ok(h)
            }
            Self::Ready {
                available,
                starts,
                prior,
            } => {
                let word = i / 64;
                let b = i % 64;
                if available[word] & (1 << b) == 0 {
                    return Err(invalid());
                }
                if i + 1 < c {
                    available[(i + 1) / 64] |= 1 << ((i + 1) % 64);
                }
                if !repeated {
                    return Ok(0);
                }
                let k = (starts[word] << (63 - b)).count_ones();
                Ok((prior[word] + k - 1) as usize)
            }
        }
    }
}

impl Map {
    pub(in super::super) fn certify(
        &self,
        method: Validation,
        owners: &Column,
        labels: &Column,
        ranges: &Spans,
        expected: u64,
    ) -> io::Result<Certificate> {
        let (c, h, d) = (self.len(), owners.len() - 1, labels.len() - 1);
        let mut out = Certificate::default();
        let mut order = Order::new(c, h, d, method, &mut out);
        let mut work = Work::default();
        let mut local = 0;
        let mut total = 0u64;
        for head in 0..h {
            order.head(local);
            let end = owners.at(head + 1, &mut work) as usize;
            let owners = ranges.span(head, &mut work).len() as u64;
            let area = owners
                .checked_mul((end - local) as u64)
                .ok_or_else(invalid)?;
            total = total.checked_add(area).ok_or_else(invalid)?;
            local = end;
        }
        if total != expected {
            return Err(invalid());
        }
        order.seal();
        let mut at = 0;
        for t in 0..d {
            let stop = labels.at(t + 1, &mut work) as usize;
            let repeated = stop - at > 1;
            let mut prior_end = 0;
            while at < stop {
                let i = self.direct.get(at, &mut work) as usize;
                let head = order.take(i, c, owners, repeated, &mut work)?;
                if repeated {
                    out.owner_checks += 1;
                    let span = ranges.span(head, &mut work);
                    if span.start < prior_end {
                        return Err(invalid());
                    }
                    prior_end = span.end;
                }
                at += 1;
            }
        }
        out.incidence_bytes = work.read_bytes;
        Ok(out)
    }
}

#[cfg(test)]
mod tests;
