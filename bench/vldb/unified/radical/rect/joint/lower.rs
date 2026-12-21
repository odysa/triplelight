//! A simultaneous lower bound. A reflex vertex needs at least one
//! incident seam. Double-ended seams may cover two such obligations.
use super::super::{
    chords::{self, Chord},
    GeometryWork,
};
use super::Cell;
use std::collections::BTreeMap;

type Vertex = (usize, usize);
type Corner = BTreeMap<Vertex, u128>;

struct Segment {
    line: usize,
    start: usize,
    end: usize,
    first: u128,
    last: u128,
    cost: u128,
}

impl Segment {
    fn endpoints(&self, axis: usize) -> [Vertex; 2] {
        [self.start, self.end].map(|k| {
            if axis == 0 {
                (self.line, k)
            } else {
                (k, self.line)
            }
        })
    }

    /// A segment is a maximal consecutive sequence of occupied
    /// adjacency units. Keep endpoint prices and total cost separately.
    fn collect(input: &[Cell], axis: usize) -> Vec<Self> {
        let mut units: Vec<_> = input
            .iter()
            .filter(|cell| cell.price[axis].is_some())
            .collect();
        if axis == 0 {
            units.sort_unstable_by_key(|cell| (cell.point[1], cell.point[0]));
        }
        let mut out: Vec<Self> = Vec::new();
        for cell in units {
            let line = cell.point[1 - axis];
            let pos = cell.point[axis];
            let price = cell.price[axis].unwrap();
            if let Some(prev) = out.last_mut() {
                if prev.line == line && prev.end == pos {
                    prev.end += 1;
                    prev.last = price;
                    prev.cost += price;
                    continue;
                }
            }
            out.push(Self {
                line,
                start: pos,
                end: pos + 1,
                first: price,
                last: price,
                cost: price,
            });
        }
        out
    }

    fn candidates(
        segments: Vec<Self>,
        axis: usize,
        alpha: u128,
        reflex: &Corner,
    ) -> (Vec<Chord>, Vec<u128>) {
        let mut chords = Vec::new();
        let mut price = Vec::new();
        for segment in segments {
            let [a, b] = segment.endpoints(axis);
            if let (Some(&left), Some(&right)) = (reflex.get(&a), reflex.get(&b)) {
                chords.push((segment.line, segment.start, segment.end));
                price.push((alpha + left + right).saturating_sub(segment.cost));
            }
        }
        (chords, price)
    }
}

/// Segment endpoints coincide on both axes exactly at reflex vertices.
/// This avoids testing empty quadrants or scanning a dense bitmap.
fn reflex(vertical: &[Segment], horizontal: &[Segment]) -> Corner {
    let mut candidates = Corner::new();
    for v in vertical {
        let [a, b] = v.endpoints(0);
        candidates.insert(a, v.first);
        candidates.insert(b, v.last);
    }
    let mut out = Corner::new();
    for h in horizontal {
        let [a, b] = h.endpoints(1);
        for (pos, price) in [(a, h.first), (b, h.last)] {
            if let Some(&v) = candidates.get(&pos) {
                out.insert(pos, price.min(v));
            }
        }
    }
    out
}

pub(super) fn bound(input: &[Cell], alpha: u128) -> u128 {
    let vertical = Segment::collect(input, 0);
    let horizontal = Segment::collect(input, 1);
    let corners = reflex(&vertical, &horizontal);
    let occupied_pairs = input.iter().filter(|c| c.price[0].is_some()).count();
    let baseline = (input.len() + corners.len() - occupied_pairs - horizontal.len()) as u128
        * alpha
        + corners.values().sum::<u128>();
    let (v, vw) = Segment::candidates(vertical, 0, alpha, &corners);
    let (h, hw) = Segment::candidates(horizontal, 1, alpha, &corners);
    let mut report = GeometryWork::default();
    chords::weighted(&v, &h, &vw, &hw, &mut report);
    baseline - report.savings - hw.iter().sum::<u128>()
}
