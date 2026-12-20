//! A constant string predicate in FILTER or HAVING only needs an acceptance
//! bit. Compare borrowed lexical forms without constructing STR and boolean
//! literals. A type error stays an error through any number of negations.
use crate::model::{TermId, id_tag};
use crate::sparql::{Expression, Function};
use crate::storage::Snapshot;
use crate::{Ctx, UNBOUND, storage_failure};
use triplelight_rdf::{LiteralRef, TermRef, vocab::xsd};

/// Both operands have already been checked for string type. A plain
/// needle works with any string. A tagged needle needs the same tag
/// and, for RDF 1.2, the same base direction (§17.4.3.1.1).
pub(super) fn compatible(source: LiteralRef<'_>, needle: LiteralRef<'_>) -> bool {
    let Some(tag) = needle.language() else { return true };
    #[cfg(feature = "rdf-12")]
    if source.direction() != needle.direction() {
        return false;
    }
    source.language().is_some_and(|lang| lang.eq_ignore_ascii_case(tag))
}

#[derive(Clone, Copy)]
pub(super) enum StringOp {
    Contains,
    Prefix,
    Suffix,
}

impl StringOp {
    pub(super) fn compile(function: &Function) -> Option<Self> {
        match function {
            Function::Contains => Some(Self::Contains),
            Function::StrStarts => Some(Self::Prefix),
            Function::StrEnds => Some(Self::Suffix),
            _ => None,
        }
    }

    pub(super) fn compare(self, value: &str, needle: &str) -> bool {
        match self {
            Self::Contains => value.contains(needle),
            Self::Prefix => value.starts_with(needle),
            Self::Suffix => value.ends_with(needle),
        }
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(crate) fn lexical_test<'a>(
        &'a self,
        mut expr: &'a Expression,
    ) -> Option<impl Fn(&[TermId]) -> bool + 'a> {
        let mut negate = false;
        while let Expression::Not(inner) = expr {
            negate = !negate;
            expr = inner;
        }
        let Expression::FunctionCall(func, args) = expr else { return None };
        let op = StringOp::compile(func)?;
        let [source, Expression::Literal(needle)] = args.as_slice() else { return None };
        if !super::is_stringish(needle) {
            return None;
        }
        let (var, cast) = match source {
            Expression::Variable(v) => (v, false),
            Expression::FunctionCall(Function::Str, inner) => {
                let [Expression::Variable(v)] = inner.as_slice() else { return None };
                (v, true)
            }
            _ => return None,
        };
        let col = *self.vars.get(var.as_str())?;
        let accepts = move |term: TermRef<'_>| {
            let source = match term {
                TermRef::NamedNode(n) if cast => LiteralRef::new_simple_literal(n.as_str()),
                TermRef::Literal(l) if cast => LiteralRef::new_simple_literal(l.value()),
                TermRef::Literal(l) if l.datatype() == xsd::STRING || l.language().is_some() => l,
                _ => return false,
            };
            compatible(source, needle.as_ref()) && op.compare(source.value(), needle.value()) != negate
        };
        Some(move |row: &[TermId]| {
            let id = row[col];
            if id == UNBOUND {
                return false;
            }
            if id_tag::of(id) == id_tag::SCRATCH {
                return accepts(self.resolve(id).as_ref());
            }
            let mut keep = false;
            self.snap
                .with_term(id, &mut |term| keep = accepts(term))
                .unwrap_or_else(|e| storage_failure(e));
            keep
        })
    }
}
