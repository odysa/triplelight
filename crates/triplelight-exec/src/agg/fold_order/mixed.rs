//! Mixed join seeds need a proof covering the whole fold. Rejecting one
//! run after changing a preceding run can itself change floating sums.
mod overlap;
use super::{
    Ctx, Expression, GraphPattern, Mixing, NamedNodePattern, Row, Seeds, Snapshot, Subject, TermId,
    TermPattern, TriplePattern, UNBOUND, impure, poll_every_block, stable_filter, value_id,
};
use std::cmp::Ordering;

/// At most one leaf may influence a value or selection. This also
/// covers aliases and computed grouping keys lowered to Extend.
pub(super) fn unary(expr: &Expression) -> bool {
    super::sole_input(expr).is_some() && local(expr)
}

fn local(expr: &Expression) -> bool {
    !matches!(expr, Expression::Exists(_)) && expr.children().all(local)
}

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
    shape: Shape,
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// A filter directly above a join runs after the complete BGP.
    /// No input binding constrains the star. Only the aggregate leaf
    /// may change physical order: all sibling variables are proven IRIs.
    /// The verifier also requires a single emitted center and complete
    /// prefixes before the filter drops even one witness.
    pub(super) fn post_join_filter(&self, p: &GraphPattern, leaf: usize) -> bool {
        let GraphPattern::Filter { inner, expr } = p else {
            return false;
        };
        let GraphPattern::Join { left, right } = inner.as_ref() else {
            return false;
        };
        let GraphPattern::Values {
            variables,
            bindings,
        } = left.as_ref()
        else {
            return false;
        };
        let GraphPattern::Bgp { patterns } = right.as_ref() else {
            return false;
        };
        let [seed] = variables.as_slice() else {
            return false;
        };
        // Keep the existing Single and Identical proofs unchanged.
        let mut poll = poll_every_block(|| self.check());
        if !bindings.iter().skip(1).any(|b| {
            poll();
            b != &bindings[0]
        }) || self.data.get().is_some()
            || !local(expr)
            || !stable_filter(expr)
            || !self.mixed_source(inner)
        {
            return false;
        }
        for pattern in patterns {
            self.check();
            if matches!(&pattern.subject, TermPattern::Variable(v) if v == seed) {
                return false;
            }
            if let TermPattern::Variable(v) = &pattern.object {
                if v == seed {
                    return false;
                }
                if self.var(v) != leaf {
                    let NamedNodePattern::NamedNode(predicate) = &pattern.predicate else {
                        return false;
                    };
                    let mask = self
                        .lookup(&predicate.clone().into())
                        .and_then(|p| self.snap.object_tag_mask(p));
                    if mask != Some(1u16 << super::id_tag::IRI) {
                        return false;
                    }
                }
            }
        }
        true
    }

    /// Only one VALUES input and one mandatory star can contribute. A
    /// second algebra arm or a join through another object can carry
    /// independent changes in encounter order. DISTINCT and REDUCED
    /// may also remove a different witness from each expansion.
    pub(super) fn mixed_source(&self, mut p: &GraphPattern) -> bool {
        let mut values = false;
        let patterns = loop {
            p = match p {
                GraphPattern::Filter { inner, expr } if unary(expr) && stable_filter(expr) => inner,
                GraphPattern::Extend {
                    inner, expression, ..
                } if unary(expression) && !impure(expression) => inner,
                GraphPattern::Project { inner, .. }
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
        mixing: Mixing,
    ) -> Option<Seeds> {
        let allow_mixed = mixing != Mixing::Disabled;
        let mut poll = poll_every_block(|| self.check());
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
        let shape = match mixing {
            Mixing::Filtered => Shape::SingleCenter,
            Mixing::Plain if bound.is_some() => {
                overlap::Pattern::recognize(seeds, object).map_or(Shape::Disjoint, Shape::Overlap)
            }
            _ => Shape::Disjoint,
        };
        Some(Seeds::Mixed(Plan {
            source,
            bound,
            shape,
        }))
    }
}

#[derive(Clone, Copy)]
enum Shape {
    Disjoint,
    SingleCenter,
    Overlap(overlap::Pattern),
}

impl Plan {
    /// One admission decision covers every seed. Partial restoration can
    /// change an entire checked or floating-point aggregate.
    pub(super) fn restore<T, P: FnMut()>(
        self,
        mut rows: &mut [T],
        stride: usize,
        object: usize,
        subject: Subject,
        read: &impl Fn(&mut [T]) -> &mut [TermId],
        poll: &mut P,
        mut degree: impl FnMut(TermId, TermId) -> Option<u64>,
        mut rank: impl FnMut(&mut [T], usize, &mut P) -> Option<()>,
    ) {
        match self.shape {
            Shape::SingleCenter => {
                let mut first = None;
                for chunk in rows.chunks_exact_mut(stride) {
                    poll();
                    let center = subject.id(read(chunk));
                    if *first.get_or_insert(center) != center {
                        return;
                    }
                }
            }
            Shape::Overlap(pattern) => {
                let Source::Indexed { predicate, fixed } = self.source else {
                    return;
                };
                if let Some(layout) =
                    pattern.resolve(rows, stride, object, subject, read, poll, |s| {
                        degree(predicate, s.or(fixed)?)
                    })
                {
                    layout.restore(rows, stride, object, read, poll, rank);
                    return;
                }
            }
            Shape::Disjoint => {}
        }
        if !self.verify(rows, stride, object, subject, read, poll, degree) {
            return;
        }
        while !rows.is_empty() {
            let (n, width) = subject.inspect(rows, stride, object, true, read, poll);
            let (run, rest) = rows.split_at_mut(n * stride);
            if rank(run, width.expect("complete verified run"), poll).is_none() {
                return;
            }
            rows = rest;
        }
    }

    /// Every target supplied by VALUES keeps its exact ID if it survives
    /// this mandatory BGP. Check the emitted rows before any index lookup.
    /// Keep only the preceding subject's degree, never a per-run buffer.
    fn verify<T>(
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
            if n == width {
                // With no unique seed boundary this could be a
                // fragment of a larger prefix, not a single hit.
                if matches!(self.source, Source::Indexed { .. }) {
                    return false;
                }
                continue;
            }
            if !run.chunks_exact_mut(width * stride).any(|r| {
                poll();
                value_id::valid(read(&mut r[..stride])[object])
            }) {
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::model::id_tag;
    use std::panic::{AssertUnwindSafe, catch_unwind};

    type TestRow = [TermId; 3];

    fn row(key: u64, value: u64) -> TestRow {
        [
            TermId(key),
            TermId((id_tag::INLINE_INT << 60) | value),
            TermId(8),
        ]
    }

    fn indexed() -> Plan {
        Plan {
            source: Source::Indexed {
                predicate: TermId(9),
                fixed: None,
            },
            bound: None,
            shape: Shape::Disjoint,
        }
    }

    fn verify(
        plan: Plan,
        rows: &mut [TestRow],
        degree: impl FnMut(TermId, TermId) -> Option<u64>,
    ) -> bool {
        plan.verify(
            rows,
            1,
            1,
            Subject::Column(0),
            &|r| &mut r[0],
            &mut || {},
            degree,
        )
    }

    #[test]
    fn count_only_structurally_valid_inline_runs_and_cache_adjacent_subjects() {
        let mut rows = [
            row(1, 1),
            row(1, 2),
            row(1, 1),
            row(1, 2),
            row(2, 3),
            row(2, 4),
        ];
        let original = rows;
        let mut calls = Vec::new();
        assert!(verify(indexed(), &mut rows, |p, s| {
            calls.push((p, s));
            Some(2)
        }));
        assert_eq!(calls, [(TermId(9), TermId(1)), (TermId(9), TermId(2))]);
        assert!(!verify(indexed(), &mut rows, |_, _| None));
        assert!(!verify(indexed(), &mut rows, |_, s| Some(s.0 + 1)));
        assert_eq!(rows, original);
        let decline = |_: TermId, _: TermId| -> Option<u64> { panic!("unnecessary index access") };
        assert!(!verify(indexed(), &mut [], decline));
        assert!(!verify(indexed(), &mut rows[..1], decline));
        let mut invalid = rows;
        invalid[1][2] = TermId(111);
        assert!(!verify(indexed(), &mut invalid, decline));
        for r in &mut rows {
            r[1] = TermId(r[1].0 & 15);
        }
        assert!(!verify(indexed(), &mut rows, decline));
    }

    #[test]
    fn bound_summary_has_no_false_negatives_and_never_reorders_a_possible_hit() {
        let mut rows = [row(1, 1), row(1, 2), row(2, 3), row(2, 4)];
        let hit = rows.last().unwrap()[1];
        let mut bound = BoundObjects {
            low: hit,
            high: hit,
            bits: 0,
        };
        bound.add(hit);
        assert!(!bound.may_contain(rows[0][1]));
        let plan = Plan {
            bound: Some(bound),
            ..indexed()
        };
        assert!(!verify(plan, &mut rows, |_, _| panic!(
            "late hit must decline before any count"
        )));
        for i in 0..256 {
            bound.add(TermId(i));
        }
        for i in 0..256 {
            assert!(bound.may_contain(TermId(i)));
        }
        assert!(bound.may_contain(hit));
    }

    #[test]
    fn ordered_subject_proof_rejects_a_return_to_an_earlier_key() {
        let plan = Plan {
            source: Source::Ordered(Ordering::Greater),
            bound: None,
            shape: Shape::Disjoint,
        };
        let mut rows = [row(1, 1), row(1, 2), row(3, 1), row(3, 3), row(1, 4)];
        let no_index = |_, _| -> Option<u64> { panic!("unique subjects need no index count") };
        assert!(verify(plan, &mut rows[..4], no_index));
        assert!(!verify(plan, &mut rows, no_index));
    }

    #[test]
    fn cancellation_in_a_later_run_precedes_any_writes() {
        let mut rows = [row(1, 1), row(1, 2), row(2, 1), row(2, 2)];
        let original = rows;
        let interrupt = crate::Interrupt::new();
        let stopped = catch_unwind(AssertUnwindSafe(|| {
            indexed().verify(
                &mut rows,
                1,
                1,
                Subject::Column(0),
                &|r| &mut r[0],
                &mut || interrupt.check(),
                |_, _| {
                    interrupt.cancel();
                    Some(2)
                },
            )
        }))
        .unwrap_err();
        assert!(stopped.is::<crate::limits::Interrupted>());
        assert_eq!(rows, original);
    }
}
