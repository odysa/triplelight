//! A rectangle is one incidence between a subject span and a PO span.
//! Each active span is interned once on its own axis.
mod chords;
mod flow;
mod geometry;
mod joint;
pub use joint::{Goal as JointGoal, Report as JointReport};
mod price;
use super::{grammar, incidence, invalid, run, Column, Relation, Routing, Shape, Spans};
use crate::contract::{Triple, Work};
use geometry::Tile;
pub use price::{Probe, Workload};
use std::cmp::Reverse;
use std::collections::{BTreeMap, BinaryHeap};
use std::io;
use std::ops::Range;

#[derive(Clone, Copy, Debug)]
pub enum Cover {
    /// Adjacent labels sharing an entire list of incoming intervals.
    Classes,
    /// Merge each vertical interval independently across consecutive labels.
    Vertical,
    /// Transpose the geometry and merge along the subject axis.
    Horizontal,
    /// Build both orientations, taking vertical on an incidence tie.
    Best,
    /// Minimum rectangle count among disjoint fixed-order partitions.
    Minimum,
}

#[derive(Default, Debug)]
pub struct GeometryWork {
    pub runs: usize,
    pub incidences: usize,
    pub vertical_chords: usize,
    pub horizontal_chords: usize,
    pub conflicts: u128,
    pub nodes: usize,
    pub links: usize,
    pub flow: u128,
    pub savings: u128,
    pub phases: usize,
}

enum Target<'a> {
    Fixed(Cover),
    Priced(u32, Workload<'a>),
}

fn key(span: &Range<usize>) -> (usize, Reverse<usize>) {
    (span.start, Reverse(span.end))
}

fn intern(tiles: &[Tile], axis: usize) -> (Spans, Vec<usize>, usize) {
    let mut spans: Vec<_> = tiles.iter().map(|tile| key(&tile[axis])).collect();
    spans.sort_unstable();
    spans.dedup();
    let (starts, lengths): (Vec<_>, Vec<_>) = spans
        .iter()
        .map(|&(a, Reverse(b))| (a as u64, (b - a) as u64))
        .unzip();
    let index = Spans::build(&starts, &lengths);
    let ids = tiles
        .iter()
        .map(|t| spans.binary_search(&key(&t[axis])).unwrap())
        .collect();
    (index, ids, spans.len())
}

impl Relation {
    pub fn rectangles(sorted: &[Triple], cover: Cover, routing: Routing) -> Self {
        Self::audited_rectangles(sorted, cover, routing).0
    }

    pub fn audited_rectangles(
        sorted: &[Triple],
        cover: Cover,
        routing: Routing,
    ) -> (Self, GeometryWork) {
        Self::tile(sorted, routing, Target::Fixed(cover))
    }

    /// Minimize coefficient * number of rectangles plus the weighted
    /// number of rectangles touched by one direction of range probes.
    pub fn weighted_rectangles(
        sorted: &[Triple],
        routing: Routing,
        coefficient: u32,
        workload: Workload<'_>,
    ) -> (Self, GeometryWork) {
        Self::tile(sorted, routing, Target::Priced(coefficient, workload))
    }

    /// Minimize the combined loss on admitted components. A nonzero
    /// objective gap is exposed when a component exceeds the transfer
    /// allowance. None indicates an unrepresentable arithmetic bound.
    pub fn joint_rectangles(
        sorted: &[Triple],
        routing: Routing,
        goal: JointGoal<'_>,
    ) -> Option<(Self, JointReport)> {
        let (subjects, labels, tiles, report) = joint::solve(sorted, goal)?;
        Some((Self::from_tiles(&subjects, labels, tiles, routing), report))
    }

    fn tile(sorted: &[Triple], routing: Routing, target: Target<'_>) -> (Self, GeometryWork) {
        let (subjects, rules) = grammar::factorize(sorted, Shape::Runs);
        let mut work = GeometryWork::default();
        let (labels, tiles) = geometry::partition(rules, &subjects, target, &mut work);
        work.incidences = tiles.len();
        (Self::from_tiles(&subjects, labels, tiles, routing), work)
    }

