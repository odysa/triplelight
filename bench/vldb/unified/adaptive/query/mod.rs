//! Shared rank intervals and predicate routing for ordered visits,
//! prefix cardinality and direct compressed intersections.
mod aggregate;
mod reach;
pub(crate) use aggregate::Owners;
pub(crate) use reach::{Access, Registry, Residency, Stored};
mod scan;
mod tail;

use super::{
    packed::{lower, Axis},
    Part, Relation,
};
use crate::contract::Work;
use std::ops::Range;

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
