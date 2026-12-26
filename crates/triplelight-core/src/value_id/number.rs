use super::{InlineNum, MASK};
use crate::model::{TermId, id_tag};
use crate::rdf::{Literal, Term};
use triplelight_rdf::{LiteralRef, vocab::xsd};

pub mod promotion;

/// Numeric tag ownership stays here so encoding, lexical reconstruction
/// and comparison use the same domains and payload interpretation.
pub(super) fn encode(lit: LiteralRef<'_>) -> Option<(u64, u64)> {
    let text = lit.value();
    Some(match lit.datatype() {
        xsd::INTEGER => (id_tag::INLINE_INT, integer(text)?),
        xsd::DECIMAL => (id_tag::INLINE_DEC, decimal(text)?),
        xsd::DOUBLE => (id_tag::INLINE_DBL, double(text)?),
        _ => return None,
    })
}

pub(super) fn decode(id: TermId) -> Option<Term> {
    let payload = id.0 & MASK;
    let (text, datatype) = match id_tag::of(id) {
        id_tag::INLINE_INT => return Some(Literal::from(signed(payload)).into()),
        id_tag::INLINE_DEC => (decimal_text(payload), xsd::DECIMAL),
        id_tag::INLINE_DBL => (scientific(float(payload)?), xsd::DOUBLE),
        _ => return None,
    };
    Some(Literal::new_typed_literal(text, datatype).into())
}

pub(super) fn valid(id: TermId) -> bool {
    match id_tag::of(id) {
        id_tag::INLINE_INT | id_tag::INLINE_DEC => true,
        id_tag::INLINE_DBL => float(id.0 & MASK).is_some(),
        _ => false,
    }
}

/// Recover a numeric operand without looking up a lexical string. Reject
/// nonnumeric tags and unused double codes, including negative zero.
pub fn inline_num(id: TermId) -> Option<InlineNum> {
    let payload = id.0 & MASK;
    Some(match id_tag::of(id) {
        id_tag::INLINE_INT => InlineNum::Integer(signed(payload)),
        id_tag::INLINE_DEC => parts(payload),
        id_tag::INLINE_DBL => InlineNum::Double(float(payload)?),
        _ => return None,
    })
}

const BIAS: i64 = 1 << 59;

fn biased(value: i64) -> Option<u64> {
    (-BIAS..BIAS)
        .contains(&value)
        .then(|| (value + BIAS) as u64)
}

fn signed(payload: u64) -> i64 {
    payload as i64 - BIAS
}

fn magnitude(digits: &str) -> Option<i64> {
    if digits.len() > 1 && digits.starts_with('0') || !digits.as_bytes().first()?.is_ascii_digit() {
        return None;
    }
    digits.parse().ok()
}

fn sign(text: &str, abs: i64) -> Option<u64> {
    if text.starts_with('-') {
        if abs == 0 {
            return None;
        }
        biased(-abs)
    } else {
        biased(abs)
    }
}

fn integer(text: &str) -> Option<u64> {
    sign(text, magnitude(text.strip_prefix('-').unwrap_or(text))?)
}

// Fixed millionths admit exact prices and scores. Use the executor's decimal
// spelling, including ".0" for a whole number. Never truncate a seventh digit.
const UNIT: i64 = 1_000_000;

fn decimal(text: &str) -> Option<u64> {
    let (whole, fraction) = text.strip_prefix('-').unwrap_or(text).split_once('.')?;
    if fraction.len() > 6
        || fraction.len() > 1 && fraction.ends_with('0')
        || !fraction.as_bytes().first()?.is_ascii_digit()
    {
        return None;
    }
    let units = magnitude(whole)?.checked_mul(UNIT)?;
    let rem = fraction.parse::<i64>().ok()? * 10i64.pow(6 - fraction.len() as u32);
    sign(text, units.checked_add(rem)?)
}

fn parts(payload: u64) -> InlineNum {
    let mut coefficient = signed(payload);
    let mut scale = 6;
    while scale > 0 && coefficient % 10 == 0 {
        scale -= 1;
        coefficient /= 10;
    }
    InlineNum::Decimal { coefficient, scale }
}

fn decimal_text(payload: u64) -> String {
    let value = signed(payload);
    let prefix = if value < 0 { "-" } else { "" };
    let n = value.abs();
    let mut text = format!("{prefix}{}.{:06}", n / UNIT, n % UNIT);
    while text.ends_with('0') && !text.ends_with(".0") {
        text.pop();
    }
    text
}

// Preserve all 52 fraction bits. The 127 exponent buckets [-63, 63]
// need 127 * 2^52 codes on each side of a single zero, below 2^59.
// IEEE magnitudes are increasing within each positive finite bucket.
const FIRST: u64 = (1023 - 63) << 52;
const COUNT: u64 = 127 << 52;

fn double(text: &str) -> Option<u64> {
    if text.len() > 25 || !text.contains('E') {
        return None;
    }
    let value: f64 = text.parse().ok()?;
    let payload = binary64(value)?;
    (scientific(value) == text).then_some(payload)
}

fn binary64(value: f64) -> Option<u64> {
    let key = if value == 0.0 {
        if value.is_sign_negative() {
            return None;
        }
        0
    } else {
        let index = value.abs().to_bits().checked_sub(FIRST)?;
        if index >= COUNT {
            return None;
        }
        let distance = index as i64 + 1;
        if value.is_sign_negative() {
            -distance
        } else {
            distance
        }
    };
    biased(key)
}

fn float(payload: u64) -> Option<f64> {
    let key = signed(payload);
    match key.unsigned_abs() {
        0 => Some(0.0),
        n if n <= COUNT => {
            let magnitude = f64::from_bits(FIRST + n - 1);
            Some(if key < 0 { -magnitude } else { magnitude })
        }
        _ => None,
    }
}

pub(super) fn scientific(value: f64) -> String {
    let mut text = format!("{value:E}");
    if !text.contains('.') {
        text.insert_str(text.find('E').unwrap(), ".0");
    }
    text
}