    fn from_tiles(
        subjects: &[u64],
        labels: Vec<[u64; 2]>,
        tiles: Vec<Tile>,
        routing: Routing,
    ) -> Self {
        let total = tiles
            .iter()
            .map(|[s, t]| s.len() as u64 * t.len() as u64)
            .sum();
        let (ranges, heads, n) = intern(&tiles, 0);
        let (receivers, groups, _) = intern(&tiles, 1);
        drop(tiles);
        let count = heads.len();
        let mut offsets = vec![0u64; n + 1];
        for &h in &heads {
            offsets[h + 1] += 1;
        }
        for i in 1..offsets.len() {
            offsets[i] += offsets[i - 1];
        }
        let by_subject = Column::increasing(&offsets);
        let mut pairs: Vec<_> = groups.into_iter().zip(heads).collect();
        pairs.sort_unstable();
        let mut mapping = incidence::Builder::new(routing, count);
        let mut starts = Vec::new();
        for (post, (g, h)) in pairs.into_iter().enumerate() {
            if g == starts.len() {
                starts.push(post as u64);
            }
            mapping.connect(post, h, offsets[h] as usize, g);
            offsets[h] += 1;
        }
        starts.push(count as u64);
        let mut reversed: Vec<_> = (0..labels.len() as u64).collect();
        reversed.sort_unstable_by_key(|&t| {
            let [p, o] = labels[t as usize];
            [o, p]
        });
        let (p, o): (Vec<_>, Vec<_>) = labels.into_iter().map(|[p, o]| (p, o)).unzip();
        Self {
            layout: Default::default(),
            total,
            subjects: Column::increasing(subjects),
            ranges,
            receivers,
            p: Column::new(&p).into(),
            o: Column::new(&o),
            by_label: Column::increasing(&starts),
            mapping: mapping.finish(),
            by_subject,
            reversed: Column::new(&reversed),
        }
    }

    /// When label spans overlap, even distinct receiver lists may include
    /// the same RDF edge. Check simultaneously active label intervals.
    pub(super) fn disjoint(&self, w: &mut Work) -> io::Result<()> {
        let mut active = BTreeMap::new();
        let mut expiry = BinaryHeap::new();
        for h in 0..self.heads() {
            let rows = self.ranges.span(h, w);
            while let Some(&Reverse((end, col))) = expiry.peek() {
                if end > rows.start {
                    break;
                }
                expiry.pop();
                active.remove(&col);
            }
            for slot in run(&self.by_subject, h, w) {
                let g = self.local_label(slot, w);
                let labels = self.receivers.span(g, w);
                if active
                    .range(..labels.end)
                    .next_back()
                    .is_some_and(|(_, &end)| end > labels.start)
                {
                    return Err(invalid());
                }
                active.insert(labels.start, labels.end);
                expiry.push(Reverse((rows.end, labels.start)));
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::contract::Index;

    #[test]
    fn saving_a_single_incidence_can_enable_a_whole_directory() {
        for k in 6..=16 {
            let n = 1usize << k;
            let rows: Vec<_> = (0..n as u64).map(|t| [t.saturating_sub(1), 0, t]).collect();
            let baseline = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
            let db = Relation::rectangles(&rows, Cover::Minimum, Routing::Reverse);
            assert_eq!(baseline.mapping.len(), n);
            assert_eq!(db.mapping.len(), n - 1);
            let mut image = Vec::new();
            baseline.write(&mut image).unwrap();
            assert_eq!(image.len(), 237 + (3 * n * k + n) / 8);
            image.clear();
            db.write(&mut image).unwrap();
            assert_eq!(image.len(), 288 + (4 * n * k + n) / 8);
            Relation::open(&image).unwrap();
        }
    }
}
