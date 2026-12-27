//! Whole, terminal grouped SELECT. Keep duplicate witnesses for bag counts,
//! then repair distinct counts without constructing the projected pair set.
mod kernel;

use super::{Comparison, Source, bytes};
use crate::{
    AggregateExpression, AggregateFunction, Ctx, Expression, GraphPattern, IdSolutions, Options,
    Snapshot, TermId, UNBOUND, Variable, phase, sparql::is_internal_variable,
};
use kernel::{Counts, Mode};
use std::collections::HashMap;
use triplelight_rdf::Term;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Field {
    Group,
    Bag,
    Partners,
    Separators,
    One,
}

struct Projection<'q> {
    order: Comparison<'q>,
    reverse: bool,
    separator: Option<&'q Variable>,
    fields: [Field; 64],
    width: usize,
    mode: Mode,
}

impl<'q> Projection<'q> {
    // Interpret COUNT operands and the requested column order here. The
    // caller owns the result budget and the context-specific term interner.
    fn materialize<H>(
        &self,
        rows: &Counts<H>,
        labels: &[TermId],
        check: &dyn Fn(),
        out: &mut Vec<TermId>,
        mut integer: impl FnMut(u64) -> TermId,
    ) {
        rows.emit(check, |x, bag, partners, keys| {
            for f in &self.fields[..self.width] {
                let value = match f {
                    Field::Group => labels[x],
                    Field::Bag => integer(bag),
                    Field::Partners => integer(u64::from(partners)),
                    Field::Separators => integer(u64::from(keys)),
                    Field::One => integer(1),
                };
                out.push(value);
            }
        });
    }

    // Mirror consumes one list. Replay reads the very same list twice.
    // A physical reader may decline either proof without exposing a bag.
    fn acquire<T>(
        &self,
        read: impl FnOnce(&Comparison<'q>, bool, Option<&'q Variable>, Source) -> Option<T>,
    ) -> Option<T> {
        let source = match self.mode {
            Mode::Replay => Source::Replay,
            Mode::Mirror => Source::Single,
            _ => Source::Separate,
        };
        read(&self.order, self.reverse, self.separator, source)
    }

    fn count<H>(
        &self,
        left: &mut [super::Edge],
        right: &mut [super::Edge],
        names: usize,
        check: &dyn Fn(),
        reserve: impl Fn(u64) -> H,
    ) -> Option<Counts<H>> {
        phase::count(|| Counts::compute(left, right, names, self.mode, check, reserve))
    }

    fn report<H>(
        &self,
        mut trace: crate::plan_trace::Trace,
        result: &Counts<H>,
        slots: usize,
        payload: u64,
        terms: usize,
    ) {
        result.report(|name, value| trace.note(name, value));
        trace.note("reverse", u8::from(self.reverse));
        trace.note("slots", slots);
        trace.note("answer_bytes", payload);
        trace.note("integer_terms", terms);
        trace.note("integer_charge", terms as u64 * INTEGER_BYTES);
        trace.finish(self.mode.name(), result.len())
    }

