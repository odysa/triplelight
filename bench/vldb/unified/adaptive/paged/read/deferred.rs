//! One physical traversal for the single-query and batched operators.
//! Anchor extraction owns no file state. The second phase receives
//! disjoint saved leaves and unopened subtrees through a consuming API.
use super::{Archive, Entry, Relation, Span, Traffic};
use crate::contract::Work;
use std::io::{self, Read, Seek};

#[derive(Default)]
pub(crate) struct Join {
    pub(crate) anchor_leaves: u64,
    pub(crate) saved_leaves: u64,
    pub(crate) saved_bytes: u64,
    pub(crate) deferred: u64,
    pub(crate) reused: u64,
    pub(crate) projected: u64,
    pub(crate) axis_checks: u64,
    pub(crate) self_hits: u64,
}

impl Entry {
    pub(super) fn contains(&self, axis: usize, key: u64) -> bool {
        self.low[axis] <= key && key <= self.high[axis]
    }
}

pub(super) trait Anchors {
    fn anchor(&self, entry: Entry) -> bool;
    fn possible(&self, entry: Entry) -> bool;
    fn extract(&mut self, entry: Entry, leaf: &Relation, w: &mut Work) -> bool;
}

pub(super) trait Middle {
    fn accept(&mut self, entry: Entry) -> bool;
    fn project(&mut self, entry: Entry, leaf: &Relation, w: &mut Work);
}

struct Region {
    entry: Entry,
    span: Span,
}

#[derive(Default)]
pub(super) struct Pending {
    saved: Vec<(Entry, Relation)>,
    deferred: Vec<Region>,
}

impl Pending {
    pub(super) fn gather<R: Read + Seek>(
        archive: &mut Archive<R>,
        stars: &mut impl Anchors,
        t: &mut Traffic,
    ) -> io::Result<(Self, Join)> {
        let mut pending = Self::default();
        let mut stats = Join::default();
        if archive.root.rows > 0 {
            let root = Region {
                span: archive.root,
                entry: Entry {
                    bytes: archive.root.bytes,
                    low: [0; 3],
                    high: [u64::MAX; 3],
                },
            };
            pending.collect(archive, root, stars, t, &mut stats)?;
        }
        stats.deferred = pending.deferred.len() as u64;
        stats.saved_leaves = pending.saved.len() as u64;
        t.local.buffered += stats.deferred + stats.saved_leaves;
        Ok((pending, stats))
    }

    fn collect<R: Read + Seek>(
        &mut self,
        archive: &mut Archive<R>,
        region: Region,
        stars: &mut impl Anchors,
        t: &mut Traffic,
        stats: &mut Join,
    ) -> io::Result<()> {
        let Region { entry, span } = region;
        if span.height == 0 {
            let leaf = archive.leaf(span, t)?;
            stats.anchor_leaves += 1;
            if stars.extract(entry, &leaf, &mut t.local) {
                self.saved.push((entry, leaf));
                stats.saved_bytes += span.bytes;
            }
        } else {
            let children = archive.select(span, t, |entry, span| {
                let hit = stars.anchor(entry);
                (hit || stars.possible(entry)).then_some((hit, Region { entry, span }))
            })?;
            for (hit, child) in children {
                if hit {
                    self.collect(archive, child, stars, t, stats)?;
                } else {
                    self.deferred.push(child);
                }
            }
        }
        Ok(())
    }

    pub(super) fn evaluate<R: Read + Seek>(
        self,
        archive: &mut Archive<R>,
        join: &mut impl Middle,
        t: &mut Traffic,
    ) -> io::Result<u64> {
        let mut reused = 0;
        for (entry, leaf) in self.saved {
            if join.accept(entry) {
                reused += 1;
                join.project(entry, &leaf, &mut t.local);
            }
        }
        for region in self.deferred {
            if join.accept(region.entry) {
                visit(archive, region, join, t)?;
            }
        }
        Ok(reused)
    }
}

fn visit<R: Read + Seek>(
    archive: &mut Archive<R>,
    region: Region,
    join: &mut impl Middle,
    t: &mut Traffic,
) -> io::Result<()> {
    if region.span.height == 0 {
        let leaf = archive.leaf(region.span, t)?;
        join.project(region.entry, &leaf, &mut t.local);
    } else {
        let children = archive.select(region.span, t, |entry, span| {
            join.accept(entry).then_some(Region { entry, span })
        })?;
        for child in children {
            visit(archive, child, join, t)?;
        }
    }
    Ok(())
}
