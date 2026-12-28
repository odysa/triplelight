//! Ordered index streams for BGP projections and merge inputs.
use crate::{Ctx, GraphPattern, IdSolutions, Perm, Slot, Snapshot, TermId, Variable, model::TripleBatch};
use std::io;
use std::sync::{OnceLock, atomic::{AtomicU64, Ordering}};

pub(crate) struct Projection {
    perm: Perm,
    prefix: Vec<TermId>,
    vars: Vec<Variable>,
    columns: Vec<usize>,
    rows: u64,
}

impl Projection {
    /// A single direct scan with no filters or repeated variables has
    /// exactly one output per matching triple. A result that already fits
    /// the consumer's first window stays on its existing eager path.
    pub(crate) fn plan<S: Snapshot>(ctx: &Ctx<'_, S>, pattern: &GraphPattern, window: usize) -> Option<Self> {
        let GraphPattern::Project { inner, variables } = pattern else { return None };
        let GraphPattern::Bgp { patterns } = inner.as_ref() else { return None };
        let [t] = patterns.as_slice() else { return None };
        #[cfg(feature = "rdf-12")]
        if crate::triple_term::has_triple_term(t) { return None }
        if ctx.data.get().is_some() || variables.is_empty() || variables.len() > 3 { return None }
        let slots = ctx.slots(t);
        if !crate::pattern::no_repeated_var(&slots) || slots.contains(&Slot::Const(None)) { return None }
        let fixed = slots.map(|s| if let Slot::Const(c) = s { c } else { None });
        // On a four-index store the only derived choice is SOP with
        // both s and o fixed, a direct remap to OSP without regrouping.
        let (perm, prefix, n) = super::choose_perm(&fixed);
        let columns = variables.iter().map(|v| {
            perm.order().iter().position(|&i| slots[i] == Slot::Var(ctx.var(v)))
        }).collect::<Option<Vec<_>>>()?;
        let rows = ctx.count(perm, &prefix[..n]);
        if rows <= window as u64 { return None }
        Some(Self { perm, prefix: prefix[..n].to_vec(), vars: variables.clone(), columns, rows })
    }

    pub(crate) fn open(self, snap: &impl Snapshot) -> Cursor<'_> {
        Cursor {
            input: snap.scan(self.perm, &self.prefix),
            columns: self.columns,
            remaining: self.rows,
            batch: Default::default(),
            offset: 0,
            output: IdSolutions { vars: self.vars, ids: Vec::new(), scratch: Default::default(), rows: 0 },
        }
    }
}

pub(crate) struct Cursor<'a> {
    input: Box<dyn Iterator<Item = io::Result<TripleBatch>> + 'a>,
    columns: Vec<usize>,
    remaining: u64,
    batch: TripleBatch,
    offset: usize,
    output: IdSolutions,
}

impl Cursor<'_> {
    /// Reuse one ID buffer. Only a partially consumed storage batch can
    /// straddle two windows. Stop on failure even at a window boundary.
    pub(crate) fn next_rows(&mut self, limit: usize) -> io::Result<Option<&IdSolutions>> {
        let out = &mut self.output;
        out.ids.clear();
        out.ids.reserve(limit * self.columns.len());
        out.rows = 0;
        while out.rows < limit {
            if self.offset == self.batch.len() {
                let Some(batch) = self.input.next() else {
                    if self.remaining != 0 { return Err(io::Error::other("short result scan")) }
                    break;
                };
                self.batch = batch?;
                self.remaining = self.remaining.checked_sub(self.batch.len() as u64)
                    .ok_or_else(|| io::Error::other("long result scan"))?;
                self.offset = 0;
            }
            let n = (limit - out.rows).min(self.batch.len() - self.offset);
            if let [col] = self.columns.as_slice() {
                out.ids.extend_from_slice(&self.batch.cols[*col][self.offset..self.offset + n]);
            } else {
                for row in self.offset..self.offset + n {
                    for &col in &self.columns { out.ids.push(self.batch.cols[col][row]); }
                }
            }
            self.offset += n;
            out.rows += n;
        }
        Ok((out.rows != 0).then_some(out))
    }
}

/// One ordered merge. Each morsel can fall back to the positioned
/// stream only before it consumes its first candidate batch.
pub(super) struct Merge<'a, S: Snapshot + ?Sized> {
    snap: &'a S,
    order: Perm,
    constant: TermId,
    prune: bool,
    trace: Option<Coverage>,
}

#[derive(Default)]
struct Coverage {
    accepted: AtomicU64,
    considered: AtomicU64,
    loaded: AtomicU64,
    fence_hits: AtomicU64,
}

impl<'a, S: Snapshot + ?Sized> Merge<'a, S> {
    pub(super) fn new(snap: &'a S, order: Perm, constant: TermId) -> Self {
        static FENCE: OnceLock<bool> = OnceLock::new();
        let prune = order == Perm::Pso
            && *FENCE.get_or_init(|| matches!(std::env::var("TL_MERGE_SIP").as_deref(), Ok("fence")));
        // Capture is thread-local. Decide on the parent before starting workers.
        let trace = (prune && crate::plan_trace::enabled()).then(Coverage::default);
        Self { snap, order, constant, prune, trace }
    }

    pub(super) fn from(
        &self, lo: TermId, mut keys: impl Iterator<Item = TermId>,
    ) -> Box<dyn Iterator<Item = io::Result<TripleBatch>> + 'a> {
        if self.prune
            && let Some(scan) = self.snap.scan_subject_candidates(self.constant, &mut keys)
        {
            if let Some(t) = &self.trace {
                t.accepted.fetch_add(1, Ordering::Relaxed);
                t.considered.fetch_add(scan.considered, Ordering::Relaxed);
                t.loaded.fetch_add(scan.selected, Ordering::Relaxed);
                t.fence_hits.fetch_add(scan.fence_hits, Ordering::Relaxed);
            }
            return scan.batches;
        }
        self.snap.scan_from(self.order, &[self.constant], lo)
    }

    /// Emit on the thread owning EXPLAIN after all successful readers have
    /// drained. Counts describe logical block visits on accepted morsels.
    pub(super) fn report(self, morsels: usize) {
        let Some(t) = self.trace else { return };
        crate::plan_trace::physical(|| {
            let accepted = t.accepted.into_inner();
            let declined = morsels as u64 - accepted;
            let outcome = match (accepted, declined) {
                (0, _) => "declined",
                (_, 0) => "accepted",
                _ => "mixed",
            };
            let considered = t.considered.into_inner();
            let loaded = t.loaded.into_inner();
            let skipped = considered.saturating_sub(loaded);
            let fence_hits = t.fence_hits.into_inner();
            format!(
                "physical merge-sip request=fence outcome={outcome} accepted={accepted} declined={declined} \
                 considered={considered} skipped={skipped} loaded={loaded} fence_hits={fence_hits}"
            )
        });
    }
}
