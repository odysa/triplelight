//! A pure predicate strip has three possible coordinate systems.
//! Fit the ranked relation once and commit its storage only after
//! the parent decides which endpoint, if any, owns a label page.
use crate::adaptive::{
    matrix::{Assignment, LIMIT},
    Matrix, Part, Relation, Strategy,
};
use crate::contract::Triple;

pub(in crate::adaptive) fn coordinates(
    edges: impl Clone + ExactSizeIterator<Item = [u64; 2]>,
) -> ([Vec<u64>; 2], Vec<[u32; 2]>) {
    let mut columns: Vec<_> = edges.clone().map(|e| e[1]).collect();
    columns.sort_unstable();
    columns.dedup();
    let mut rows = Vec::new();
    let mut pairs = Vec::with_capacity(edges.len());
    for [s, o] in edges {
        if rows.last() != Some(&s) {
            rows.push(s);
        }
        let j = columns.binary_search(&o).unwrap();
        pairs.push([(rows.len() - 1) as u32, j as u32]);
    }
    ([rows, columns], pairs)
}

pub(crate) struct Projection {
    predicate: u64,
    labels: [Vec<u64>; 2],
    pairs: Vec<[u32; 2]>,
    assignment: Assignment,
    credits: [usize; 2],
}

impl Projection {
    /// Input has passed the archive's strictly ascending SPO check.
    /// Certify all offers under the policy that will own the strip.
    pub(crate) fn prepare(strip: &[Triple], strategy: Strategy) -> Option<Self> {
        if strategy.local_only() {
            return None;
        }
        let order = strategy.occurrence_order()?;
        let predicate = strip.first()?[1];
        if strip.len() > LIMIT || strip.iter().any(|r| r[1] != predicate) {
            return None;
        }
        let (labels, pairs) = coordinates(strip.iter().map(|&[s, _, o]| [s, o]));
        let assignment = Assignment::fit(labels.each_ref().map(Vec::len), &pairs, order);
        let credits = assignment.credits(&labels);
        Some(Self {
            predicate,
            labels,
            pairs,
            assignment,
            credits,
        })
    }

    /// The labels migrate together. Credit includes any change in the
    /// best matrix representation, including who carries occurrences.
    pub(crate) fn offer(&self, side: usize) -> (&[u64], usize) {
        (&self.labels[side], self.credits[side])
    }

    pub(crate) fn finish(mut self, side: Option<usize>) -> Relation {
        if let Some(side) = side {
            for (i, id) in self.labels[side].iter_mut().enumerate() {
                *id = i as u64;
            }
        }
        let (axes, grid) = self.assignment.encode(&self.labels, &self.pairs);
        let count = self.pairs.len();
        Relation {
            parts: vec![Part {
                predicate: self.predicate,
                count,
                axes,
                grid: Matrix::Positions(grid),
            }],
            fragmented: false,
            routes: None,
            count: count as u64,
        }
    }
}