    fn read(root: &'q GraphPattern, vars: &[Variable]) -> Option<Self> {
        let GraphPattern::Project { inner, variables } = root else {
            return None;
        };
        if !(2..=64).contains(&vars.len()) || vars != variables.as_slice() {
            return None;
        }
        // The parser lowers SELECT (COUNT(...) AS ?a) to one direct
        // Extend from a fresh aggregate variable. Reject alias expressions,
        // post-group filters, extra operators and nonterminal subqueries.
        let mut node = inner.as_ref();
        let GraphPattern::Extend {
            expression: Expression::Variable(id),
            ..
        } = node
        else {
            return None;
        };
        if !is_internal_variable(id.as_str()) {
            return None;
        }
        let requested = match std::env::var_os("TL_LT_GROUP")?.to_str()? {
            "direct" => Mode::Direct,
            "sparse" => Mode::Sparse,
            "dense" => Mode::Dense,
            "replay" => Mode::Replay,
            "mirror" => Mode::Mirror,
            _ => return None,
        };
        let mut sources = [None; 64];
        while let GraphPattern::Extend {
            inner,
            variable,
            expression: Expression::Variable(v),
        } = node
        {
            if !is_internal_variable(v.as_str()) || is_internal_variable(variable.as_str()) {
                return None;
            }
            let i = vars.iter().position(|column| column == variable)?;
            if sources[i].replace(v).is_some() {
                return None;
            }
            node = inner;
        }
        let GraphPattern::Group {
            inner,
            variables,
            aggregates,
        } = node
        else {
            return None;
        };
        let [group] = variables.as_slice() else {
            return None;
        };
        if aggregates.len() + 1 != vars.len() || !vars.contains(group) {
            return None;
        }
        let order = Comparison::read(inner)?;
        let (reverse, partner) = order.partner(group)?;
        let mut separator = None;
        let mut fields = [Field::Group; 64];
        let mut consumed = 0u64;
        for (i, column) in vars.iter().enumerate() {
            if vars[..i].contains(column) {
                return None;
            }
            if column == group {
                if sources[i].is_some() {
                    return None;
                }
                continue;
            }
            let source = sources[i]?;
            let (pos, (_, ag)) = aggregates
                .iter()
                .enumerate()
                .find(|(_, (k, _))| k == source)?;
            let mask = 1u64 << pos;
            if consumed & mask != 0 {
                return None;
            }
            consumed |= mask;
            fields[i] = match ag {
                AggregateExpression::CountSolutions { distinct: false } => Field::Bag,
                AggregateExpression::FunctionCall {
                    name: AggregateFunction::Count,
                    expr: Expression::Variable(v),
                    distinct,
                } => {
                    let value = if v == group {
                        Field::One
                    } else if v == partner {
                        Field::Partners
                    } else {
                        // Pin the requested key even if another articulation
                        // gives a cheaper split. Other witnesses stay hidden.
                        if separator.replace(v).is_some_and(|prev| prev != v) {
                            return None;
                        }
                        Field::Separators
                    };
                    if *distinct { value } else { Field::Bag }
                }
                _ => return None,
            };
        }
        let mode = if fields.contains(&Field::Partners) {
            requested
        } else if matches!(requested, Mode::Replay | Mode::Mirror) {
            // Only compare these treatments on the sparse partner-count route.
            return None;
        } else if fields.contains(&Field::Separators) {
            Mode::Keys
        } else {
            Mode::Bag
        };
        Some(Self {
            order,
            reverse,
            separator,
            fields,
            width: vars.len(),
            mode,
        })
    }
}

// Query-budget allowance for one new integer, independent of the number of
// output occurrences. Include the local lookup, context intern and result
// scratch maps and scratch vector, with room for growth and temporary copies
// of the decimal lexical form and datatype. This is not an RSS estimator.
const INTEGER_BYTES: u64 = (8
    * (2 * size_of::<(TermId, Term)>() + size_of::<(u64, TermId)>() + size_of::<Term>())
    + 512) as u64;

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(crate) fn try_ordered_counts(
        &self,
        root: &GraphPattern,
        vars: &[Variable],
        opts: &Options<'_>,
    ) -> Option<IdSolutions> {
        if !opts.count_pushdown
            || opts.general_group
            || opts.auto_wide_tables
            // The input size is unknown when we choose this in-memory plan.
            || self.forced_spill(usize::MAX)
            || self.vars.len() > 64
            // Projection::read accepts only a BGP with one built-in
            // comparison, grouped variables, COUNT and direct aliases.
            || !self.plain_default(opts)
        {
            return None;
        }
        let p = Projection::read(root, vars)?;
        let (input, trace) = p.acquire(|order, reverse, key, source| {
            self.ordered_inputs(order, reverse, key, source)
        })?;
        let op = self.begin_op(root, 1);
        let check = || self.check();
        let (labels, result) = Self::reduce_ranked(input, |left, right, names| {
            p.count(left, right, names, &check, |n| self.reserve(n))
        })?;
        let rows = result.len();
        let cells = rows.checked_mul(vars.len())?;
        let payload = bytes::<TermId>(cells)?;
        let _ids = self.reserve(payload);
        let mut ids = Vec::with_capacity(cells);
        let mut terms = HashMap::new();
        let mut numbers = self.reserve(0);
        p.materialize(&result, &labels.ids, &check, &mut ids, |number| {
            if let Some(id) = terms.get(&number) {
                return *id;
            }
            Self::resize(&mut numbers, (terms.len() as u64 + 1) * INTEGER_BYTES);
            let id = self.count_literal(number);
            terms.insert(number, id);
            id
        });
        // Collect each computed term once. Group labels are checked stored
        // string IDs, so they cannot require a computed binding here.
        let mut scratch = HashMap::new();
        let mut batch = [UNBOUND; 256];
        let mut used = 0;
        for id in terms.values() {
            batch[used] = *id;
            used += 1;
            if used == batch.len() {
                self.check();
                scratch.extend(self.collect_scratch(&batch));
                used = 0;
            }
        }
        scratch.extend(self.collect_scratch(&batch[..used]));
        self.check();
        debug_assert_eq!(ids.len(), cells);
        if let Some(b) = self.budget {
            b.flat_batch(cells, vars.len())
        }
        if let Some(t) = trace {
            p.report(t, &result, self.vars.len(), payload, terms.len())
        }
        op.finish(rows);
        Some(IdSolutions {
            vars: vars.to_vec(),
            ids,
            rows,
            scratch,
        })
    }
}
