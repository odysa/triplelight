//! A dense star needs the multiplicity of each edge at a subject, never
//! its leaf values. Read each PSO interval once, then align degrees by ID.
use super::{
    PAR_STAR_CHUNK, PAR_STAR_MIN_CANDIDATES, Perm, Slot, Snapshot, TermId, TripleBatch,
    checked_count, storage_failure,
};
use crate::storage::StorageError;
use rayon::prelude::*;

// At most two bytes per edge and 32 MiB total for request-local degrees.
// The probe plan is preferable when relatively few distinct subjects remain.
const MAX_ROWS: u64 = 16 << 20;
const MAX_FANOUT: usize = 8;

struct Column {
    first: TermId,
    degrees: Vec<u8>,
}

impl Column {
    fn scan(
        first: TermId,
        rows: usize,
        batches: impl Iterator<Item = Result<TripleBatch, StorageError>>,
        check: impl Fn(),
    ) -> Option<Self> {
        let mut degrees = vec![0u8; rows * 2];
        let (mut distinct, mut span, mut seen) = (0, 0, 0);
        for batch in batches {
            check();
            let batch = batch.unwrap_or_else(|e| storage_failure(e));
            seen += batch.len();
            for &s in &batch.cols[1] {
                let i = usize::try_from(s.0.checked_sub(first.0)?).ok()?;
                let degree = degrees.get_mut(i)?;
                distinct += usize::from(*degree == 0);
                *degree = degree.checked_add(1)?;
                span = i + 1;
            }
            if span > 2 * distinct || seen > MAX_FANOUT * distinct {
                return None;
            }
        }
        if seen != rows {
            return None;
        }
        degrees.truncate(span);
        Some(Self { first, degrees })
    }
}

pub(super) struct Star {
    // Each independent use of a predicate contributes one factor.
    columns: Vec<(Column, usize)>,
    first: TermId,
    len: usize,
}

impl Star {
    /// The caller has established a single shared variable, so all leaves
    /// are independent, even when two patterns use the same predicate.
    pub(super) fn build<S: Snapshot + ?Sized>(
        snap: &S,
        sorted: &[(u64, [Slot; 3])],
        center: usize,
        check: &(impl Fn() + Sync),
    ) -> Option<Self> {
        // For highly unequal edge counts, drive the probes from the rare edge.
        if !(2..=8).contains(&sorted.len())
            || sorted[0].0 < PAR_STAR_MIN_CANDIDATES as u64
            || sorted.last()?.0 > sorted[0].0.saturating_mul(4)
        {
            return None;
        }
        let mut remaining = MAX_ROWS;
        let mut inputs: Vec<(TermId, usize, usize)> = Vec::with_capacity(sorted.len());
        for &(rows, pat) in sorted {
            let [Slot::Var(c), Slot::Const(Some(p)), Slot::Var(x)] = pat else {
                return None;
            };
            if c != center || x == center {
                return None;
            }
            if let Some((_, _, uses)) = inputs.iter_mut().find(|(id, ..)| *id == p) {
                *uses += 1;
            } else {
                remaining = remaining.checked_sub(rows)?;
                inputs.push((p, rows as usize, 1));
            }
        }
        // Reject wide ID spans (including a single late delta ID) and
        // heavy initial runs before committing all workers to scans.
        check();
        let mut starts = Vec::with_capacity(inputs.len());
        for &(p, rows, _) in &inputs {
            let seek = |id| {
                snap.seek(Perm::Pso, &[p], TermId(id))
                    .unwrap_or_else(|e| storage_failure(e))
            };
            let first = seek(0)?;
            if snap
                .count(Perm::Pso, &[p, first])
                .unwrap_or_else(|e| storage_failure(e))
                > MAX_FANOUT as u64
                || first
                    .0
                    .checked_add(2 * rows as u64)
                    .and_then(seek)
                    .is_some()
            {
                return None;
            }
            starts.push(first);
        }
        let columns: Vec<_> = inputs
            .par_iter()
            .zip(starts)
            .map(|(&(p, rows, uses), first)| {
                let column = Column::scan(first, rows, snap.scan(Perm::Pso, &[p]), check)?;
                Some((column, uses))
            })
            .collect::<Option<_>>()?;
        let first = columns.iter().map(|(c, _)| c.first).max()?;
        let len = columns
            .iter()
            .map(|(c, _)| {
                let skip = usize::try_from(first.0 - c.first.0).unwrap_or(usize::MAX);
                c.degrees.len().saturating_sub(skip)
            })
            .min()?;
        Some(Self {
            columns,
            first,
            len,
        })
    }

