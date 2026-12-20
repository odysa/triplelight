//! Experimental COUNT(*) kernels for cyclic components. A complete row
//! interval can be summed with two prefix reads. A component of uniform
//! internal degree can be counted from its size and degree alone.
use super::{Diagnostics, Members, PathBuffer, Probe, Scope, Snapshot, TermId, storage_failure};
use std::ops::Range;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Plan {
    Grouped,
    Interval,
    Regular,
    Compressed,
}

impl Plan {
    pub(super) fn named(name: &str) -> Option<Self> {
        match name {
            "grouped" => Some(Self::Grouped),
            "interval" => Some(Self::Interval),
            "regular" => Some(Self::Regular),
            "compressed" => Some(Self::Compressed),
            _ => None,
        }
    }

    pub(super) fn strategy(self) -> &'static str {
        match self {
            Self::Grouped => "closed-grouped-count",
            Self::Interval => "closed-interval-count",
            Self::Regular => "closed-regular-count",
            Self::Compressed => "closed-compressed-count",
        }
    }

    /// Consume only the component member sets and their posting cursor.
    /// Traversal layout and algebraic eligibility are decided by the caller.
    pub(super) fn count<'m, S: Snapshot + ?Sized>(
        self,
        ctx: &Scope<'_, S>,
        p: TermId,
        k: usize,
        mut groups: impl Iterator<Item = Members<'m>>,
        edges: &mut dyn Probe,
        trace: Option<&mut Diagnostics>,
    ) -> Option<u64> {
        let mut kernel = Kernel {
            intervals: matches!(self, Self::Interval | Self::Compressed),
            regular: matches!(self, Self::Regular | Self::Compressed),
            ..Kernel::default()
        };
        let result = groups.try_fold(0u64, |sum, group| {
            let n = kernel.contribution(ctx, p, k, group, edges)?;
            sum.checked_add(n)
        });
        if let Some(t) = trace {
            kernel.report(t);
        }
        result
    }
}

/// Every row names either an interval of local ranks or a range in the
/// sparse destination buffer. Components release their buffers in turn.
enum Row {
    Interval(Range<usize>),
    Sparse(Range<usize>),
}

#[derive(Default)]
struct Kernel {
    intervals: bool,
    regular: bool,
    groups: usize,
    singletons: usize,
    uniform: usize,
    restarts: usize,
    counts: usize,
    spans: usize,
    internal: u64,
    sparse: usize,
    peak: usize,
}

impl Kernel {
    fn report(&self, t: &mut Diagnostics) {
        t.note("components", self.groups);
        t.note("singletons", self.singletons);
        t.note("regular_components", self.uniform);
        t.note("restarts", self.restarts);
        t.note("degree_probes", self.counts);
        t.note("interval_proofs", self.spans);
        t.note("edges", self.internal);
        t.note("sparse_targets", self.sparse);
        t.note("component_bytes", self.peak);
    }

    /// Over a set of d distinct objects with minimum f, the absence of
    /// any key above f+d-1 certifies the complete interval [f,f+d-1].
    /// Count, minimum and upper seek refer to the same active PSO row.
    /// Numeric holes, overflow or a sparse row use exact member seeks.
    fn interval(
        &mut self,
        group: Members<'_>,
        prefix: &[TermId; 2],
        edges: &mut dyn Probe,
    ) -> Option<Range<usize>> {
        if !self.intervals {
            return None;
        }
        self.counts += 1;
        let n = edges.count(prefix).unwrap_or_else(|e| storage_failure(e));
        let first = edges
            .seek(prefix, TermId(0))
            .unwrap_or_else(|e| storage_failure(e))?;
        let last = first.0.checked_add(n.checked_sub(1)?)?;
        if n > 1
            && let Some(after) = last.checked_add(1)
            && edges
                .seek(prefix, TermId(after))
                .unwrap_or_else(|e| storage_failure(e))
                .is_some()
        {
            return None;
        }
        self.spans += 1;
        Some(group.inside(first, TermId(last)))
    }

