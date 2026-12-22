//! A resumable traversal of the repeated endpoints of the second
//! OPTIONAL. Each transition makes exactly one seek or degree lookup.
//! Distinct root and child IDs are enough to resume between two reads.
use super::{Chain, Mass, Metrics, Snapshot, TermId, Work, invalid, successor};

#[derive(Clone, Copy)]
struct Heavy {
    child: TermId,
    extra: Mass,
}

#[derive(Clone, Copy)]
enum Step {
    Owner(TermId),
    Degree(TermId),
    Parent(Heavy, TermId),
    Product {
        owner: Heavy,
        root: TermId,
        index: usize,
        weight: Mass,
    },
    Done,
}

pub(super) struct Reverse {
    step: Step,
    remaining: u64,
    sum: Mass,
}

impl Reverse {
    pub(super) fn new(total: u64) -> Self {
        Self {
            step: if total > 1 {
                Step::Owner(TermId(1))
            } else {
                Step::Done
            },
            remaining: total,
            sum: Mass::ZERO,
        }
    }

    /// Spend at most the cumulative allowance. Never publish a partial
    /// correction, even when the next call would close the last owner.
    pub(super) fn run<S: Snapshot + ?Sized>(
        &mut self,
        chain: &Chain<'_, S>,
        allowance: u128,
        work: &mut Work,
        metrics: &mut Metrics,
        check: &dyn Fn(),
    ) -> Option<Mass> {
        while !matches!(self.step, Step::Done) {
            if metrics.reverse == allowance {
                return None;
            }
            check();
            let before = work.probes();
            self.step = self.advance(chain, work, metrics);
            debug_assert_eq!(work.probes() - before, 1);
            metrics.reverse += 1;
        }
        Some(self.sum)
    }

    fn next_owner(&self, child: TermId) -> Step {
        if self.remaining == 0 {
            Step::Done
        } else {
            Step::Owner(successor(child).unwrap_or_else(|| invalid()))
        }
    }

    fn next_parent(&self, owner: Heavy, root: TermId) -> Step {
        match successor(root) {
            Some(lower) => Step::Parent(owner, lower),
            None => self.next_owner(owner.child),
        }
    }

    fn advance<S: Snapshot + ?Sized>(
        &mut self,
        chain: &Chain<'_, S>,
        work: &mut Work,
        metrics: &mut Metrics,
    ) -> Step {
        let star = &chain.star;
        let graph = star.graph;
        match self.step {
            Step::Owner(lower) => {
                let child = chain
                    .tail
                    .seek(graph, lower, work)
                    .unwrap_or_else(|| invalid());
                Step::Degree(child)
            }
            Step::Degree(child) => {
                let n = chain.tail.degree(graph, child, work);
                if n == 0 || n > self.remaining {
                    invalid()
                }
                self.remaining -= n;
                metrics.owners += 1;
                if n == 1 {
                    return self.next_owner(child);
                }
                metrics.heavy += 1;
                let owner = Heavy {
                    child,
                    extra: Mass::from(n - 1),
                };
                Step::Parent(owner, TermId(1))
            }
            Step::Parent(owner, lower) => {
                let Some(root) = chain.link.neighbor(graph, owner.child, lower, true, work) else {
                    return self.next_owner(owner.child);
                };
                metrics.parents += 1;
                Step::Product {
                    owner,
                    root,
                    index: 0,
                    weight: owner.extra,
                }
            }
            Step::Product {
                owner,
                root,
                index,
                weight,
            } => {
                // Private arms are separate singletons. Their zero
                // degrees pad to one. A zero required degree skips x.
                let d = if let Some(spoke) = star.mandatory.get(index) {
                    let n = spoke.degree(graph, root, work);
                    if n == 0 {
                        return self.next_parent(owner, root);
                    }
                    n
                } else {
                    star.optional[index - star.mandatory.len()]
                        .degree(graph, root, work)
                        .max(1)
                };
                let weight = weight.times(d.into());
                let index = index + 1;
                if index == star.mandatory.len() + star.optional.len() {
                    self.sum = self.sum.plus(weight);
                    metrics.qualifying += 1;
                    self.next_parent(owner, root)
                } else {
                    Step::Product {
                        owner,
                        root,
                        index,
                        weight,
                    }
                }
            }
            Step::Done => unreachable!("finished correction"),
        }
    }
}
