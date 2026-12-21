//! Read the two anchor covers together. Keep a middle candidate
//! already opened for its anchors, or defer an entire untouched
//! subtree. Exact endpoint sets decide its fate in the second phase.
use super::{Archive, Entry, Relation, Span, Traffic};
use crate::contract::{Index, Triple, Work};
use std::{
    io::{self, Read, Seek},
    ops::Range,
};

#[derive(Default)]
pub(crate) struct Join {
    pub(crate) anchor_leaves: u64,
    pub(crate) saved_leaves: u64,
    pub(crate) saved_bytes: u64,
    pub(crate) deferred: u64,
    pub(crate) reused: u64,
    pub(crate) projected: u64,
    pub(crate) axis_checks: u64,
}

#[derive(Clone, Copy)]
struct Region {
    entry: Entry,
    span: Span,
}

impl Entry {
    fn contains(&self, axis: usize, key: u64) -> bool {
        self.low[axis] <= key && key <= self.high[axis]
    }
}

struct Forest {
    subject: u64,
    predicates: Triple,
    roots: [Vec<u64>; 2],
    deferred: Vec<Region>,
    saved: Vec<(Entry, Relation)>,
    stats: Join,
}

impl Forest {
    fn anchor(&self, e: Entry) -> bool {
        let [p, _, r] = self.predicates;
        e.contains(0, self.subject) && (e.contains(1, p) || e.contains(1, r))
    }

    fn collect<R: Read + Seek>(
        &mut self,
        archive: &mut Archive<R>,
        region: Region,
        t: &mut Traffic,
    ) -> io::Result<()> {
        let Region { entry, span } = region;
        let [p, q, r] = self.predicates;
        if span.height != 0 {
            let children = archive.select(span, t, |entry, span| {
                (self.anchor(entry) || entry.contains(1, q)).then_some(Region { entry, span })
            })?;
            for child in children {
                if self.anchor(child.entry) {
                    self.collect(archive, child, t)?;
                } else {
                    self.deferred.push(child);
                    self.stats.deferred += 1;
                    t.local.buffered += 1;
                }
            }
            return Ok(());
        }
        let leaf = archive.leaf(span, t)?;
        self.stats.anchor_leaves += 1;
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
                &mut t.local,
                &mut |row| {
                    out.push(row[2]);
                    true
                },
            );
            t.local.buffered += (out.len() - before) as u64;
        }
        if entry.contains(1, q) {
            self.saved.push((entry, leaf));
            self.stats.saved_leaves += 1;
            self.stats.saved_bytes += span.bytes;
            t.local.buffered += 1;
        }
        Ok(())
    }

    fn finish<R: Read + Seek>(
        self,
        archive: &mut Archive<R>,
        t: &mut Traffic,
        emit: &mut dyn FnMut(u64, u64) -> bool,
    ) -> io::Result<Join> {
        let Self {
            mut roots,
            predicates: [p, q, r],
            saved,
            deferred,
            stats,
            ..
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
            stats,
        };
        t.local.buffered += ys.len() as u64;
        for (entry, leaf) in saved {
            if join.accept(entry) {
                join.stats.reused += 1;
                join.project(entry, leaf, &mut t.local);
            }
        }
        for region in deferred {
            if join.accept(region.entry) {
                join.visit(archive, region, t)?;
            }
        }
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
    stats: Join,
}

impl Projection<'_> {
    fn accept(&mut self, e: Entry) -> bool {
        if !e.contains(1, self.q) {
            return false;
        }
        for (i, keys) in [(0, self.xs), (2, self.ys)] {
            self.stats.axis_checks += 1;
            let j = keys.partition_point(|v| *v < e.low[i]);
            if j == keys.len() || keys[j] > e.high[i] {
                return false;
            }
        }
        true
    }

    fn project(&mut self, e: Entry, leaf: Relation, w: &mut Work) {
        if let Some(rectangle) = leaf.rectangle(self.q, w) {
            let span = |keys: &[u64], i: usize| -> Range<usize> {
                keys.partition_point(|v| *v < e.low[i])..keys.partition_point(|v| *v <= e.high[i])
            };
            let rows = span(self.xs, 0);
            let cols = span(self.ys, 2);
            self.stats.axis_checks += 4;
            self.stats.projected += 1;
            rectangle.add(
                &self.xs[rows],
                &self.ys[cols.clone()],
                &mut self.counts[cols],
                w,
            );
        }
    }

    fn visit<R: Read + Seek>(
        &mut self,
        archive: &mut Archive<R>,
        region: Region,
        t: &mut Traffic,
    ) -> io::Result<()> {
        if region.span.height == 0 {
            let leaf = archive.leaf(region.span, t)?;
            self.project(region.entry, leaf, &mut t.local);
        } else {
            let children = archive.select(region.span, t, |entry, span| {
                self.accept(entry).then_some(Region { entry, span })
            })?;
            for child in children {
                self.visit(archive, child, t)?;
            }
        }
        Ok(())
    }
}

/// Emit (y, number of witnesses x) for (s,p,x),(x,q,y),(s,r,y)
/// in ascending y. A false return stops emission after evaluation.
pub(crate) fn endpoint_counts<R: Read + Seek>(
    archive: &mut Archive<R>,
    subject: u64,
    predicates: Triple,
    t: &mut Traffic,
    emit: &mut dyn FnMut(u64, u64) -> bool,
) -> io::Result<Join> {
    if archive.root.rows == 0 {
        return Ok(Join::default());
    }
    let mut forest = Forest {
        subject,
        predicates,
        roots: Default::default(),
        deferred: Vec::new(),
        saved: Vec::new(),
        stats: Join::default(),
    };
    let root = Region {
        span: archive.root,
        entry: Entry {
            bytes: archive.root.bytes,
            low: [0; 3],
            high: [u64::MAX; 3],
        },
    };
    forest.collect(archive, root, t)?;
    forest.finish(archive, t, emit)
}
