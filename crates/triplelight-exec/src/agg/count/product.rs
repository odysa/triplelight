//! Count a Cartesian product when the only consumer is the final
//! projection. Numeric expression evaluation has a narrower domain than
//! xsd:integer, so neither an inner group nor a cast may enter this route.
use crate::{
    Ctx, IdSolutions, bgp,
    pattern::Slot,
    phase, plan_trace,
    sparql::{
        AggregateExpression, Expression, GraphPattern, NamedNodePattern, TermPattern, TriplePattern,
    },
    storage::Snapshot,
    storage_failure,
};
use triplelight_rdf::Variable;

fn terminal(pattern: &GraphPattern) -> Option<(&Variable, &[TriplePattern])> {
    let GraphPattern::Project { inner, variables } = pattern else {
        return None;
    };
    let [projected] = variables.as_slice() else {
        return None;
    };
    let GraphPattern::Extend {
        inner,
        variable,
        expression: Expression::Variable(source),
    } = inner.as_ref()
    else {
        return None;
    };
    if projected != variable || source == variable {
        return None;
    }
    let GraphPattern::Group {
        inner,
        variables,
        aggregates,
    } = inner.as_ref()
    else {
        return None;
    };
    let [(output, AggregateExpression::CountSolutions { distinct: false })] = aggregates.as_slice()
    else {
        return None;
    };
    if !variables.is_empty() || source != output {
        return None;
    }
    let GraphPattern::Bgp { patterns } = inner.as_ref() else {
        return None;
    };
    (patterns.len() >= 2).then_some((projected, patterns))
}

/// A representable zero can follow an unrepresentable prefix. Keep
/// overflow separate from u128::MAX until all factors have been checked.
fn product(counts: impl IntoIterator<Item = u64>) -> Option<u128> {
    let mut value = Some(1u128);
    for n in counts {
        // Overflow is recoverable here, so the iterator must continue.
        value = if n == 0 {
            Some(0)
        } else {
            value.and_then(|p| p.checked_mul(u128::from(n)))
        };
    }
    value
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(crate) fn try_product_count(&self, pattern: &GraphPattern) -> Option<IdSolutions> {
        if !self.count_pushdown {
            return None;
        }
        let (projected, patterns) = terminal(pattern)?;
        if std::env::var("TL_FACTOR_PRODUCT").as_deref() != Ok("wide")
            || !self.independent_triples(patterns)
        {
            return None;
        }
        self.check();
        let project = plan_trace::operator(pattern, 1);
        // Charge the projected ID through handoff, just as an ID frontier
        // owns its output allocation. There are no member rows.
        let _held = self.reserve(size_of::<crate::model::TermId>() as u64);
        let id = phase::count(|| {
            let trace = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, 1));
            let mut probes = 0usize;
            let total = product(patterns.iter().map(|p| {
                self.check();
                let slots = self.slots(p);
                if slots.contains(&Slot::Const(None)) {
                    return 0;
                }
                let fixed = slots.map(|slot| match slot {
                    Slot::Const(c) => c,
                    Slot::Var(_) => None,
                });
                let (perm, prefix, n) = bgp::choose_perm(&fixed);
                probes += 1;
                self.count(perm, &prefix[..n])
            }));
            self.check();
            let value = total.unwrap_or_else(|| {
                storage_failure(std::io::Error::new(
                    std::io::ErrorKind::InvalidData,
                    "aggregate count overflow",
                ))
            });
            if let Some(mut tr) = trace {
                tr.note("counts", probes);
                tr.note("bits", u128::BITS - value.leading_zeros());
                tr.note("materialized_rows", 0);
                tr.finish("count-product-wide", 1);
            }
            self.count_literal(value)
        });
        self.check();
        let ids = vec![id];
        project.finish(1);
        Some(IdSolutions {
            vars: vec![projected.clone()],
            scratch: self.collect_scratch(&ids),
            ids,
            rows: 1,
        })
    }

    // Prove disjointness before dictionary or graph reads. The fixed
    // variable bitmap bounds scratch and avoids allocating a set on decline.
    fn independent_triples(&self, patterns: &[TriplePattern]) -> bool {
        if self.vars.len() > u128::BITS as usize {
            return false;
        }
        let mut seen = 0u128;
        let mut fresh = |v: &Variable| {
            let bit = 1u128 << self.var(v);
            let unused = seen & bit == 0;
            seen |= bit;
            unused
        };
        patterns.iter().all(|p| {
            self.check();
            for term in [&p.subject, &p.object] {
                match term {
                    TermPattern::Variable(v) if fresh(v) => {}
                    TermPattern::NamedNode(_) | TermPattern::Literal(_) => {}
                    _ => return false,
                }
            }
            match &p.predicate {
                NamedNodePattern::Variable(v) => fresh(v),
                NamedNodePattern::NamedNode(_) => true,
            }
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn representable_boundaries_and_late_zero() {
        assert_eq!(product([]), Some(1));
        assert_eq!(
            product([u64::MAX, 274_177, 67_280_421_310_721]),
            Some(u128::MAX)
        );
        assert_eq!(product([1 << 32; 4]), None);
        assert_eq!(product([1 << 32, 1 << 32, 1 << 32, 1 << 32, 0]), Some(0));
    }
}
