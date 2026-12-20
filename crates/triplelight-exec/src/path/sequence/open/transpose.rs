//! Enumerating the outgoing edges of keys with a predecessor builds
//! exactly the continuation rows needed by every backward search.
use super::{Diagnostics, Perm, Scope, Snapshot, TermId, UNBOUND, count, intersect, seek};
use crate::limits::Reservation;

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Mode {
    Transpose,
    Selective,
    Hybrid,
}

type Pair = (TermId, TermId);

pub(super) struct Table<'a> {
    entries: Vec<Pair>,
    _memory: Option<Reservation<'a>>,
}

impl Table<'_> {
    pub(super) fn predecessors(&self, key: TermId) -> impl Iterator<Item = TermId> + '_ {
        let first = self.entries.partition_point(|&(to, _)| to < key);
        self.entries[first..]
            .iter()
            .take_while(move |&&(to, _)| to == key)
            .map(|&(_, from)| from)
    }
}

#[derive(Default)]
pub(super) struct Projection {
    probes: u64,
    keys: u64,
    edges: u64,
    bytes: u64,
    passes: u64,
}

impl Projection {
    /// The first pass finds the exact allocation, or rejects a dense
    /// projection before reading any of the underlying posting values.
    pub(super) fn build<'a, S: Snapshot + ?Sized>(
        &mut self,
        ctx: &Scope<'a, S>,
        incoming: Perm,
        p: TermId,
        suffix: u64,
        mode: Mode,
    ) -> Option<Table<'a>> {
        let outgoing = if incoming == Perm::Pos {
            Perm::Pso
        } else {
            Perm::Pos
        };
        let mut index = ctx.graph.probe(incoming);
        self.probes += 1;
        let edges = count(&mut *index, &[p]);
        let unit = size_of::<Pair>() as u64;
        // Leave at least half the current budget for the compact union.
        let mut cap = ctx
            .budget
            .map_or(1 << 16, |b| (b.available() / (2 * unit)).min(1 << 16));
        if mode != Mode::Transpose {
            if edges < 256 || suffix.saturating_mul(64) < edges {
                return None;
            }
            cap = cap.min(edges / 16);
        }
        self.passes += 1;
        let mut probes = 0;
        let sized = intersect(
            ctx.graph,
            (incoming, p),
            (outgoing, p),
            || ctx.check(),
            || probes += 1,
            |x, out| {
                self.keys += 1;
                self.probes += 1;
                self.edges = self.edges.checked_add(count(out, &[p, x]))?;
                (self.edges <= cap).then_some(true)
            },
        );
        self.probes += probes;
        sized?;
        let bytes = self.edges.checked_mul(unit)?;
        let memory = ctx.budget.map(|b| b.try_charge(bytes)).transpose().ok()?;
        self.bytes = bytes;
        let mut entries = Vec::new();
        entries.try_reserve_exact(self.edges as usize).ok()?;
        if self.edges > 0 {
            self.passes += 1;
            let mut probes = 0;
            let filled = intersect(
                ctx.graph,
                (incoming, p),
                (outgoing, p),
                || ctx.check(),
                || probes += 1,
                |x, out| {
                    let mut from = UNBOUND;
                    loop {
                        ctx.check();
                        self.probes += 1;
                        let Some(y) = seek(out, &[p, x], from) else {
                            break;
                        };
                        if entries.len() == self.edges as usize {
                            return None;
                        }
                        entries.push((y, x));
                        let Some(next) = y.0.checked_add(1) else {
                            break;
                        };
                        from = TermId(next);
                    }
                    Some(true)
                },
            );
            self.probes += probes;
            filled?;
        }
        if entries.len() != self.edges as usize {
            return None;
        }
        entries.sort_unstable();
        Some(Table {
            entries,
            _memory: memory,
        })
    }

    pub(super) fn report(&self, t: &mut Diagnostics, declined: bool) {
        t.note("transpose_passes", self.passes);
        t.note("transpose_probes", self.probes);
        t.note("transpose_keys", self.keys);
        t.note("transpose_edges", self.edges);
        t.note("transpose_bytes", self.bytes);
        t.note("transpose_declined", declined);
    }
}