    /// The retained graph is closed under internal continuation. When
    /// all internal degrees are d, every starting vertex has d^k walks.
    /// Degree inspection keeps no destinations. The first mismatch ends
    /// this attempt and restarts the component using the exact recurrence.
    fn common_degree<S: Snapshot + ?Sized>(
        &mut self,
        ctx: &Scope<'_, S>,
        p: TermId,
        group: Members<'_>,
        edges: &mut dyn Probe,
    ) -> Option<usize> {
        let mut first = None;
        for i in 0..group.len() {
            ctx.check();
            let prefix = [p, group.id(i)];
            let degree = if let Some(span) = self.interval(group, &prefix, edges) {
                span.len()
            } else {
                let mut n = 0;
                group.intersect(
                    &prefix,
                    edges,
                    || ctx.check(),
                    |_| {
                        n += 1;
                        Some(())
                    },
                )?;
                n
            };
            if *first.get_or_insert(degree) != degree {
                return None;
            }
        }
        first
    }

    fn contribution<S: Snapshot + ?Sized>(
        &mut self,
        ctx: &Scope<'_, S>,
        p: TermId,
        k: usize,
        group: Members<'_>,
        edges: &mut dyn Probe,
    ) -> Option<u64> {
        ctx.check();
        self.groups += 1;
        if group.len() == 1 {
            self.singletons += 1;
            self.internal = self.internal.checked_add(1)?;
            return Some(1);
        }
        if self.regular {
            if let Some(degree) = self.common_degree(ctx, p, group, edges) {
                self.uniform += 1;
                let n = group.len() as u64;
                let d = degree as u64;
                self.internal = self.internal.checked_add(n.checked_mul(d)?)?;
                return n.checked_mul(d.checked_pow(u32::try_from(k).ok()?)?);
            }
            self.restarts += 1;
        }
        let mut rows = ctx.list(size_of::<Row>() as u64);
        rows.stage_capacity(group.len())?;
        let mut sparse = ctx.list(size_of::<usize>() as u64);
        for i in 0..group.len() {
            ctx.check();
            let prefix = [p, group.id(i)];
            let row = if let Some(span) = self.interval(group, &prefix, edges) {
                self.internal = self.internal.checked_add(span.len() as u64)?;
                Row::Interval(span)
            } else {
                let start = sparse.len();
                group.intersect(&prefix, edges, || ctx.check(), |v| sparse.stage(|| v))?;
                let degree = sparse.len() - start;
                self.internal = self.internal.checked_add(degree as u64)?;
                self.sparse += degree;
                Row::Sparse(start..sparse.len())
            };
            rows.values.push(row);
        }
        self.recurrence(ctx, &rows, &sparse, k)
    }

    /// Each lane is an exclusive prefix sum of the number of walks
    /// from each local rank. At length zero every rank has one walk.
    fn recurrence<S: Snapshot + ?Sized>(
        &mut self,
        ctx: &Scope<'_, S>,
        rows: &PathBuffer<'_, Row>,
        sparse: &PathBuffer<'_, usize>,
        k: usize,
    ) -> Option<u64> {
        let mut sums = ctx.list(size_of::<[u64; 2]>() as u64);
        sums.stage_capacity(rows.len().checked_add(1)?)?;
        for i in 0..=rows.len() {
            if i.is_multiple_of(4096) {
                ctx.check()
            }
            sums.values.push([i as u64, 0]);
        }
        self.peak = self.peak.max(
            sums.values.capacity() * size_of::<[u64; 2]>()
                + rows.values.capacity() * size_of::<Row>()
                + sparse.values.capacity() * size_of::<usize>(),
        );
        for step in 0..k {
            let old = step % 2;
            let mut total = 0u64;
            for (i, row) in rows.iter().enumerate() {
                if i.is_multiple_of(4096) {
                    ctx.check()
                }
                match row {
                    Row::Interval(span) => {
                        total = total.checked_add(sums[span.end][old] - sums[span.start][old])?;
                    }
                    Row::Sparse(range) => {
                        for j in range.clone() {
                            if j.is_multiple_of(4096) {
                                ctx.check()
                            }
                            let v = sparse[j];
                            total = total.checked_add(sums[v + 1][old] - sums[v][old])?;
                        }
                    }
                }
                sums.values[i + 1][1 - old] = total;
            }
        }
        Some(sums[rows.len()][k % 2])
    }
}
