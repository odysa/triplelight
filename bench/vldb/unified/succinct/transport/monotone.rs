//! One disjoint frontier for an OPS scan or a single predicate's
//! POS interval. The envelope charges both owner construction and the
//! peak live owner, compressed siblings and optional dense leaf arena.
use super::super::bands::{Monotone, MonotoneWork};
use super::{scale, Order, Relation, Selection, Sink, Span, Triple, Work};
use owners::Owners;
use std::sync::OnceLock;
mod owners;
#[cfg(test)]
mod tests;

struct Plan {
    rows: Span,
    selection: Option<Selection>,
    direct: bool,
    #[cfg(any(test, feature = "monotone_trace"))]
    owner_cost: (usize, usize),
    envelope: usize,
    route: Monotone,
    #[cfg(any(test, feature = "monotone_trace"))]
    edges: usize,
}

fn cap(raw: &str) -> Option<usize> {
    raw.parse::<u32>().ok().map(|x| x as usize)
}

impl Relation {
    pub(super) fn try_monotone(
        &self,
        order: Order,
        prefix: &[u64],
        threshold: usize,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> bool {
        static CAP: OnceLock<Option<usize>> = OnceLock::new();
        let predicate = match (order, prefix) {
            ([2, 1, 0], []) => None,
            ([1, 2, 0], [id]) => Some(*id),
            _ => return false,
        };
        let Some(limit) = *CAP.get_or_init(|| {
            std::env::var("TL_SUCCINCT_MONOTONE")
                .ok()
                .as_deref()
                .and_then(cap)
        }) else {
            return false;
        };
        let Some(plan) = Plan::new(self, predicate, limit, threshold, w) else {
            return false;
        };
        plan.admit(self, scale::grant(), w, &mut self.translator(None, emit))
            .is_some()
    }

    /// Report a refusal without emitting any rows. The grant here is
    /// in bytes, including the same 64 KiB reserve as the public switch.
    #[cfg(any(test, feature = "monotone_trace"))]
    pub fn monotone_probe(
        &self,
        predicate: Option<u64>,
        limit: usize,
        grant: usize,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> Option<[u64; 18]> {
        let plan = Plan::new(self, predicate, limit, 1, w)?;
        let (owners, live) = plan.owner_cost;
        let needed = 4 * plan.envelope + (64 << 10);
        let n = plan.edges;
        let groups = plan.rows.len();
        let slots = grant.saturating_sub(64 << 10) / 4;
        let report = plan.admit(self, slots, w, &mut self.translator(None, emit));
        let accepted = report.is_some();
        let (counters, [lookups, reads]) = report.unwrap_or_default();
        Some([
            n as u64,
            groups as u64,
            needed as u64,
            (4 * owners) as u64,
            (4 * live) as u64,
            u64::from(accepted),
            counters.heap_bytes as u64,
            counters.queue_bytes as u64,
            counters.queued,
            counters.dense,
            u64::from(counters.finished),
            limit as u64,
            counters.probes,
            counters.census_edges,
            counters.census_reads,
            counters.batches,
            lookups,
            reads,
        ])
    }
}

impl Plan {
    fn new(
        index: &Relation,
        id: Option<u64>,
        cap: usize,
        threshold: usize,
        w: &mut Work,
    ) -> Option<Self> {
        static DIRECT: OnceLock<bool> = OnceLock::new();
        let direct = *DIRECT.get_or_init(|| {
            std::env::var("TL_SUCCINCT_MONOTONE_OWNERS").as_deref() == Ok("direct")
        });
        let n = index.bands.edges();
        if n == 0
            || n > u32::MAX as usize
            || n < threshold
            || (!direct && index.domain[1].len() > 65536)
            || index.forest.is_some()
            || index.terminals.is_some()
            || (index.bands.flat().is_none()
                && !index.bands.is_forked()
                && !index.bands.is_clipped())
        {
            return None;
        }
        let (rows, selection, edges) = if let Some(id) = id {
            let p = index.domain[1].lookup(id, w)?;
            let rows = index.p_rows(p, w);
            let mass = index
                .bands
                .weight(index.bands.axis().expand(rows.clone(), w), w);
            let selected = Selection::new(index, p, rows.clone());
            (rows, Some(selected), mass)
        } else {
            (0..index.subjects.len(), None, n)
        };
        if edges < threshold || rows.is_empty() {
            return None;
        }
        let mut route = Monotone::new(edges, rows.len(), index.domain[2].len(), cap);
        let (stage, live) = if direct {
            (0, 0)
        } else {
            Owners::charge(index, selection.as_ref())
        };
        static FIT: OnceLock<bool> = OnceLock::new();
        if *FIT.get_or_init(|| std::env::var("TL_SUCCINCT_MONOTONE_ARENA").as_deref() == Ok("fit"))
        {
            route.fit(live);
        }
        let envelope = stage.max(live + route.slots());
        Some(Self {
            rows,
            selection,
            direct,
            #[cfg(any(test, feature = "monotone_trace"))]
            owner_cost: (stage, live),
            envelope,
            route,
            #[cfg(any(test, feature = "monotone_trace"))]
            edges,
        })
    }

    fn admit(
        self,
        index: &Relation,
        budget: usize,
        w: &mut Work,
        emit: &mut Sink,
    ) -> Option<(MonotoneWork, [u64; 2])> {
        if self.envelope > budget {
            return None;
        }
        if self.direct {
            // Ordinals are local to the selected PS interval. A random
            // lookup through X and the subject delimiter uses no owner
            // table, but can be expensive once the callback requests many.
            let first = self.rows.start;
            let mut lookups = 0;
            let mut reads = 0;
            let stats = self
                .route
                .run(&index.bands, self.rows, w, &mut |object, owner, w| {
                    let before = w.read_bytes;
                    let (s, p) = index.label(first + owner as usize, w);
                    reads += w.read_bytes - before;
                    lookups += 1;
                    emit([s as u32, p as u32, object], w)
                });
            return Some((stats, [lookups, reads]));
        }
        let owners = Owners::new(index, self.selection, w)?;
        let result = self
            .route
            .run(&index.bands, self.rows, w, &mut |o, owner, w| {
                emit(owners.resolve(owner, o), w)
            });
        Some((result, [0; 2]))
    }
}
