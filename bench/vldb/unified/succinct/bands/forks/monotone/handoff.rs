//! A sibling gives a lower bound on the number of edges that cannot
//! belong to this child. The remaining label interval gives a second
//! bound by set semantics. A census is allowed once per root-leaf path.
use super::{Frontier, Projection, Queue, Sink, Span, Work};
use std::sync::OnceLock;

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Mode {
    Off,
    Bound,
    Once,
}

impl Mode {
    pub(super) fn requested() -> Self {
        static MODE: OnceLock<Mode> = OnceLock::new();
        *MODE.get_or_init(
            || match std::env::var("TL_SUCCINCT_MONOTONE_SUBTREE").as_deref() {
                Ok("bound") => Self::Bound,
                Ok("once") => Self::Once,
                _ => Self::Off,
            },
        )
    }
}

#[derive(Clone, Copy)]
pub(super) struct Visit {
    pub depth: usize,
    pub base: u32,
    ceiling: usize,
    exact: bool,
    available: bool,
}

impl Visit {
    pub(super) fn root(edges: usize, mode: Mode) -> Self {
        Self {
            depth: 0,
            base: 0,
            ceiling: edges,
            exact: true,
            available: mode == Mode::Once,
        }
    }

    pub(super) fn child(self, base: u32, other: usize) -> Self {
        Self {
            depth: self.depth + 1,
            base,
            ceiling: self.ceiling - other,
            exact: self.exact && other == 0,
            available: self.available,
        }
    }
}

impl Projection<'_> {
    pub(super) fn fits(
        &self,
        visit: &mut Visit,
        rows: &Span,
        arena: &mut Frontier,
        w: &mut Work,
    ) -> bool {
        let plan = arena.plan;
        let fits = |n: usize| n + n / 2 <= plan.dense;
        if plan.mode == Mode::Off || self.tree.composed() || !fits(rows.len()) {
            return false;
        }
        let width = self.unit() << (self.tree.levels.len() - visit.depth);
        visit.ceiling = visit.ceiling.min(rows.len().saturating_mul(width));
        if !fits(visit.ceiling) && !visit.exact && visit.available {
            visit.available = false;
            let before = w.read_bytes;
            let mass = self.subtree_mass(visit.depth, rows.clone(), w);
            debug_assert!(mass <= visit.ceiling);
            visit.ceiling = mass;
            visit.exact = true;
            arena.stats.probes += 1;
            arena.stats.census_edges += mass as u64;
            arena.stats.census_reads += w.read_bytes - before;
        }
        fits(visit.ceiling)
    }

    pub(super) fn handoff(
        &self,
        visit: Visit,
        rows: Span,
        owners: Queue,
        arena: &mut Frontier,
        w: &mut Work,
        out: &mut Sink,
    ) -> bool {
        let count = owners.len();
        for (dst, owner) in arena.scratch[..count].iter_mut().zip(owners.values()) {
            *dst = owner;
        }
        w.buffered += count as u64;
        arena.release(owners);
        let (tags, tmp) = arena.scratch.split_at_mut(visit.ceiling);
        let before = w.sorted;
        let done = self.route(
            (visit.depth, visit.base),
            rows,
            tags,
            tmp,
            w,
            &mut |o, values, w| values.iter().all(|&owner| out(o, owner, w)),
        );
        arena.stats.batches += 1;
        // Each fork and each packet expansion appends the difference
        // between row counts. The sum telescopes to the edge mass.
        let processed = count as u64 + (w.sorted - before);
        debug_assert!(processed <= visit.ceiling as u64);
        debug_assert!(!done || !visit.exact || processed == visit.ceiling as u64);
        arena.stats.dense += processed;
        done
    }
}
