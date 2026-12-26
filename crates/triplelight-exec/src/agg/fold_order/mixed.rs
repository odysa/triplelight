//! Mixed join seeds need a proof covering the whole fold. Rejecting one
//! run after changing a preceding run can itself change floating sums.
use super::{
    Ctx, GraphPattern, NamedNodePattern, Row, Seeds, Snapshot, Subject, TermId, TermPattern,
    TriplePattern, UNBOUND, impure, stable_filter, value_id,
};
use std::cmp::Ordering;

// A fixed-size conservative membership test. A single bound value is
// exact. Hash collisions between values in the interval only decline work.
#[derive(Clone, Copy)]
struct BoundObjects {
    low: TermId,
    high: TermId,
    bits: u64,
}

impl BoundObjects {
    fn bit(id: TermId) -> u64 {
        1 << (id.0.wrapping_mul(0x9e37_79b9_7f4a_7c15) >> 58)
    }

    fn add(&mut self, id: TermId) {
        self.low = self.low.min(id);
        self.high = self.high.max(id);
        self.bits |= Self::bit(id);
    }

    fn may_contain(self, id: TermId) -> bool {
        self.low <= id && id <= self.high && self.bits & Self::bit(id) != 0
    }
}

#[derive(Clone, Copy)]
enum Source {
    // Each surviving subject belongs to exactly one seed. This remains
    // true after a stable filter removes some objects or whole subjects.
    Ordered(Ordering),
    // Otherwise require complete object prefixes in the active graph.
    Indexed {
        predicate: TermId,
        fixed: Option<TermId>,
    },
}

#[derive(Clone, Copy)]
pub(super) struct Plan {
    source: Source,
    bound: Option<BoundObjects>,
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Only one VALUES input and one mandatory star can contribute. A
    /// second algebra arm or a join through another object can carry
    /// independent changes in encounter order.
    pub(super) fn mixed_source(&self, mut p: &GraphPattern) -> bool {
        let mut values = false;
        let patterns = loop {
            p = match p {
                GraphPattern::Filter { inner, expr } if stable_filter(expr) => inner,
                GraphPattern::Extend {
                    inner, expression, ..
                } if !impure(expression) => inner,
                GraphPattern::Project { inner, .. }
                | GraphPattern::Distinct { inner }
                | GraphPattern::Reduced { inner }
                | GraphPattern::Graph {
                    name: NamedNodePattern::NamedNode(_),
                    inner,
                } => inner,
                GraphPattern::Join { left, right }
                    if !values && matches!(left.as_ref(), GraphPattern::Values { .. }) =>
                {
                    values = true;
                    right
                }
                GraphPattern::Bgp { patterns } if values && patterns.len() > 1 => break patterns,
                _ => return false,
            };
        };
        // A collision on a wide query conservatively declines a star.
        // No variable-sized scratch or quadratic pairwise comparisons.
        let center = &patterns[0].subject;
        let mut used = 0u128;
        for pattern in patterns {
            self.check();
            if &pattern.subject != center
                || !matches!(pattern.predicate, NamedNodePattern::NamedNode(_))
            {
                return false;
            }
            match &pattern.object {
                TermPattern::NamedNode(_) | TermPattern::Literal(_) => {}
                TermPattern::Variable(v) if &pattern.object != center => {
                    let bit = 1u128 << (self.var(v) % u128::BITS as usize);
                    if used & bit != 0 {
                        return false;
                    }
                    used |= bit;
                }
                _ => return false,
            }
        }
        true
    }

    pub(super) fn join_seeds(
        &self,
        seeds: &[Row],
        object: usize,
        subject: Subject,
        pattern: &TriplePattern,
        allow_mixed: bool,
    ) -> Option<Seeds> {
        let mut poll = self.fold_poll();
        let mut identical = true;
        let mut free = false;
        let mut bound = None;
        let mut direction = None;
        let mut monotonic = true;
        let mut previous = None;
        for seed in seeds {
            poll();
            identical &= seed == &seeds[0];
            if !allow_mixed && !identical {
                return None;
            }
            let id = seed[object];
            if id == UNBOUND {
                free = true;
            } else if !allow_mixed {
                return None;
            } else {
                bound
                    .get_or_insert(BoundObjects {
                        low: id,
                        high: id,
                        bits: 0,
                    })
                    .add(id);
            }
            if monotonic && let Some(key) = subject.id(seed) {
                monotonic = key != UNBOUND;
                if let Some(prior) = previous.replace(key) {
                    let step = key.cmp(&prior);
                    monotonic &= step != Ordering::Equal && *direction.get_or_insert(step) == step;
                }
            }
        }
        if !free {
            return None;
        }
        if identical {
            return Some(Seeds::Identical(seeds.len()));
        }
        let source = if monotonic
            && bound.is_none()
            && let Some(direction) = direction
        {
            Source::Ordered(direction)
        } else {
            let NamedNodePattern::NamedNode(p) = &pattern.predicate else {
                return None;
            };
            let predicate = self.lookup(&p.clone().into())?;
            let fixed = match &pattern.subject {
                TermPattern::NamedNode(s) => Some(self.lookup(&s.clone().into())?),
                _ => None,
            };
            Source::Indexed { predicate, fixed }
        };
        Some(Seeds::Mixed(Plan { source, bound }))
    }
}

impl Plan {
    /// Every target supplied by VALUES keeps its exact ID if it survives
    /// this mandatory BGP. Check the emitted rows before any index lookup.
    /// Keep only the preceding subject's degree, never a per-run buffer.
    pub(super) fn verify<T>(
        self,
        mut rows: &mut [T],
        stride: usize,
        object: usize,
        subject: Subject,
        read: &impl Fn(&mut [T]) -> &mut [TermId],
        poll: &mut impl FnMut(),
        mut degree: impl FnMut(TermId, TermId) -> Option<u64>,
    ) -> bool {
        if let Some(bound) = self.bound
            && rows.chunks_exact_mut(stride).any(|r| {
                poll();
                bound.may_contain(read(r)[object])
            })
        {
            return false;
        }
        let mut previous = None;
        let mut cached = None;
        let mut needed = false;
        while !rows.is_empty() {
            let (n, width) = subject.inspect(rows, stride, object, true, read, poll);
            let Some(width) = width else { return false };
            let (run, rest) = rows.split_at_mut(n * stride);
            rows = rest;
            let key = subject.id(read(&mut run[..stride]));
            if let Source::Ordered(direction) = self.source {
                let Some(current) = key else { return false };
                if let Some(prior) = previous.replace(current)
                    && prior != current
                    && current.cmp(&prior) != direction
                {
                    return false;
                }
            }
            if n == width
                || !run.chunks_exact_mut(width * stride).any(|r| {
                    poll();
                    value_id::valid(read(&mut r[..stride])[object])
                })
            {
                continue;
            }
            if let Source::Indexed { predicate, fixed } = self.source {
                let Some(key) = key.or(fixed) else {
                    return false;
                };
                if cached.is_none_or(|(prior, _)| prior != key) {
                    let Some(size) = degree(predicate, key) else {
                        return false;
                    };
                    cached = Some((key, size));
                }
                if cached != Some((key, (n / width) as u64)) {
                    return false;
                }
            }
            needed = true;
        }
        needed
    }
}
