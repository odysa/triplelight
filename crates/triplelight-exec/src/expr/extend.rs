//! Extend one solution with BIND or SELECT expressions.
use super::{BlankScope, NumExpr, NumKey};
use crate::sparql::{Expression, Function, GraphPattern};
use crate::storage::Snapshot;
use crate::{Ctx, Row, TermId, UNBOUND, id_hash, phase};
use triplelight_rdf::Variable;

fn has_named_blank(expression: &Expression) -> bool {
    matches!(expression, Expression::FunctionCall(Function::BNode, args) if args.len() == 1)
        || expression.children().any(has_named_blank)
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(crate) fn eval_extend(
        &self,
        inner: &GraphPattern,
        variable: &Variable,
        expression: &Expression,
        input: Vec<Row>,
    ) -> Vec<Row> {
        if has_named_blank(expression) {
            return self.eval_scoped_extend(inner, variable, expression, input);
        }
        self.extend_evaluated(self.eval(inner, input), variable, expression)
    }

    /// Extend already materialized rows when no per-occurrence blank scope is needed.
    pub(crate) fn extend_evaluated(
        &self,
        rows: Vec<Row>,
        variable: &Variable,
        expression: &Expression,
    ) -> Vec<Row> {
        let column = self.var(variable);
        phase::extend(|| {
            let Some(first) = rows.first() else {
                return rows;
            };
            // A leaf returns an RDF term. Converting it through Num loses lexical forms
            // (e.g. "01") and derived datatypes (e.g. xsd:byte) before DISTINCT or a join.
            if let Expression::Variable(v) = expression {
                let Some(&source) = self.vars.get(v.as_str()) else {
                    return rows;
                };
                return self.extend_rows(rows, column, |r| {
                    r.get(source).copied().filter(|&id| id != UNBOUND)
                });
            }
            if matches!(
                expression,
                Expression::Literal(_) | Expression::NamedNode(_)
            ) {
                let id = self.value(expression, first).map(|t| self.intern(&t));
                return self.extend_rows(rows, column, |_| id);
            }

            // Only a numeric operation creates a new number. Decode each input ID
            // once, intern distinct results, and use the scalar evaluator on a miss.
            let fast = NumExpr::compile_value(expression, &self.vars);
            let mut nums = id_hash::IdMap::default();
            let mut results = id_hash::FastMap::default();
            let mut val = |id| self.memo_number(id, &mut nums);
            self.extend_rows(rows, column, |r| {
                match fast.as_ref().map(|f| f.eval(r, &mut val)) {
                    Some(Ok(Some(n))) => Some(
                        *results
                            .entry(NumKey::of(n))
                            .or_insert_with(|| self.intern(&n.term())),
                    ),
                    Some(Ok(None)) => None,
                    _ => self.value(expression, r).map(|t| self.intern(&t)),
                }
            })
        })
    }

    fn extend_rows(
        &self,
        rows: Vec<Row>,
        column: usize,
        mut value: impl FnMut(&Row) -> Option<TermId>,
    ) -> Vec<Row> {
        rows.into_iter()
            .enumerate()
            .filter_map(|(i, mut row)| {
                if i.is_multiple_of(4096) {
                    self.check();
                }
                let id = value(&row);
                bind_id(&mut row, column, id).then_some(row)
            })
            .collect()
    }

    fn eval_scoped_extend(
        &self,
        inner: &GraphPattern,
        variable: &Variable,
        expression: &Expression,
        input: Vec<Row>,
    ) -> Vec<Row> {
        let column = self.var(variable);
        // SELECT projections are consecutive Extend nodes. Evaluate them in order with one label
        // map for each occurrence, even when two input solutions have identical variable values.
        let mut bindings = vec![(column, expression)];
        let mut pattern = inner;
        while let GraphPattern::Extend {
            inner,
            variable,
            expression,
        } = pattern
        {
            bindings.push((self.var(variable), expression));
            pattern = inner;
        }
        self.eval(pattern, input)
            .into_iter()
            .enumerate()
            .filter_map(|(i, mut row)| {
                if i.is_multiple_of(4096) {
                    self.check();
                }
                let scope = BlankScope::default();
                bindings
                    .iter()
                    .rev()
                    .all(|&(column, expression)| {
                        let value = self.value_scoped(expression, &row, &scope);
                        bind_id(&mut row, column, value.map(|t| self.intern(&t)))
                    })
                    .then_some(row)
            })
            .collect()
    }
}

// A sideways outer binding must agree with the extension. An expression error preserves it.
fn bind_id(row: &mut Row, column: usize, value: Option<TermId>) -> bool {
    let Some(id) = value else { return true };
    if row[column] == UNBOUND {
        row[column] = id;
    }
    row[column] == id
}