    fn products<'a>(
        &'a self,
        check: &'a (impl Fn() + Sync),
    ) -> impl IndexedParallelIterator<Item = (TermId, Vec<u64>)> + 'a {
        (0..self.len.div_ceil(PAR_STAR_CHUNK))
            .into_par_iter()
            .map(move |chunk| {
                check();
                let offset = chunk * PAR_STAR_CHUNK;
                let first = TermId(self.first.0 + offset as u64);
                let mut products = vec![1u64; (self.len - offset).min(PAR_STAR_CHUNK)];
                for (col, uses) in &self.columns {
                    let skip = (first.0 - col.first.0) as usize;
                    for _ in 0..*uses {
                        for (n, &degree) in products.iter_mut().zip(&col.degrees[skip..]) {
                            // Up to eight byte-sized factors fit in u64. Holes multiply by zero.
                            *n *= u64::from(degree);
                        }
                    }
                }
                (first, products)
            })
    }

    pub(super) fn count(&self, check: &(impl Fn() + Sync)) -> (u64, u64) {
        self.products(check)
            .map(|(_, products)| {
                products.into_iter().fold((0, 0), |(sum, distinct), n| {
                    (checked_count(sum, n), distinct + u64::from(n != 0))
                })
            })
            .reduce(|| (0, 0), |a, b| (checked_count(a.0, b.0), a.1 + b.1))
    }

    pub(super) fn project(
        &self,
        distinct: bool,
        check: &(impl Fn() + Sync),
        repeat: impl Fn(&mut Vec<TermId>, TermId, u64) + Sync,
    ) -> Vec<TermId> {
        let parts: Vec<_> = self
            .products(check)
            .map(|(first, products)| {
                let mut out = Vec::with_capacity(products.len());
                for (i, n) in products.into_iter().enumerate() {
                    if n == 0 {
                        continue;
                    }
                    let s = TermId(first.0 + i as u64);
                    if distinct || n == 1 {
                        out.push(s);
                    } else {
                        repeat(&mut out, s, n);
                    }
                }
                out
            })
            .collect();
        parts.concat()
    }
}

#[cfg(test)]
mod tests {
    use super::super::{Bgp, StarPlan, sorted_probe_tests::Triples};
    use super::*;
    use std::panic::{AssertUnwindSafe, catch_unwind};

    fn outgoing(p: u64, leaf: usize) -> [Slot; 3] {
        [Slot::Var(3), Slot::Const(Some(TermId(p))), Slot::Var(leaf)]
    }

