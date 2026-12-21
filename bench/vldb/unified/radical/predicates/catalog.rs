//! Sorted distinct predicate keys and strict start cuts. A page
//! spanning several runs stores its first ordinal and a mixed bit.
use super::{invalid, page_limit, partition, Body, Column, Image, PredicateMode, BLOCK};
use crate::{contract::Work, radical::packed::Writer};
use std::{io, ops::Range};

pub(in super::super) struct Catalog {
    keys: Column,
    cuts: Column,
    pages: Option<Column>,
    labels: usize,
}

fn pages(
    cuts: &Column,
    n: usize,
    mut emit: impl FnMut(usize, u64) -> io::Result<()>,
) -> io::Result<()> {
    let mut w = Work::default();
    let mut q = 0;
    for block in 0..n.div_ceil(BLOCK) {
        let start = block * BLOCK;
        while cuts.at(q + 1, &mut w) <= start as u64 {
            q += 1;
        }
        let end = start.saturating_add(BLOCK).min(n);
        let mixed = cuts.at(q + 1, &mut w) < end as u64;
        emit(block, 2 * q as u64 + u64::from(mixed))?;
    }
    Ok(())
}

/// Strict increase of original values is equivalent to monotonicity
/// after removing the compulsory unit gap. Also reject u64 wraparound.
fn checked_last(c: &Column, w: &mut Work) -> io::Result<u64> {
    if c.len() == 0 {
        return c.canonical(0, 0).then_some(0).ok_or_else(invalid);
    }
    let first = c.get(0, w);
    let end = c.get(c.len() - 1, w);
    if !c.canonical(first, end) {
        return Err(invalid());
    }
    if first != end {
        let mut prev = first;
        for i in 1..c.len() {
            let x = c.get(i, w);
            if x < prev {
                return Err(invalid());
            }
            prev = x;
        }
    }
    end.checked_add((c.len() - 1) as u64).ok_or_else(invalid)
}

impl Catalog {
    pub fn new(
        runs: impl Iterator<Item = (u64, usize)>,
        [lo, hi]: [u64; 2],
        n: usize,
        k: usize,
        sampled: bool,
    ) -> io::Result<Self> {
        let ceiling = hi - k.saturating_sub(1) as u64;
        let mut keys = Writer::new(lo, ceiling);
        let mut cuts = Writer::new(0, (n - k) as u64);
        keys.try_reserve_exact(k)?;
        cuts.try_reserve_exact(k + 1)?;
        let mut previous = None;
        for (i, (p, t)) in runs.enumerate() {
            if t >= n
                || (i == 0 && t != 0)
                || previous.is_some_and(|(q, u)| q >= p || u >= t)
                || p - i as u64 > ceiling
                || t - i > n - k
            {
                return Err(invalid());
            }
            keys.push(p - i as u64);
            cuts.push((t - i) as u64);
            previous = Some((p, t));
        }
        cuts.push((n - k) as u64);
        let cuts = cuts.finish();
        let index = if sampled {
            let mut out = Writer::new(0, page_limit(k)?);
            out.try_reserve_exact(n.div_ceil(BLOCK))?;
            pages(&cuts, n, |_, x| {
                out.push(x);
                Ok(())
            })?;
            Some(out.finish())
        } else {
            None
        };
        Ok(Self {
            keys: keys.finish(),
            cuts,
            pages: index,
            labels: n,
        })
    }

    pub fn read(input: &mut Image<'_>, total: u64, sampled: bool) -> io::Result<Self> {
        let mut w = Work::default();
        let keys = input.column()?;
        let cuts = input.column()?;
        let k = keys.len();
        if k as u64 > total || k.checked_add(1) != Some(cuts.len()) || cuts.get(0, &mut w) != 0 {
            return Err(invalid());
        }
        checked_last(&keys, &mut w)?;
        let count = checked_last(&cuts, &mut w)?;
        let n = usize::try_from(count).map_err(|_| invalid())?;
        if count > total || (k == 0) != (n == 0) {
            return Err(invalid());
        }
        let index = if sampled {
            let index = input.column()?;
            if index.len() != n.div_ceil(BLOCK) || !index.canonical(0, page_limit(k)?) {
                return Err(invalid());
            }
            pages(&cuts, n, |i, x| {
                if index.get(i, &mut w) == x {
                    Ok(())
                } else {
                    Err(invalid())
                }
            })?;
            Some(index)
        } else {
            None
        };
        Ok(Self {
            keys,
            cuts,
            pages: index,
            labels: n,
        })
    }
    pub fn register<'a>(&'a self, body: &mut Body<'a>) {
        body.payload([&self.keys, &self.cuts]);
        if let Some(sample) = &self.pages {
            body.navigation([sample]);
        }
    }
    pub fn mode(&self) -> PredicateMode {
        if self.pages.is_some() {
            PredicateMode::Sampled
        } else {
            PredicateMode::Cuts
        }
    }
    pub fn len(&self) -> usize {
        self.labels
    }

    fn rank(&self, t: usize, w: &mut Work) -> usize {
        let k = self.keys.len();
        if k == self.labels {
            return t;
        }
        let interval = if let Some(pages) = &self.pages {
            let b = t / BLOCK;
            let code = pages.get(b, w);
            let q = (code >> 1) as usize;
            if code & 1 == 0 {
                return q;
            }
            let end = if b + 1 < pages.len() {
                1 + (pages.get(b + 1, w) >> 1) as usize
            } else {
                k
            };
            q + 1..end
        } else {
            1..k
        };
        partition(interval, |i| self.cuts.at(i, w) <= t as u64) - 1
    }

    pub fn get(&self, t: usize, w: &mut Work) -> u64 {
        self.keys.at(self.rank(t, w), w)
    }

    pub fn range(&self, p: u64, w: &mut Work) -> Range<usize> {
        let k = partition(0..self.keys.len(), |i| self.keys.at(i, w) < p);
        let begin = self.cuts.at(k, w) as usize;
        if k < self.keys.len() && self.keys.at(k, w) == p {
            begin..self.cuts.at(k + 1, w) as usize
        } else {
            begin..begin
        }
    }
}
