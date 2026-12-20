//! A constant string predicate in FILTER or HAVING only needs an acceptance
//! bit. Compare borrowed lexical forms without constructing STR and boolean
//! literals. A type error stays an error through any number of negations.
use crate::model::{TermId, id_tag};
use crate::sparql::{Expression, Function};
use crate::storage::Snapshot;
use crate::{Ctx, UNBOUND, storage_failure};
use triplelight_rdf::{LiteralRef, Term, TermRef, vocab::xsd};

/// Both operands have already been checked for string type. A plain
/// needle works with any string. A tagged needle needs the same tag
/// and, for RDF 1.2, the same base direction (§17.4.3.1.1).
fn compatible(source: LiteralRef<'_>, needle: LiteralRef<'_>) -> bool {
    let Some(tag) = needle.language() else { return true };
    #[cfg(feature = "rdf-12")]
    if source.direction() != needle.direction() {
        return false;
    }
    source.language().is_some_and(|lang| lang.eq_ignore_ascii_case(tag))
}

#[derive(Clone, Copy)]
enum StringOp {
    Contains,
    Prefix,
    Suffix,
}

impl StringOp {
    fn compile(function: &Function) -> Option<Self> {
        match function {
            Function::Contains => Some(Self::Contains),
            Function::StrStarts => Some(Self::Prefix),
            Function::StrEnds => Some(Self::Suffix),
            _ => None,
        }
    }

    fn compare(self, value: &str, needle: &str) -> bool {
        match self {
            Self::Contains => value.contains(needle),
            Self::Prefix => value.starts_with(needle),
            Self::Suffix => value.ends_with(needle),
        }
    }
}

/// Scalar calls and predicate evaluation agree on type errors. Scalar
/// expressions also expose STRBEFORE and STRAFTER's tagged return values.
pub(super) fn scalar(f: &Function, source: &Term, needle: &Term) -> Option<Term> {
    let (x, y) = (super::strlit(source)?, super::strlit(needle)?);
    if !compatible(x.as_ref(), y.as_ref()) { return None }
    let (x, y) = (x.value(), y.value());
    if let Some(op) = StringOp::compile(f) {
        return Some(super::bool_term(op.compare(x, y)));
    }
    let before = match f {
        Function::StrBefore => true,
        Function::StrAfter => false,
        _ => return None,
    };
    // A miss loses the tag. A match keeps it even on an empty result.
    let Some((left, right)) = x.split_once(y) else { return Some(super::simple("")) };
    Some(super::like(source, if before { left } else { right }.to_owned()))
}

/// Compile the pure term decision independently of the storage backend.
/// It sees borrowed terms from both dictionary blocks and query scratch.
fn predicate<'a>(
    mut expr: &'a Expression,
    vars: &std::collections::HashMap<String, usize>,
) -> Option<(usize, impl Fn(TermRef<'_>) -> bool + 'a)> {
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
    let col = *vars.get(var.as_str())?;
    let accepts = move |term: TermRef<'_>| {
        let source = match term {
            TermRef::NamedNode(n) if cast => LiteralRef::new_simple_literal(n.as_str()),
            TermRef::Literal(l) if cast => LiteralRef::new_simple_literal(l.value()),
            TermRef::Literal(l) if l.datatype() == xsd::STRING || l.language().is_some() => l,
            _ => return false,
        };
        compatible(source, needle.as_ref()) && op.compare(source.value(), needle.value()) != negate
    };
    Some((col, accepts))
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(crate) fn lexical_test<'a>(
        &'a self,
        expr: &'a Expression,
    ) -> Option<impl Fn(&[TermId]) -> bool + 'a> {
        let (col, accepts) = predicate(expr, &self.vars)?;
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
