//! Positive paths over ordered endpoint classes. Sources and targets
//! are independent weighted bags. Every nonempty result rectangle has
//! one concrete interior path valid for all its source-target pairs.
mod budget;
mod frontier;
mod funded;
mod neighbors;
pub mod paired;
mod shared;
mod steps;
mod support;

use super::{Failure, Relation};
use crate::contract::Work;
use budget::Budget;
use frontier::{Frontier, Paths};
use std::ops::Range;
use support::{Demand, Targets};

pub use frontier::Search;
pub use neighbors::Exploration;
pub use shared::Reuse;
pub type Endpoint = (u64, u64);

#[derive(Default, Debug)]
pub struct Metrics {
    pub subject_classes: usize,
    pub object_classes: usize,
    pub search: Search,
    pub links: usize,
    pub reuse: Option<Reuse>,
    pub allocation_bound: usize,
}

#[derive(Debug)]
struct Hit {
    left: Range<usize>,
    right: Range<usize>,
    head: usize,
    trace: usize,
}

/// All slices are indexed in independently sorted positive-weight
/// occurrence arrays. Repeated IDs retain their separate weights.
#[derive(Default, Debug)]
pub struct Proof {
    left: Vec<Endpoint>,
    right: Vec<Endpoint>,
    hits: Vec<Hit>,
    paths: Paths,
    count: u128,
    metrics: Metrics,
}

pub struct Witness<'a> {
    proof: &'a Proof,
    hit: &'a Hit,
}
impl Proof {
    pub fn count(&self) -> u128 {
        self.count
    }
    pub fn sources(&self) -> &[Endpoint] {
        &self.left
    }
    pub fn targets(&self) -> &[Endpoint] {
        &self.right
    }
    pub fn metrics(&self) -> &Metrics {
        &self.metrics
    }
    /// Expand only on request. Rectangle-major expansion can put a
    /// later source before an earlier source's second target block.
    /// Replay the whole equal-source strip for each occurrence.
    pub fn visit_pairs(&self, mut emit: impl FnMut(usize, usize, Witness<'_>) -> bool) -> bool {
        for strip in self.hits.chunk_by(|a, b| a.left == b.left) {
            for i in strip[0].left.clone() {
                for hit in strip {
                    for j in hit.right.clone() {
                        if !emit(i, j, Witness { proof: self, hit }) {
                            return false;
                        }
                    }
                }
            }
        }
        true
    }

    /// Source classes in ascending order. Within each source class,
    /// target classes are also strictly increasing and disjoint.
    pub fn witnesses(&self) -> impl ExactSizeIterator<Item = Witness<'_>> {
        self.hits.iter().map(|hit| Witness { proof: self, hit })
    }
}

impl Witness<'_> {
    pub fn rectangle(&self) -> (Range<usize>, Range<usize>) {
        (self.hit.left.clone(), self.hit.right.clone())
    }
    pub fn terminal_head(&self) -> usize {
        self.hit.head
    }
    /// Append a positive path, ordered source to target, into caller
    /// storage. Out-of-rectangle indices leave that storage unchanged.
    pub fn path(&self, source: usize, target: usize, out: &mut Vec<u64>) -> bool {
        if !self.hit.left.contains(&source) || !self.hit.right.contains(&target) {
            return false;
        }
        let begin = out.len();
        out.push(self.proof.right[target].0);
        self.proof.paths.reverse(self.hit.trace, out);
        out.push(self.proof.left[source].0);
        out[begin..].reverse();
        true
    }
}

fn evaluate(
    db: &Relation,
    p: u64,
    mode: Advance,
    sources: &[Endpoint],
    targets: &[Endpoint],
    budget: &mut Budget,
    w: &mut Work,
) -> Result<Proof, Failure> {
    let terms = db.predicate_terms(p, w);
    let left = Demand::group(
        sources,
        |s, emit, w| db.source_signature(&terms, s, emit, w),
        budget,
        w,
    )?;
    let right = Demand::group(
        targets,
        |o, emit, w| db.object_signature(p, o, emit, w),
        budget,
        w,
    )?;
    let mut proof = Proof::default();
    proof.metrics.subject_classes = left.len();
    proof.metrics.object_classes = right.len();
    let index = Targets::new(&right, budget, w)?;
    if index.active() > 0 && left.len() > 0 {
        let heads = db.incidence_dimensions()[0];
        let mut search = Frontier::new(heads, right.len(), budget)?;
        let mut projection = (mode == Advance::Shared)
            .then(|| shared::Projection::new(heads, terms.clone(), budget))
            .transpose()?;
        for i in 0..left.len() {
            let (a, weight) = left.block(i);
            search.explore(
                i,
                left.heads(i),
                &index,
                |h, emit, stats, budget, w| {
                    if let Some(cache) = projection.as_mut() {
                        cache.follow(db, h, i, emit, stats, budget, w)
                    } else {
                        db.head_links(
                            h,
                            &terms,
                            mode == Advance::Certified,
                            &mut |next, x| emit(next, x, budget),
                            stats,
                            w,
                        );
                        Ok(())
                    }
                },
                budget,
                w,
            )?;
            search.matches(&mut proof.paths, budget, |j, head, trace, budget| {
                let (b, factor) = right.block(j);
                let value = weight.checked_mul(factor).ok_or(Failure::Overflow)?;
                proof.count = proof.count.checked_add(value).ok_or(Failure::Overflow)?;
                budget.push(
                    &mut proof.hits,
                    Hit {
                        left: a.clone(),
                        right: b,
                        head,
                        trace,
                    },
                )
            })?;
        }
        proof.metrics.search = search.work;
        proof.metrics.reuse = projection.map(shared::Projection::finish);
    }
    proof.metrics.links = proof.paths.len();
    proof.left = left.take();
    proof.right = right.take();
    Ok(proof)
}

/// Certified jumps can skip whole constant-support intervals. The
/// literal traversal visits every candidate object in each active head.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Advance {
    Every,
    Certified,
    /// One terminal expansion per source class, sharing grammar
    /// intervals and terminal successors across the entire query.
    Shared,
}

impl Advance {
    /// Ordered p+ witnesses. No prefix of a failed result is published.
    /// The budget covers requested dynamic element storage, including
    /// the result and obsolete growth capacities. Caller buffers for
    /// expanded paths are separate.
    pub fn solve(
        self,
        relation: &Relation,
        p: u64,
        sources: &[Endpoint],
        targets: &[Endpoint],
        limit: usize,
        w: &mut Work,
    ) -> Result<Proof, Failure> {
        let mut budget = Budget::new(limit);
        let answer = evaluate(relation, p, self, sources, targets, &mut budget, w);
        let bound = budget.finish(w);
        answer.map(|mut proof| {
            proof.metrics.allocation_bound = bound;
            proof
        })
    }
}

#[cfg(test)]
mod tests;
