//! Subject stars need degrees, not leaf values. Align the smaller PSO
//! ranges by subject and probe much larger edges only at surviving IDs.
use super::{
    CHECK_ROWS, PAR_STAR_CHUNK, PAR_STAR_MIN_CANDIDATES, Perm, Slot, Snapshot, TermId, TripleBatch,
    checked_count, checked_count_product, storage_failure,
};
use crate::storage::StorageError;
use rayon::prelude::*;

// Up to 32 MiB total for request-local degree columns. A skewed join
// can trade some of that space for holes to reduce expensive probes.
const MAX_ROWS: u64 = 16 << 20;
const MAX_FANOUT: usize = 8;

struct Column {
    first: TermId,
    len: usize,
    // Empty for an uninterrupted run of unit degrees.
    degrees: Vec<u8>,
}

impl Column {
    fn scan(
        first: TermId,
        rows: usize,
        span_limit: Option<usize>,
        batches: impl Iterator<Item = Result<TripleBatch, StorageError>>,
        check: impl Fn(),
    ) -> Option<Self> {
        let capacity = span_limit.unwrap_or(2 * rows);
        let mut degrees = Vec::<u8>::new();
        let (mut distinct, mut span, mut seen) = (0, 0, 0);
        for batch in batches {
            check();
            let batch = batch.unwrap_or_else(|e| storage_failure(e));
            let subjects = &batch.cols[1];
            if subjects.len() != batch.len() || subjects.len() > rows - seen {
                return None;
            }
            if degrees.is_empty() {
                if first.continues(seen, subjects) {
                    seen += subjects.len();
                    if seen > capacity {
                        return None;
                    }
                    span = seen;
                    distinct = seen;
                    continue;
                }
                // Preserve the verified prefix, including a possible repeat
                // of its last subject at the start of the current batch.
                degrees.resize(capacity, 0);
                degrees[..seen].fill(1);
            }
            seen += subjects.len();
            for &s in subjects {
                let i = usize::try_from(s.0.checked_sub(first.0)?).ok()?;
                let degree = degrees.get_mut(i)?;
                distinct += usize::from(*degree == 0);
                *degree = degree.checked_add(1)?;
                span = i + 1;
            }
            if span_limit.is_none() && (span > 2 * distinct || seen > MAX_FANOUT * distinct) {
                return None;
            }
        }
        if seen != rows {
            return None;
        }
        degrees.truncate(span);
        Some(Self {
            first,
            len: span,
            degrees,
        })
    }
}

