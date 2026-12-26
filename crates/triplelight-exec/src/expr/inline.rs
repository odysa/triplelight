//! Fast operands for comparisons and numeric folds. The raw ID order is only
//! meaningful within a value tag. Cross-type FILTER and MIN/MAX have distinct
//! numeric comparison rules, just as they do for dictionary literals.
use super::{Num, num_cmp, order_num_cmp, term_num, term_ref_num};
use crate::id_hash::IdMap;
use crate::model::{TermId, id_tag};
use crate::sparql::Expression;
use crate::storage::Snapshot;
use crate::{Ctx, storage_failure};
use rust_decimal::Decimal;
use std::cmp::Ordering;
use triplelight_core::value_id::{self, InlineNum};

pub(crate) fn inline_number(id: TermId) -> Option<Num> {
    Some(match value_id::inline_num(id)? {
        InlineNum::Integer(n) => Num::Int(n),
        InlineNum::Decimal { coefficient, scale } => Num::Dec(Decimal::new(coefficient, scale)),
        InlineNum::Double(n) => Num::Dbl(n),
    })
}

/// Shared by parallel folds (which reject scratch IDs) and the scalar lookup.
pub(crate) fn stored_number<S: Snapshot + ?Sized>(snap: &S, id: TermId) -> Option<Num> {
    if matches!(
        id_tag::of(id),
        id_tag::INLINE_BOOL..=id_tag::INLINE_DATETIME
    ) {
        return inline_number(id);
    }
    let mut value = None;
    snap.with_term(id, &mut |t| value = term_ref_num(t))
        .unwrap_or_else(|e| storage_failure(e));
    value
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(crate) fn decode_num_id(&self, id: TermId) -> Option<Num> {
        if id_tag::of(id) == id_tag::SCRATCH {
            let borrow = self.scratch.borrow();
            return term_num(&borrow.1[(id.0 & !(0xf << 60)) as usize]);
        }
        on_data!(self, |g| stored_number(g, id))
    }

    /// Only cache lookups that require the dictionary or scratch table.
    pub(crate) fn memo_number(&self, id: TermId, cache: &mut IdMap<Option<Num>>) -> Option<Num> {
        inline_number(id).or_else(|| *cache.entry(id).or_insert_with(|| self.decode_num_id(id)))
    }

    /// Only direct operands qualify. Noncanonical literals and computed
    /// expressions follow the ordinary evaluator, including its error rules.
    pub(crate) fn inline_comparison(&self, e: &Expression, row: &[TermId]) -> Option<bool> {
        use Expression::*;
        let (a, b, test): (_, _, fn(Ordering) -> bool) = match e {
            Not(inner) => return self.inline_comparison(inner, row).map(|v| !v),
            Equal(a, b) | SameTerm(a, b) => (a, b, Ordering::is_eq),
            Less(a, b) => (a, b, Ordering::is_lt),
            LessOrEqual(a, b) => (a, b, Ordering::is_le),
            Greater(a, b) => (a, b, Ordering::is_gt),
            GreaterOrEqual(a, b) => (a, b, Ordering::is_ge),
            _ => return None,
        };
        let operand = |e: &Expression| match e {
            Variable(v) => row.get(*self.vars.get(v.as_str())?).copied(),
            Literal(l) => value_id::try_encode_canonical(l.as_ref()),
            _ => None,
        };
        let (x, y) = (operand(a)?, operand(b)?);
        let tag = id_tag::of(x);
        let inline = id_tag::INLINE_BOOL..=id_tag::INLINE_DATETIME;
        if matches!(e, SameTerm(..)) {
            return (inline.contains(&tag) && inline.contains(&id_tag::of(y))).then_some(x == y);
        }
        if tag == id_tag::of(y) && inline.contains(&tag) {
            return Some(test(x.cmp(&y)));
        }
        Some(num_cmp(inline_number(x)?, inline_number(y)?).is_some_and(test))
    }
}

/// Match order_cmp: temporal terms use lexical order, so years sort in
/// reverse order only when both years are negative. Canonical fractions
/// have no redundant trailing zeroes and sort in chronological order.
pub(crate) fn inline_order(
    a: TermId,
    b: TermId,
    mut number: impl FnMut(TermId) -> Option<Num>,
) -> Option<Ordering> {
    let tag = id_tag::of(a);
    if tag == id_tag::of(b) {
        match tag {
            id_tag::INLINE_BOOL..=id_tag::INLINE_DBL => return Some(a.cmp(&b)),
            id_tag::INLINE_DATE | id_tag::INLINE_DATETIME => {
                let (x, y) = (value_id::calendar_year(a)?, value_id::calendar_year(b)?);
                if x < 0 && y < 0 && x != y {
                    return Some(y.cmp(&x));
                }
                return Some(a.cmp(&b));
            }
            _ => return None,
        }
    }
    // A dictionary or WAL spelling may be numerically equal but a distinct
    // RDF term. Compare the numbers and keep the actual winning ID.
    let numeric = id_tag::INLINE_INT..=id_tag::INLINE_DBL;
    if numeric.contains(&tag) || numeric.contains(&id_tag::of(b)) {
        let cmp = order_num_cmp(number(a)?, number(b)?);
        if !cmp.is_eq() {
            return Some(cmp);
        }
        // At the same value an integer spelling is a strict prefix of
        // its canonical decimal spelling. Other equal values can have
        // different mantissas, exponents or noncanonical spellings.
        let pair = (tag, id_tag::of(b));
        if matches!(
            pair,
            (id_tag::INLINE_INT, id_tag::INLINE_DEC) | (id_tag::INLINE_DEC, id_tag::INLINE_INT)
        ) {
            return Some(tag.cmp(&pair.1));
        }
        return None;
    }
    None
}
