//! A strict ordered anti-join over two copies of a relation. A successful
//! RHS match always binds the marker, so only unmatched left occurrences
//! can pass !BOUND. If the threshold domains agree, an occurrence survives
//! exactly when it attains its key's extremum. Preserve all ties in input
//! order, including repeated witnesses outside the projection.
mod proof;
#[cfg(test)]
mod tests;

use crate::expr::{Num, term_num};
use crate::model::TermId;
use crate::sparql::{Expression, GraphPattern};
use crate::storage::Snapshot;
use crate::{Ctx, Row, UNBOUND, phase, plan_trace};

enum Direction {
    Minimum,
    Maximum,
}

struct Plan {
    key: usize,
    value: usize,
    direction: Direction,
}

type Point = (TermId, i64, usize);

/// At most one point and one output bit per left occurrence. Include the
/// retained materialization, even when the initial vector has spare space.
fn workspace(rows: &Vec<Row>, check: impl Fn()) -> Option<u64> {
    let mut bytes = rows.capacity().checked_mul(size_of::<Row>())?;
    for (i, row) in rows.iter().enumerate() {
        if i.is_multiple_of(1024) {
            check()
        }
        bytes = bytes.checked_add(row.capacity().checked_mul(size_of::<TermId>())?)?;
    }
    bytes = bytes.checked_add(rows.len().checked_mul(size_of::<Point>())?)?;
    bytes = bytes.checked_add(rows.len().div_ceil(64).checked_mul(size_of::<u64>())?)?;
    u64::try_from(bytes).ok()
}

impl Plan {
    /// Mutate the left bag only after every value has been checked.
    /// Numeric promotion in mixed comparisons need not be transitive.
    fn retain(
        &self,
        budget: Option<&crate::MemoryBudget>,
        resolve: impl Fn(TermId) -> triplelight_rdf::Term,
        check: impl Fn(),
        rows: &mut Vec<Row>,
        trace: &mut Option<plan_trace::Trace>,
    ) -> Result<(), &'static str> {
        let bytes = workspace(rows, &check).ok_or("overflow")?;
        if let Some(tr) = trace {
            tr.note("required", bytes)
        }
        let _held = budget
            .map(|b| b.try_charge(bytes))
            .transpose()
            .map_err(|_| "budget")?;
        let mut points = Vec::with_capacity(rows.len());
        // Repeated values are common even across different keys.
        let mut last = (UNBOUND, 0i64);
        for (i, row) in rows.iter().enumerate() {
            if i.is_multiple_of(1024) {
                check()
            }
            let id = row[self.value];
            if id == UNBOUND || row[self.key] == UNBOUND {
                return Err("unbound");
            }
            if id != last.0 {
                let Some(Num::Int(n)) = term_num(&resolve(id)) else {
                    if let Some(tr) = trace {
                        tr.note("inspected", i + 1)
                    }
                    return Err("type");
                };
                last = (id, n);
            }
            points.push((row[self.key], last.1, i));
        }
        let mut comparisons = 0usize;
        points.sort_unstable_by(|a, b| {
            comparisons += 1;
            if comparisons.is_multiple_of(4096) {
                check()
            }
            a.0.cmp(&b.0).then_with(|| match self.direction {
                Direction::Minimum => a.1.cmp(&b.1),
                Direction::Maximum => b.1.cmp(&a.1),
            })
        });
        let mut keep = vec![0u64; rows.len().div_ceil(64)];
        let mut best = (UNBOUND, 0);
        let mut groups = 0usize;
        for (i, (key, value, index)) in points.into_iter().enumerate() {
            if i.is_multiple_of(1024) {
                check()
            }
            if key != best.0 {
                best = (key, value);
                groups += 1;
            }
            if value == best.1 {
                keep[index / 64] |= 1 << (index % 64);
            }
        }
        if let Some(tr) = trace {
            tr.note("inspected", rows.len());
            tr.note("groups", groups);
        }
        let mut i = 0usize;
        rows.retain(|_| {
            if i.is_multiple_of(1024) {
                check()
            }
            let winner = keep[i / 64] & (1 << (i % 64)) != 0;
            i += 1;
            winner
        });
        Ok(())
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// A static decline leaves the input untouched. A late decline drops
    /// the workspace and resumes the ordinary join on the same left rows.
    pub(crate) fn try_extrema_filter(
        &self,
        expr: &Expression,
        inner: &GraphPattern,
        input: &mut Vec<Row>,
    ) -> Option<Vec<Row>> {
        let Expression::Not(test) = expr else {
            return None;
        };
        let Expression::Bound(marker) = test.as_ref() else {
            return None;
        };
        let GraphPattern::LeftJoin {
            left,
            right,
            expression: condition @ Some(comparison),
        } = inner
        else {
            return None;
        };
        let (GraphPattern::Bgp { patterns: lhs }, GraphPattern::Bgp { patterns: rhs }) =
            (left.as_ref(), right.as_ref())
        else {
            return None;
        };
        if input.len() != 1
            || input[0].iter().any(|&x| x != UNBOUND)
            || !std::env::var_os("TL_OPTIONAL_EXTREMA").is_some_and(|v| v == "1")
        {
            return None;
        }
        let plan = Plan::prove(lhs, rhs, marker, comparison, |v| self.var(v))?;
        let operator = plan_trace::operator(inner, input.len());
        let mut rows = self.eval(left, std::mem::take(input));
        let mut trace = plan_trace::enabled().then(|| plan_trace::Trace::new(rhs, rows.len()));
        let result = phase::filter(|| {
            plan.retain(
                self.budget,
                |id| self.resolve(id),
                || self.check(),
                &mut rows,
                &mut trace,
            )
        });
        if let Some(mut tr) = trace {
            tr.note("outcome", result.err().unwrap_or("accepted"));
            tr.finish("optional-extrema", rows.len());
        }
        if result.is_err() {
            let joined = self.extend_optional(rows, right, condition);
            operator.finish(joined.len());
            return Some(self.filter_solutions(expr, joined));
        }
        operator.finish(rows.len());
        Some(rows)
    }
}
