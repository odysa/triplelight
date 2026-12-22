//! Consume a strictly ascending SPO source in bounded windows. Each
//! window contributes disjoint source-ordered predicate fragments.
//! Only the compressed output survives a window. No scratch is used.
mod direct;
pub(crate) use direct::{BuildBill, SortPlan};
mod projection;
use super::{Part, Policy, Relation};
use crate::contract::{Triple, Work};
pub(super) use projection::coordinates;
pub(crate) use projection::Projection;
use std::{collections::BTreeMap, fs::File, io};

impl Relation {
    /// Input errors, descending rows and duplicates are rejected. The
    /// memory limit is in source rows, independent of the compressed
    /// output. The shared benchmark's optional scratch file is untouched.
    pub fn streamed<'a>(
        input: impl IntoIterator<Item = io::Result<Triple>>,
        _scratch: impl Into<Option<&'a mut File>>,
        cap: usize,
        policy: Policy,
        demand: impl Fn(u64, bool, u64) -> u16,
    ) -> io::Result<Self> {
        if cap == 0 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "zero input row limit",
            ));
        }
        let cap = cap.min(u32::MAX as usize);
        let mut source = input.into_iter().fuse();
        let mut last = None;
        let mut count = 0u64;
        let mut parts = Vec::new();
        loop {
            let mut window = BTreeMap::<u64, Vec<[u64; 2]>>::new();
            for triple in source.by_ref().take(cap) {
                let row = triple?;
                if last.is_some_and(|prior| prior >= row) {
                    return Err(io::Error::new(
                        io::ErrorKind::InvalidData,
                        "expected strictly increasing SPO",
                    ));
                }
                let [s, p, o] = row;
                window.entry(p).or_default().push([s, o]);
                last = Some(row);
                count = count
                    .checked_add(1)
                    .ok_or_else(|| io::Error::other("triple count overflow"))?;
            }
            if window.is_empty() {
                break;
            }
            if window.len() > u32::MAX as usize - parts.len() {
                return Err(io::Error::other("too many predicate fragments"));
            }
            for (p, edges) in window {
                parts.push(Part::build(p, edges, policy, &demand));
            }
        }
        // When two windows start with the same (p,s), every one but
        // possibly the last contains that subject alone. Their first
        // objects break ties. No global edge permutation is sorted.
        if count > cap as u64 {
            parts.sort_unstable_by_key(Part::source_key);
        }
        let fragmented = parts
            .windows(2)
            .any(|ab| ab[0].predicate == ab[1].predicate);
        let routes = (fragmented && policy.route_fragments)
            .then(|| super::routing::Routes::build(&parts, policy.prices, &demand));
        Ok(Self {
            routes,
            parts,
            count,
            fragmented,
        })
    }
}

impl Part {
    fn source_key(&self) -> (u64, u64, bool, u64) {
        (
            self.predicate,
            self.axes[0].header().base(),
            self.axes[0].len() > 1,
            self.axes[1].header().base(),
        )
    }

    fn object_edge(&self, last: bool, work: &mut Work) -> Option<u64> {
        let source = if last { self.axes[0].len() - 1 } else { 0 };
        let terms = &self.axes[1];
        if self.axes[0].len() == 1 {
            return Some(terms.id(if last { terms.len() - 1 } else { 0 }, work));
        }
        let mut stripe = self.grid.stripe(0, source, 0..terms.len(), work);
        let mut rank = stripe.next(work)?;
        if last {
            while let Some(i) = stripe.next(work) {
                rank = i;
            }
        }
        Some(terms.id(rank, work))
    }

    pub(super) fn strictly_precedes(&self, next: &Self) -> bool {
        let mut work = Work::default();
        let end = self.axes[0].id(self.axes[0].len() - 1, &mut work);
        let start = next.axes[0].header().base();
        if end != start {
            return end < start;
        }
        self.object_edge(true, &mut work)
            .zip(next.object_edge(false, &mut work))
            .is_some_and(|(left, right)| left < right)
    }
}
