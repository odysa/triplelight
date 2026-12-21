//! Count a Cartesian product when the only consumer is the final
//! projection. Numeric expression evaluation has a narrower domain than
//! xsd:integer, so neither an inner group nor a cast may enter this route.
use super::mass::Guarded;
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

fn terminal(pattern: &GraphPattern) -> Option<(&Variable, &GraphPattern)> {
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
    Some((projected, inner))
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
        let (projected, inner) = terminal(pattern)?;
        let GraphPattern::Bgp { patterns } = inner else {
            return None;
        };
        if patterns.len() < 2 {
            return None;
        }
        let plan = match std::env::var("TL_FACTOR_PRODUCT").as_deref() {
            Ok("wide" | "guarded") if self.independent_triples(patterns) => None,
            Ok("guarded") => Some(Guarded::new(inner, |v| self.var(v), &|| self.check())?),
            _ => return None,
        };
        self.check();
        let bytes = size_of::<crate::model::TermId>() as u64;
        let mut trace = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, 1));
        let _held = match &plan {
            Some(guarded) => guarded.reserve(self.budget, bytes, &mut trace)?,
            None => self.reserve(bytes),
        };
        let project = plan_trace::operator(pattern, 1);
        let id = phase::count(|| {
            let (total, strategy) = if let Some(guarded) = plan {
                (
                    on_data!(self, |g| product(guarded.counts(
                        g,
                        |p| self.slots(p),
                        &|| self.check(),
                        &mut trace
                    ))),
                    "count-product-guarded",
                )
            } else {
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
                if let Some(tr) = &mut trace {
                    tr.note("counts", probes);
                }
                (total, "count-product-wide")
            };
            self.check();
            let value = total.unwrap_or_else(|| {
                if let Some(mut tr) = trace.take() {
                    tr.note("outcome", "overflow");
                    tr.finish(strategy, 0);
                }
                storage_failure(std::io::Error::new(
                    std::io::ErrorKind::InvalidData,
                    "aggregate count overflow",
                ))
            });
            if let Some(mut tr) = trace {
                tr.note("bits", u128::BITS - value.leading_zeros());
                tr.note("materialized_rows", 0);
                tr.finish(strategy, 1);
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