    fn join(snap: &Triples) -> Bgp<'_, Triples> {
        Bgp {
            snap,
            w: 4,
            ranges: None,
            sorted_probe: false,
            interrupt: None,
            budget: None,
        }
    }

    #[test]
    fn dense_star_aligns_holes_offsets_and_repeated_predicates() {
        // Two independent uses of one predicate square its degree. Nonzero
        // offsets and holes cross both input and output work boundaries.
        let mut triples = Vec::new();
        let (mut bag, mut distinct) = (Vec::new(), Vec::new());
        for i in 1..=(PAR_STAR_MIN_CANDIDATES * 2) as u64 {
            let s = u64::MAX - 2 * PAR_STAR_MIN_CANDIDATES as u64 + i;
            let a = if i % 7 == 0 { 0 } else { 1 + i % 2 };
            let b = if i <= 13 || i % 5 == 0 { 0 } else { 1 + i % 3 };
            for k in 0..a {
                triples.push([s, 100, 1000 + k]);
            }
            for k in 0..b {
                triples.push([s, 101, 2000 + k]);
            }
            if a * b != 0 {
                distinct.push(TermId(s));
                bag.resize(bag.len() + (a * a * b) as usize, TermId(s));
            }
        }
        let snap = Triples::new(&triples);
        let bgp = join(&snap);
        let pats = [outgoing(100, 0), outgoing(101, 1), outgoing(100, 2)];
        let Some(StarPlan::Degrees(star)) = bgp.star_plan(&pats, 3) else {
            panic!("expected dense degree columns");
        };
        assert_eq!(star.columns.len(), 2);
        assert_eq!(
            bgp.count_star(&pats, 3),
            (bag.len() as u64, distinct.len() as u64)
        );
        assert_eq!(bgp.project_star_center(&pats, 3, false), bag);
        assert_eq!(bgp.project_star_center(&pats, 3, true), distinct);

        let budget = crate::MemoryBudget::new(8);
        let limited = Bgp {
            budget: Some(&budget),
            ..bgp
        };
        assert!(matches!(
            limited.star_plan(&pats, 3),
            Some(StarPlan::General(_))
        ));
        let stop = catch_unwind(AssertUnwindSafe(|| {
            limited.project_star_center(&pats, 3, false)
        }));
        assert!(stop.unwrap_err().is::<crate::OverBudgetStop>());
        let interrupt = crate::Interrupt::new();
        interrupt.cancel();
        let cancelled = Bgp {
            interrupt: Some(&interrupt),
            ..bgp
        };
        let stop = catch_unwind(AssertUnwindSafe(|| cancelled.count_star(&pats, 3)));
        assert!(stop.unwrap_err().is::<crate::Interrupted>());
    }

    #[test]
    fn reject_sparse_skewed_or_non_subject_edges() {
        let n = PAR_STAR_MIN_CANDIDATES as u64;
        let mut triples: Vec<_> = (1..=n)
            .flat_map(|s| {
                [
                    [s, 100, 1],
                    [s + 2 * n, 101, 1],
                    [s * 5, 102, 1],
                    [1, 103, s],
                    [1, 104, n - 1 + s],
                ]
            })
            .collect();
        triples.extend((2..=256).map(|o| [n, 100, o]));
        let snap = Triples::new(&triples);
        let bgp = join(&snap);
        let left = outgoing(101, 0);
        let inbound = [Slot::Var(1), Slot::Const(Some(TermId(103))), Slot::Var(3)];
        for right in [outgoing(100, 1), outgoing(103, 1), inbound] {
            for pair in [[left, right], [right, left]] {
                assert!(bgp.star_plan(&pair, 3).is_none());
                assert_eq!(bgp.count_star(&pair, 3), (0, 0));
                assert!(bgp.project_star_center(&pair, 3, false).is_empty());
            }
        }
        // Wide sparse spans intersect, but only after aligning over holes.
        let sparse = [left, outgoing(102, 1)];
        assert!(matches!(
            bgp.star_plan(&sparse, 3),
            Some(StarPlan::General(_))
        ));
        let matches = 3 * n / 5 - 2 * n / 5;
        assert_eq!(bgp.count_star(&sparse, 3), (matches, matches));
        // Both sides contain n at an inclusive endpoint. Its large outgoing
        // degree prevents encoding but must be retained by ordinary probes.
        let endpoint = [Slot::Var(1), Slot::Const(Some(TermId(104))), Slot::Var(3)];
        let touching = [outgoing(100, 0), endpoint];
        assert_eq!(bgp.count_star(&touching, 3), (256, 1));
        assert_eq!(bgp.project_star_center(&touching, 3, true), [TermId(n)]);
        for rows in [5 * n, MAX_ROWS] {
            assert!(
                Star::build(&snap, &[(n, left), (rows, outgoing(102, 1))], 3, &|| {}).is_none()
            );
        }
    }

    #[test]
    fn runs_cross_batch_boundaries_and_scan_errors_abort() {
        let batch = |s: &[u64]| {
            let values: Vec<_> = s.iter().copied().map(TermId).collect();
            Ok(TripleBatch {
                cols: [values.clone(), values.clone(), values],
            })
        };
        let split = [batch(&[10, 10]), batch(&[]), batch(&[10, 12])];
        let column = Column::scan(TermId(10), 4, split.into_iter(), || {}).unwrap();
        assert_eq!(column.degrees, [3, 0, 1]);
        let interrupt = crate::Interrupt::new();
        let split = [batch(&[10, 10]), batch(&[10, 12])];
        let stop = catch_unwind(AssertUnwindSafe(|| {
            Column::scan(TermId(10), 4, split.into_iter(), || {
                interrupt.check();
                interrupt.cancel();
            });
        }));
        assert!(stop.unwrap_err().is::<crate::Interrupted>());
        let bad = [batch(&[10]), Err(StorageError::other("test read error"))];
        let err = catch_unwind(AssertUnwindSafe(|| {
            Column::scan(TermId(10), 2, bad.into_iter(), || {});
        }));
        assert!(err.unwrap_err().is::<crate::StorageFailure>());
    }

    #[test]
    fn sum_overflow_is_reported_and_distinct_still_works() {
        let snap = Triples::new(&[]);
        let bgp = join(&snap);
        let column = Column {
            first: TermId(1),
            degrees: vec![255; 2],
        };
        let star = Star {
            columns: vec![(column, 8)],
            first: TermId(1),
            len: 2,
        };
        let project =
            |distinct| star.project(distinct, &|| {}, |out, s, n| bgp.append_center(out, s, n));
        assert_eq!(project(true), [TermId(1), TermId(2)]);
        assert!(
            catch_unwind(AssertUnwindSafe(|| star.count(&|| {})))
                .unwrap_err()
                .is::<crate::StorageFailure>()
        );
        assert!(
            catch_unwind(AssertUnwindSafe(|| project(false)))
                .unwrap_err()
                .is::<crate::StorageFailure>()
        );
    }
}
