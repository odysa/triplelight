//! Predicate lookup by run ordinal in the lexicographic (P,O) column.
//! Object offsets and all edge incidences remain in place.
mod catalog;
use super::{
    packed::{invalid, Body, Column, Image, HEADER},
    partition,
};
use crate::contract::Work;
use catalog::Catalog;
use std::{io, ops::Range};
const BLOCK: usize = 512;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub enum PredicateMode {
    #[default]
    Flat,
    Cuts,
    Sampled,
    /// Use a sampled catalog on strict savings. On all-distinct
    /// predicates consider direct indexing without sampling instead.
    Guarded,
}
impl PredicateMode {
    fn parse(marker: u8) -> io::Result<Self> {
        match marker {
            b'A' => Ok(Self::Flat),
            b'B' => Ok(Self::Cuts),
            b'C' => Ok(Self::Sampled),
            _ => Err(invalid()),
        }
    }
    pub(super) fn marker(self) -> u8 {
        match self {
            Self::Flat => b'A',
            Self::Cuts => b'B',
            Self::Sampled => b'C',
            Self::Guarded => unreachable!("serializer needs an actual layout"),
        }
    }
    /// Envelope over 1..=n rows, at most k predicates and arbitrary u64
    /// IDs. Includes the empty case. The run directory need not survive
    /// in memory when Flat is selected.
    pub(super) fn envelope(self, n: usize, k: usize) -> u64 {
        debug_assert!(k <= n && n <= u32::MAX as usize);
        let [flat, cuts, sampled] = prices(n, k, u64::MAX, u64::MAX, n as u64)
            .expect("u32 upper bounds fit")
            .map(|x| x as u64);
        match self {
            Self::Flat => flat,
            Self::Cuts => cuts,
            Self::Sampled => sampled,
            Self::Guarded => sampled.min(flat),
        }
    }

    /// Physical layout and exact serialized bytes of its columns.
    /// n = PO labels, k = distinct P, y = max(P) - min(P).
    pub fn quote(self, n: usize, k: usize, y: u64) -> io::Result<(Self, u64)> {
        if k > n || (k == 0) != (n == 0) || (k <= 1 && y != 0) || y < k.saturating_sub(1) as u64 {
            return Err(invalid());
        }
        let [flat, runs, pages] = prices(n, k, y, y - k.saturating_sub(1) as u64, (n - k) as u64)?;
        let mode = match self {
            Self::Guarded if k == n && runs < flat => Self::Cuts,
            Self::Guarded if pages < flat => Self::Sampled,
            Self::Guarded => Self::Flat,
            x => x,
        };
        let charge = match mode {
            Self::Flat => flat,
            Self::Cuts => runs,
            Self::Sampled => pages,
            Self::Guarded => unreachable!(),
        };
        Ok((mode, charge.try_into().map_err(|_| invalid())?))
    }
}

// One source of truth for the serialized layout. Exact quotes use
// measured extents. Upper envelopes deliberately decouple the number
// of runs from the largest possible gap in the boundary sequence.
fn prices(n: usize, k: usize, plain: u64, keys: u64, cuts: u64) -> io::Result<[u128; 3]> {
    let bytes = |count: usize, extent: u64| {
        let width = u64::BITS - extent.leading_zeros();
        u128::from(HEADER) + 8 * ((count as u128) * u128::from(width)).div_ceil(64)
    };
    let table = bytes(k, keys) + bytes(k.checked_add(1).ok_or_else(invalid)?, cuts);
    let pages = bytes(n.div_ceil(BLOCK), page_limit(k)?);
    Ok([bytes(n, plain), table, table + pages])
}

fn page_limit(k: usize) -> io::Result<u64> {
    (k as u64)
        .checked_mul(2)
        .map(|x| x.saturating_sub(1))
        .ok_or_else(invalid)
}

// Validate before allocating or consulting the byte guard. One scan
// suffices for the count, both extrema and a strict positive partition.
fn run_shape(runs: impl Iterator<Item = (u64, usize)>, n: usize) -> io::Result<(usize, [u64; 2])> {
    let mut count = 0;
    let mut low = 0;
    let mut previous = None;
    for (p, t) in runs {
        if t >= n || (count == 0 && t != 0) || previous.is_some_and(|(q, u)| q >= p || u >= t) {
            return Err(invalid());
        }
        if count == 0 {
            low = p;
        }
        count += 1;
        previous = Some((p, t));
    }
    if (n == 0) != (count == 0) {
        return Err(invalid());
    }
    Ok((count, [low, previous.map_or(0, |x| x.0)]))
}

pub(super) enum Predicates {
    Flat(Column),
    Runs(Box<Catalog>),
}
impl From<Column> for Predicates {
    fn from(keys: Column) -> Self {
        Self::Flat(keys)
    }
}
impl Predicates {
    pub fn build(input: &[u64], mode: PredicateMode) -> Self {
        if mode != PredicateMode::Flat {
            let runs = input
                .iter()
                .enumerate()
                .filter_map(|(i, &p)| (i == 0 || p != input[i - 1]).then_some((p, i)));
            if let Some(r) = Self::catalog(runs, input.len(), mode).expect("sorted PO labels") {
                return r;
            }
        }
        Self::Flat(Column::new(input))
    }
    /// A flat selection leaves the caller's existing writer intact.
    pub fn catalog(
        runs: impl Iterator<Item = (u64, usize)> + Clone,
        n: usize,
        mode: PredicateMode,
    ) -> io::Result<Option<Self>> {
        if mode == PredicateMode::Flat {
            return Ok(None);
        }
        let (k, [lo, hi]) = run_shape(runs.clone(), n)?;
        let (physical, _) = mode.quote(n, k, hi.checked_sub(lo).ok_or_else(invalid)?)?;
        if physical == PredicateMode::Flat {
            return Ok(None);
        }
        let r = Catalog::new(runs, [lo, hi], n, k, physical == PredicateMode::Sampled)?;
        Ok(Some(Self::Runs(Box::new(r))))
    }
    pub fn read(input: &mut Image<'_>, marker: u8, total: u64) -> io::Result<Self> {
        let mode = PredicateMode::parse(marker)?;
        if mode == PredicateMode::Flat {
            return Ok(Self::Flat(input.column()?));
        }
        Ok(Self::Runs(Box::new(Catalog::read(
            input,
            total,
            mode == PredicateMode::Sampled,
        )?)))
    }
    pub fn register<'a>(&'a self, body: &mut Body<'a>) {
        match self {
            Self::Flat(c) => body.payload([c]),
            Self::Runs(r) => r.register(body),
        }
    }
    pub fn mode(&self) -> PredicateMode {
        match self {
            Self::Flat(_) => PredicateMode::Flat,
            Self::Runs(r) => r.mode(),
        }
    }
    pub fn len(&self) -> usize {
        match self {
            Self::Flat(c) => c.len(),
            Self::Runs(r) => r.len(),
        }
    }
    pub fn get(&self, t: usize, w: &mut Work) -> u64 {
        match self {
            Self::Flat(c) => c.get(t, w),
            Self::Runs(r) => r.get(t, w),
        }
    }
    pub fn range(&self, p: u64, w: &mut Work) -> Range<usize> {
        match self {
            Self::Runs(r) => r.range(p, w),
            Self::Flat(c) => {
                let start = partition(0..c.len(), |i| c.get(i, w) < p);
                let end = partition(start..c.len(), |i| c.get(i, w) == p);
                start..end
            }
        }
    }
}

#[cfg(test)]
mod tests;