pub(super) struct Star {
    // Each independent use of a predicate contributes one factor.
    columns: Vec<(Column, usize)>,
    probes: Vec<(TermId, usize)>,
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
        if !(2..=8).contains(&sorted.len()) || sorted[0].0 < PAR_STAR_MIN_CANDIDATES as u64 {
            return None;
        }
        // Align comparable inputs. Reserve at most four subject slots per
        // row of the smallest when a high-fanout edge remains to be probed.
        let cutoff = sorted[0].0.saturating_mul(4);
        let skewed = sorted.last()?.0 > cutoff;
        let mut inputs: Vec<(TermId, u64, usize)> = Vec::with_capacity(sorted.len());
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
                inputs.push((p, rows, 1));
            }
        }
        let aligned = inputs.partition_point(|&(_, rows, _)| rows <= cutoff);
        if skewed && aligned < 2 {
            return None;
        }
        let mut remaining = MAX_ROWS * 2;
        let mut scans = Vec::with_capacity(inputs.len());
        // When inputs are comparable, retain the strict density check.
        // A hybrid plan has an independent span bound and can probe one
        // more predicate if an exceptional subject overflows a byte.
        for &(p, rows, _) in &inputs {
            if rows > cutoff {
                scans.push(None);
                continue;
            }
            check();
            let capacity = if skewed { cutoff } else { rows.checked_mul(2)? };
            remaining = remaining.checked_sub(capacity)?;
            let seek = |id| {
                snap.seek(Perm::Pso, &[p], TermId(id))
                    .unwrap_or_else(|e| storage_failure(e))
            };
            let first = seek(0)?;
            let wide = first.0.checked_add(capacity).and_then(seek).is_some();
            if !skewed
                && (wide
                    || snap
                        .count(Perm::Pso, &[p, first])
                        .unwrap_or_else(|e| storage_failure(e))
                        > MAX_FANOUT as u64)
            {
                return None;
            }
            scans.push((!wide).then_some((p, first, rows as usize)));
        }
        if skewed && scans.iter().flatten().count() < 2 {
            return None;
        }
        let scanned: Vec<_> = scans
            .into_par_iter()
            .map(|scan| {
                let (p, first, rows) = scan?;
                Column::scan(
                    first,
                    rows,
                    skewed.then_some(cutoff as usize),
                    snap.scan(Perm::Pso, &[p]),
                    check,
                )
            })
            .collect();
        let mut columns = Vec::with_capacity(aligned);
        let mut probes = Vec::new();
        for ((p, _, uses), column) in inputs.into_iter().zip(scanned) {
            if let Some(column) = column {
                columns.push((column, uses));
            } else if skewed {
                probes.push((p, uses));
            } else {
                return None;
            }
        }
        if skewed && columns.len() < 2 {
            return None;
        }
        let first = columns.iter().map(|(c, _)| c.first).max()?;
        let len = columns
            .iter()
            .map(|(c, _)| {
                let skip = usize::try_from(first.0 - c.first.0).unwrap_or(usize::MAX);
                c.len.saturating_sub(skip)
            })
            .min()?;
        // Unit factors restrict the common interval, then disappear even
        // when the same predicate occurs several times in the star.
        columns.retain(|(c, _)| !c.degrees.is_empty());
        Some(Self {
            columns,
            probes,
            first,
            len,
        })
    }

    fn products<'a, S: Snapshot + ?Sized>(
        &'a self,
        snap: &'a S,
        distinct: bool,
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
                    for _ in 0..if distinct { 1 } else { *uses } {
                        for (n, &degree) in products.iter_mut().zip(&col.degrees[skip..]) {
                            // Up to eight byte-sized factors fit in u64. Holes multiply by zero.
                            *n *= u64::from(degree);
                        }
                    }
                }
                if !self.probes.is_empty() {
                    let mut cursors = self
                        .probes
                        .iter()
                        .map(|_| snap.probe(Perm::Pso))
                        .collect::<Vec<_>>();
                    let mut degrees = [0u64; 8];
                    'subject: for (i, n) in products.iter_mut().enumerate() {
                        // Cold probes can touch a new block at every subject.
                        // Poll at the same interval as the general star join.
                        if i != 0 && i.is_multiple_of(CHECK_ROWS * 16) {
                            check();
                        }
                        if *n == 0 {
                            continue;
                        }
                        let subject = TermId(first.0 + i as u64);
                        for (j, (&(p, _), cursor)) in
                            self.probes.iter().zip(&mut cursors).enumerate()
                        {
                            degrees[j] = cursor
                                .count(&[p, subject])
                                .unwrap_or_else(|e| storage_failure(e));
                            if degrees[j] == 0 {
                                *n = 0;
                                continue 'subject;
                            }
                        }
                        // A missing later edge nullifies the product even if
                        // multiplying the earlier degrees would overflow.
                        if !distinct {
                            for (&(_, uses), degree) in self.probes.iter().zip(degrees) {
                                for _ in 0..uses {
                                    *n = checked_count_product(*n, degree);
                                }
                            }
                        }
                    }
                }
                (first, products)
            })
    }

    pub(super) fn count(
        &self,
        snap: &(impl Snapshot + ?Sized),
        check: &(impl Fn() + Sync),
    ) -> (u64, u64) {
        if self.columns.is_empty() && self.probes.is_empty() {
            return (self.len as u64, self.len as u64);
        }
        self.products(snap, false, check)
            .map(|(_, products)| {
                products.into_iter().fold((0, 0), |(sum, distinct), n| {
                    (checked_count(sum, n), distinct + u64::from(n != 0))
                })
            })
            .reduce(|| (0, 0), |a, b| (checked_count(a.0, b.0), a.1 + b.1))
    }

    pub(super) fn project(
        &self,
        snap: &(impl Snapshot + ?Sized),
        distinct: bool,
        check: &(impl Fn() + Sync),
        repeat: impl Fn(&mut Vec<TermId>, TermId, u64) + Sync,
    ) -> Vec<TermId> {
        if self.columns.is_empty() && self.probes.is_empty() {
            let mut out = Vec::with_capacity(self.len);
            for start in (0..self.len).step_by(PAR_STAR_CHUNK) {
                check();
                let end = (start + PAR_STAR_CHUNK).min(self.len);
                out.extend((start..end).map(|i| TermId(self.first.0 + i as u64)));
            }
            return out;
        }
        let parts: Vec<_> = self
            .products(snap, distinct, check)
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
    fn intersect_unit_columns_before_eliminating_their_products() {
        let n = PAR_STAR_MIN_CANDIDATES as u64;
        let data: Vec<_> = (1..=n)
            .flat_map(|i| [[i, 100, i], [i + 3, 101, i], [i + n, 102, i]])
            .collect();
        let snap = Triples::new(&data);
        let bgp = join(&snap);
        for (p, expected) in [
            (101, (4..=n).map(TermId).collect::<Vec<_>>()),
            (102, vec![]),
        ] {
            let pats = [outgoing(100, 0), outgoing(p, 1), outgoing(100, 2)];
            let Some(StarPlan::Degrees(star)) = bgp.star_plan(&pats, 3) else {
                panic!("expected dense degree columns");
            };
            assert!(star.columns.is_empty());
            assert_eq!(
                star.count(&snap, &|| {}),
                (expected.len() as u64, expected.len() as u64)
            );
            for distinct in [true, false] {
                assert_eq!(
                    star.project(&snap, distinct, &|| {}, |_, _, _| unreachable!()),
                    expected
                );
            }
        }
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
    fn probe_heavy_edges_only_after_aligning_sparse_subjects() {
        let n = PAR_STAR_MIN_CANDIDATES as u64;
        let mut triples = Vec::new();
        let mut expected = Vec::new();
        let mut squared = 0;
        for i in 1..=n {
            triples.push([i * 3, 100, 1]);
            triples.push([i * 2, 101, 1]);
            triples.push([i, 103, 1]);
            if i % 7 == 0 {
                continue;
            }
            let degree = if i == 1 { 300 } else { 5 };
            for o in 1..=degree {
                triples.push([i * 6, 102, o]);
            }
            if i * 3 <= n {
                expected.resize(expected.len() + degree as usize, TermId(i * 6));
                squared += degree * degree;
            }
        }
        triples.extend((2..=256).map(|o| [1, 103, o]));
        let snap = Triples::new(&triples);
        let bgp = Bgp {
            w: 5,
            ..join(&snap)
        };
        let mut patterns = vec![outgoing(102, 2), outgoing(101, 1), outgoing(100, 0)];
        let Some(StarPlan::Degrees(mut star)) = bgp.star_plan(&patterns, 3) else {
            panic!("expected hybrid star")
        };
        assert_eq!(star.columns.len(), 2);
        assert_eq!(star.probes, [(TermId(102), 1)]);
        // A single probe chunk must remain interruptible after it starts.
        star.len = PAR_STAR_CHUNK;
        let interrupt = crate::Interrupt::new();
        let stop = catch_unwind(AssertUnwindSafe(|| {
            star.count(&snap, &|| {
                interrupt.check();
                interrupt.cancel();
            })
        }));
        assert!(stop.unwrap_err().is::<crate::Interrupted>());
        assert_eq!(bgp.project_star_center(&patterns, 3, false), expected);
        let count = expected.len() as u64;
        let prefix = expected.partition_point(|s| s.0 <= n) as u64;
        expected.dedup();
        assert_eq!(bgp.project_star_center(&patterns, 3, true), expected);
        assert_eq!(bgp.count_star(&patterns, 3), (count, expected.len() as u64));
        patterns.push(outgoing(102, 4));
        assert_eq!(
            bgp.count_star(&patterns, 3),
            (squared, expected.len() as u64)
        );
        assert_eq!(bgp.project_star_center(&patterns, 3, true), expected);
        // A single oversized run in a small predicate can be probed too.
        patterns[3] = outgoing(103, 4);
        let Some(StarPlan::Degrees(star)) = bgp.star_plan(&patterns, 3) else {
            panic!("expected hybrid star")
        };
        assert_eq!(star.probes, [(TermId(103), 1), (TermId(102), 1)]);
        assert_eq!(bgp.count_star(&patterns, 3).0, prefix);
    }

    #[test]
    fn skewed_star_matches_materialized_join_with_late_selectivity() {
        let mut seed = 0x637a_19a8_8e10_0445u64;
        let mut random = |n: u64| {
            seed ^= seed << 13;
            seed ^= seed >> 7;
            seed ^= seed << 17;
            seed % n
        };
        let n = PAR_STAR_MIN_CANDIDATES as u64;
        let mut triples = Vec::new();
        for i in 0..n {
            let s = u64::MAX - 3 * (n - i - 1);
            // Two independent smaller edges overlap over a sparse domain.
            let a = [0, 1, 1, 2, 2][random(5) as usize];
            let b = [0, 1, 1, 2, 2][random(5) as usize];
            let c = 5 + random(3);
            let d = if i > n * 7 / 8 { random(3) } else { 0 };
            for (p, degree) in [(100, a), (101, b), (102, c), (103, d)] {
                triples.extend((1..=degree).map(|o| [s, p, o]));
            }
        }
        // The largest edge rejects nearly every subject after the first
        // probe succeeded. Its high-degree subject is outside the overlap.
        triples.extend((1..=8 * n).map(|o| [1, 103, o]));
        let snap = Triples::new(&triples);
        let bgp = Bgp {
            w: 6,
            ..join(&snap)
        };
        for extra in [100, 102, 103] {
            let patterns = [
                outgoing(103, 0),
                outgoing(101, 1),
                outgoing(102, 2),
                outgoing(100, 4),
                outgoing(extra, 5),
            ];
            let Some(StarPlan::Degrees(star)) = bgp.star_plan(&patterns, 3) else {
                panic!("expected hybrid plan")
            };
            assert_eq!(star.columns.len(), 2);
            assert_eq!(
                star.probes,
                [
                    (TermId(102), 1 + usize::from(extra == 102)),
                    (TermId(103), 1 + usize::from(extra == 103))
                ]
            );
            // Fully enumerate the ordinary join, applying the most selective
            // edge early to keep the reference intermediate small.
            let rows = bgp.eval_order(
                &patterns,
                &[3, 0, 1, 2, 4],
                vec![crate::UNBOUND; 6],
                &mut |_, _, _| {},
                None,
            );
            let mut bag: Vec<_> = rows.as_chunks::<6>().0.iter().map(|r| r[3]).collect();
            bag.sort_unstable();
            assert!(!bag.is_empty());
            let count = bag.len() as u64;
            assert_eq!(
                star.project(&snap, false, &|| {}, |out, s, n| bgp
                    .append_center(out, s, n)),
                bag
            );
            bag.dedup();
            assert_eq!(
                star.project(&snap, true, &|| {}, |_, _, _| unreachable!()),
                bag
            );
            assert_eq!(star.count(&snap, &|| {}), (count, bag.len() as u64));
        }
    }

    #[test]
    fn a_missing_probe_annuls_even_an_overflowing_partial_product() {
        let triples = (1..=5000).map(|o| [1, 102, o]).collect::<Vec<_>>();
        let snap = Triples::new(&triples);
        let mut star = Star {
            columns: vec![(
                Column {
                    first: TermId(1),
                    len: 1,
                    degrees: vec![255],
                },
                5,
            )],
            probes: vec![(TermId(102), 2), (TermId(103), 1)],
            first: TermId(1),
            len: 1,
        };
        assert_eq!(star.count(&snap, &|| {}), (0, 0));
        star.probes.pop();
        assert_eq!(
            star.project(&snap, true, &|| {}, |_, _, _| unreachable!()),
            [TermId(1)]
        );
        let err = catch_unwind(AssertUnwindSafe(|| star.count(&snap, &|| {})));
        assert!(err.unwrap_err().is::<crate::StorageFailure>());
    }

    #[test]
    fn runs_cross_batch_boundaries_and_scan_errors_abort() {
        let batch = |s: &[u64]| {
            let values: Vec<_> = s.iter().copied().map(TermId).collect();
            Ok(TripleBatch {
                cols: [values.clone(), values.clone(), values],
            })
        };
        let dense = [batch(&[10, 11]), batch(&[]), batch(&[12, 13])];
        let column = Column::scan(TermId(10), 4, None, dense.into_iter(), || {}).unwrap();
        assert_eq!(column.len, 4);
        assert!(column.degrees.is_empty());
        let late = [batch(&[10, 11]), batch(&[11, 13]), batch(&[14])];
        let column = Column::scan(TermId(10), 5, None, late.into_iter(), || {}).unwrap();
        assert_eq!(column.degrees, [1, 2, 0, 1, 1]);
        let middle = [batch(&[10, 11, 11, 13])];
        let column = Column::scan(TermId(10), 4, None, middle.into_iter(), || {}).unwrap();
        assert_eq!(column.degrees, [1, 2, 0, 1]);
        assert!(!TermId(u64::MAX).continues(1, &[TermId(0)]));
        assert!(!TermId(u64::MAX).continues(0, &[TermId(u64::MAX), TermId(0)]));
        let split = [batch(&[10, 10]), batch(&[]), batch(&[10, 12])];
        let column = Column::scan(TermId(10), 4, None, split.into_iter(), || {}).unwrap();
        assert_eq!(column.degrees, [3, 0, 1]);
        let interrupt = crate::Interrupt::new();
        let split = [batch(&[10, 10]), batch(&[10, 12])];
        let stop = catch_unwind(AssertUnwindSafe(|| {
            Column::scan(TermId(10), 4, None, split.into_iter(), || {
                interrupt.check();
                interrupt.cancel();
            });
        }));
        assert!(stop.unwrap_err().is::<crate::Interrupted>());
        let bad = [batch(&[10]), Err(StorageError::other("test read error"))];
        let err = catch_unwind(AssertUnwindSafe(|| {
            Column::scan(TermId(10), 2, None, bad.into_iter(), || {});
        }));
        assert!(err.unwrap_err().is::<crate::StorageFailure>());
    }

    #[test]
    fn sum_overflow_is_reported_and_distinct_still_works() {
        let snap = Triples::new(&[]);
        let bgp = join(&snap);
        let column = Column {
            first: TermId(1),
            len: 2,
            degrees: vec![255; 2],
        };
        let star = Star {
            columns: vec![(column, 8)],
            probes: Vec::new(),
            first: TermId(1),
            len: 2,
        };
        let project = |distinct| {
            star.project(&snap, distinct, &|| {}, |out, s, n| {
                bgp.append_center(out, s, n)
            })
        };
        assert_eq!(project(true), [TermId(1), TermId(2)]);
        assert!(
            catch_unwind(AssertUnwindSafe(|| star.count(&snap, &|| {})))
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
