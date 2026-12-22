//! Shared rank intervals and predicate routing for ordered visits,
//! prefix cardinality and direct compressed intersections.
mod aggregate;
#[cfg(test)]
mod fixture;
mod reach;
pub(crate) use aggregate::Owners;
pub(crate) use reach::{Access, Delivery, Exchange, Registry, Residency, Stored, Totals};
mod scan;
pub(crate) use scan::{OrderedRequest, Sweep, SweepBill, SweepPlan};
mod tail;

use super::{
    image::{guard, Input},
    packed::{lower, Axis},
    Part, Relation,
};
use crate::contract::Work;
use std::{io, ops::Range};

#[derive(Clone, Copy, Default)]
struct RangeIds {
    lo: u64,
    hi: Option<u64>,
}

impl RangeIds {
    fn ranks(self, axis: &Axis, work: &mut Work) -> Range<usize> {
        let lo = if self.lo == 0 {
            0
        } else {
            axis.lower(self.lo, work)
        };
        let hi = self.hi.map_or(axis.len(), |v| axis.lower(v, work));
        lo..hi.max(lo)
    }
}

/// Paged files use a single part per predicate. Both kinds of
/// direct requests must validate ignored parts, adjacent keys,
/// framing and totals before publishing any result.
fn read_parts(
    image: &[u8],
    work: &mut Work,
    mut consume: impl FnMut(&mut Input, u64, usize, &mut Work) -> io::Result<()>,
) -> io::Result<()> {
    let (mut src, fragmented, routed) = Input::new(image)?;
    guard(!fragmented && !routed)?;
    let size = src.u32()?;
    let total = src.u64()?;
    guard(size as u64 <= total && size <= image.len() / 12)?;
    let mut prior = None;
    let mut seen = 0;
    for _ in 0..size {
        let predicate = src.u64()?;
        let n = src.u32()?;
        work.read_bytes += 12;
        guard(prior.is_none_or(|p| p < predicate))?;
        prior = Some(predicate);
        seen += n as u64;
        consume(&mut src, predicate, n, work)?;
    }
    guard(seen == total)?;
    src.finish()
}

impl Relation {
    fn predicate_range(&self, range: RangeIds, work: &mut Work) -> Range<usize> {
        let mut at = |key| {
            lower(0, self.parts.len(), |i| {
                work.read_bytes += 8;
                self.parts[i].predicate < key
            })
        };
        let start = if range.lo == 0 { 0 } else { at(range.lo) };
        let end = range.hi.map_or(self.parts.len(), &mut at);
        start..end.max(start)
    }

    fn matching(&self, p: u64, source: Option<u64>, work: &mut Work) -> &[Part] {
        let first = lower(0, self.parts.len(), |i| {
            work.read_bytes += 8;
            self.parts[i].predicate < p
        });
        let Some(part) = self.parts.get(first) else {
            return &[];
        };
        work.read_bytes += 8;
        if part.predicate != p {
            return &[];
        }
        if !self.fragmented {
            return &self.parts[first..first + 1];
        }
        let stop = lower(first + 1, self.parts.len(), |i| {
            work.read_bytes += 8;
            self.parts[i].predicate == p
        });
        let parts = &self.parts[first..stop];
        if let Some(s) = source {
            Self::at_subject(parts, s, work)
        } else {
            parts
        }
    }

    fn at_subject<'a>(parts: &'a [Part], s: u64, work: &mut Work) -> &'a [Part] {
        if parts.len() < 2 {
            return parts;
        }
        let lo = lower(0, parts.len(), |i| {
            let axis = &parts[i].axes[0];
            work.read_bytes += 4;
            axis.id(axis.len() - 1, work) < s
        });
        let hi = lower(lo, parts.len(), |i| parts[i].axes[0].id(0, work) <= s);
        &parts[lo..hi]
    }
}
