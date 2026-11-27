//! Extend one solution with BIND or SELECT expressions.
use super::BlankScope;
use crate::model::TermId;
use crate::{Ctx, IdTable, UNBOUND};
use crate::sparql::{Expression, Function, GraphPattern};
use crate::storage::Snapshot;
use triplelight_rdf::{Term, Variable};

pub(crate) fn has_named_blank(expression: &Expression) -> bool {
    matches!(expression, Expression::FunctionCall(Function::BNode, args) if args.len() == 1)
        || expression.children().any(has_named_blank)
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(crate) fn eval_scoped_extend(
        &self,
        inner: &GraphPattern,
        variable: &Variable,
        expression: &Expression,
        input: IdTable,
    ) -> IdTable {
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
        let mut rows = self.eval(pattern, input);
        let mut i = 0usize;
        rows.retain_mut(|row| {
            if i.is_multiple_of(4096) {
                self.check();
            }
            i += 1;
            let scope = BlankScope::default();
            bindings.iter().rev().all(|&(column, expression)| {
                let value = self.value_scoped(expression, &*row, &scope);
                self.bind_value(&mut *row, column, value)
            })
        });
        rows
    }

    fn bind_value(&self, row: &mut [TermId], column: usize, value: Option<Term>) -> bool {
        // A sideways outer binding must agree with the extension. An expression error preserves it.
        let Some(value) = value else { return true };
        let id = self.intern(&value);
        if row[column] == UNBOUND {
            row[column] = id;
        }
        row[column] == id
    }
}
