//! Positive reachability between weighted endpoints for one predicate.
//! Build a query-local graph from interval tokens, preserving role changes
//! only where the corresponding object and subject IDs really are equal.
mod dag;
mod dual;
use super::{partition, run, Relation};
use crate::contract::Work;
pub mod ordered;
mod projection;
use dag::admit;
pub use dag::Failure;
pub use projection::Reach;
use projection::{Predicate, Receivers};

pub const DEFAULT_BUDGET: usize = 256 << 20;

impl Relation {
    /// COUNT over the Cartesian product of two independent weighted lists,
    /// filtered by p+. Duplicates add weight. Refuse on overflow or budget.
    pub fn reach_count(
        &self,
        p: u64,
        sources: &[(u64, u64)],
        targets: &[(u64, u64)],
        w: &mut Work,
    ) -> Option<Reach> {
        self.reach_bounded(p, sources, targets, DEFAULT_BUDGET, w)
            .ok()
    }

    pub fn reach_bounded(
        &self,
        p: u64,
        sources: &[(u64, u64)],
        targets: &[(u64, u64)],
        limit: usize,
        w: &mut Work,
    ) -> Result<Reach, Failure> {
        if !sources.iter().any(|&(_, v)| v > 0) || !targets.iter().any(|&(_, v)| v > 0) {
            return Ok(Reach::default());
        }
        let start = partition(0..self.p.len(), |t| self.p.get(t, w) < p);
        let end = partition(start..self.p.len(), |t| self.p.get(t, w) == p);
        if start == end
            || !targets
                .iter()
                .any(|&(o, v)| v > 0 && self.terminal([p, o], w).is_some())
            || !sources
                .iter()
                .any(|&(s, v)| v > 0 && self.subject(s, w).is_some())
        {
            return Ok(Reach::default());
        }
        if !self.receivers.implicit() {
            let mut tokens = 0;
            self.receivers.intersecting(start..end, w, |g, _, w| {
                tokens += run(&self.by_label, g, w).len();
            });
            let mut tiles = dual::Tiles::new(tokens, limit)?;
            self.receivers.intersecting(start..end, w, |g, span, w| {
                let heads =
                    run(&self.by_label, g, w).map(|i| self.mapping.owner(i, &self.by_subject, w));
                tiles.push(span, heads);
            });
            let mut graph = tiles.finish(
                |h, w| self.ranges.span(h, w),
                |i, w| self.subjects.at(i, w),
                |i, w| self.o.get(i, w),
                w,
            )?;
            for &(s, weight) in sources {
                if let Some(rank) = self.subject(s, w) {
                    graph.source(rank, weight);
                }
            }
            for &(o, weight) in targets {
                if let Some(rank) = self.terminal([p, o], w) {
                    graph.target(rank, weight);
                }
            }
            return graph.solve(w);
        }
        let tokens = (self.by_label.at(end, w) - self.by_label.at(start, w)) as usize;
        // Covers posting IDs, a sorted owner copy, spans, boundaries,
        // object offsets and weights, bridges and the sorted target copy.
        let dual = self.stride().is_some();
        let extra = if dual {
            16 * (self.layout.lanes() - 1) as u128 * (end - start) as u128
                + 24 * sources.len() as u128
        } else {
            0
        };
        let capture = admit(
            48 * tokens as u128
                + 64 * (end - start) as u128
                + 16 * targets.len() as u128
                + 256
                + extra,
            limit,
        )?;

        let mut wanted = targets.to_vec();
        wanted.sort_unstable();
        let mut wanted = wanted.into_iter().peekable();
        w.sorted += targets.len() as u64;
        w.buffered += (targets.len() + tokens) as u64;
        let mut streams = Receivers::new(end - start, tokens, self.layout.lanes());
        for t in start..end {
            let object = self.o.get(t, w);
            let mut weight = 0u128;
            while wanted.peek().is_some_and(|&(id, _)| id <= object) {
                let (id, value) = wanted.next().unwrap();
                if id == object {
                    weight += u128::from(value);
                }
            }
            let rank = self.subject(object, w);
            let heads =
                run(&self.by_label, t, w).map(|slot| self.mapping.owner(slot, &self.by_subject, w));
            let views = rank.into_iter().flat_map(|r| {
                self.layout
                    .views(self.subjects.len(), r)
                    .into_iter()
                    .flatten()
            });
            streams.push(weight, views, heads);
        }
        let plane = Predicate::capture(streams, |h, w| self.ranges.span(h, w), w);
        plane.count(
            sources,
            |id, w| {
                self.subject(id, w)
                    .map_or([None; 3], |r| self.layout.views(self.subjects.len(), r))
            },
            dual,
            tokens,
            capture,
            limit,
            w,
        )
    }
}
