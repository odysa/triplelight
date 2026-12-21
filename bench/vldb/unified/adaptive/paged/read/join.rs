//! Read the two anchor covers together. Keep a middle candidate
//! already opened for its anchors, or defer an entire untouched
//! subtree. Exact endpoint sets decide its fate in the second phase.
use super::{
    deferred::{Anchors, Join, Middle, Pending},
    Archive, Entry, Relation, Traffic,
};
use crate::contract::{Index, Triple, Work};
use std::{
    io::{self, Read, Seek},
    ops::Range,
};

#[derive(Clone, Copy)]
pub(crate) enum Witnesses {
    All,
    SeparateAnchor,
}

struct Forest {
    subject: u64,
    separate: bool,
    predicates: Triple,
    roots: [Vec<u64>; 2],
}

impl Anchors for Forest {
    fn anchor(&self, e: Entry) -> bool {
        let [p, _, r] = self.predicates;
        e.contains(0, self.subject) && (e.contains(1, p) || e.contains(1, r))
    }

    fn possible(&self, e: Entry) -> bool {
        e.contains(1, self.predicates[1])
    }
    fn extract(&mut self, entry: Entry, leaf: &Relation, w: &mut Work) -> bool {
        let [p, q, r] = self.predicates;
        for (i, predicate) in [p, r].into_iter().enumerate() {
            if (i == 1 && p == r) || !entry.contains(1, predicate) {
                continue;
            }
            let out = &mut self.roots[i];
            let before = out.len();
            leaf.visit(
                [0, 1, 2],
                &[self.subject, predicate],
                0,
                None,
                w,
                &mut |row| {
                    out.push(row[2]);
                    true
                },
            );
            w.buffered += (out.len() - before) as u64;
        }
        entry.contains(1, q) && !(self.separate && entry.low[0] == entry.high[0])
    }
}
impl Forest {
    fn finish<R: Read + Seek>(
        self,
        pending: Pending,
        stats: Join,
        archive: &mut Archive<R>,
        t: &mut Traffic,
        emit: &mut dyn FnMut(u64, u64) -> bool,
    ) -> io::Result<Join> {
        let Self {
            mut roots,
            predicates: [p, q, r],
            subject,
            separate,
        } = self;
        for keys in &mut roots {
            keys.sort_unstable();
            t.local.sorted += keys.len() as u64;
            debug_assert!(keys.windows(2).all(|w| w[0] < w[1]));
        }
        let xs = &roots[0];
        let ys = &roots[usize::from(p != r)];
        if xs.is_empty() || ys.is_empty() {
            return Ok(stats);
        }
        let mut join = Projection {
            q,
            xs,
            ys,
            counts: vec![0; ys.len()],
            omit: None,
            stats,
        };
        if separate {
            join.separate(subject, q == r);
        }
        t.local.buffered += ys.len() as u64;
        join.stats.reused = pending.evaluate(archive, &mut join, t)?;
        for (&y, n) in ys.iter().zip(join.counts) {
            if n != 0 && !emit(y, n) {
                break;
            }
        }
        Ok(join.stats)
    }
}

struct Projection<'a> {
    q: u64,
    xs: &'a [u64],
    ys: &'a [u64],
    counts: Vec<u64>,
    omit: Option<usize>,
    stats: Join,
}

impl Projection<'_> {
    /// When q is an anchor predicate, the entire q row of s has
    /// already been seen. Account for x=s exactly once if it belongs
    /// to X. All remaining local rectangles omit that source rank.
    fn separate(&mut self, s: u64, matches_target: bool) {
        self.stats.axis_checks += 1;
        let Ok(i) = self.xs.binary_search(&s) else {
            return;
        };
        self.omit = Some(i);
        if matches_target {
            self.counts.fill(1);
            self.stats.self_hits = self.ys.len() as u64;
        } else {
            let mut at = 0;
            for (&y, n) in self.ys.iter().zip(&mut self.counts) {
                while at < self.xs.len() && self.xs[at] < y {
                    at += 1;
                }
                if self.xs.get(at) == Some(&y) {
                    *n = 1;
                    self.stats.self_hits += 1;
                }
            }
        }
    }
}
impl Middle for Projection<'_> {
    fn accept(&mut self, e: Entry) -> bool {
        if !e.contains(1, self.q) {
            return false;
        }
        for (i, keys) in [(0, self.xs), (2, self.ys)] {
            self.stats.axis_checks += 1;
            let mut j = keys.partition_point(|v| *v < e.low[i]);
            if i == 0 && self.omit == Some(j) {
                j += 1;
            }
            if j == keys.len() || keys[j] > e.high[i] {
                return false;
            }
        }
        true
    }

    fn project(&mut self, e: Entry, leaf: &Relation, w: &mut Work) {
        if let Some(rectangle) = leaf.rectangle(self.q, w) {
            let span = |keys: &[u64], i: usize| -> Range<usize> {
                keys.partition_point(|v| *v < e.low[i])..keys.partition_point(|v| *v <= e.high[i])
            };
            let rows = span(self.xs, 0);
            let cols = span(self.ys, 2);
            self.stats.axis_checks += 4;
            self.stats.projected += 1;
            let mut add = |range: Range<usize>| {
                if !range.is_empty() {
                    rectangle.add(
                        &self.xs[range],
                        &self.ys[cols.clone()],
                        &mut self.counts[cols.clone()],
                        w,
                    );
                }
            };
            if let Some(i) = self.omit.filter(|i| rows.contains(i)) {
                add(rows.start..i);
                add(i + 1..rows.end);
            } else {
                add(rows);
            }
        }
    }
}

/// Emit (y, number of witnesses x) for (s,p,x),(x,q,y),(s,r,y)
/// in ascending y. A false return stops emission after evaluation.
pub(crate) fn endpoint_counts<R: Read + Seek>(
    archive: &mut Archive<R>,
    subject: u64,
    predicates: Triple,
    witnesses: Witnesses,
    t: &mut Traffic,
    emit: &mut dyn FnMut(u64, u64) -> bool,
) -> io::Result<Join> {
    if archive.root.rows == 0 {
        return Ok(Join::default());
    }
    let mut forest = Forest {
        subject,
        predicates,
        separate: matches!(witnesses, Witnesses::SeparateAnchor)
            && (predicates[1] == predicates[0] || predicates[1] == predicates[2]),
        roots: Default::default(),
    };
    let (pending, stats) = Pending::gather(archive, &mut forest, t)?;
    forest.finish(pending, stats, archive, t, emit)
}
