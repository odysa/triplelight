//! Signed fixed-point decimal spellings with an explicit sign and at
//! most 15 unscaled digits. Equal numerical values occupy one 16-ID
//! interval. The low four bits preserve the original fractional width.
//! This is a separate codec from the one-spelling canonical tags.
use crate::model::{TermId, id_tag};
use triplelight_rdf::{Literal, Term, vocab::xsd};

const UNIT: u64 = 1_000_000_000_000_000;
const BASE: u64 = id_tag::SIGNED_DECIMAL << 60;
const ZERO: u64 = BASE + (1 << 59);

// Pad a nonzero coefficient to 15 digits. d-scale ranges from -14
// through 15. The largest rank times 16 is below 2^59.
fn rank(coefficient: u64, scale: u32) -> u64 {
    if coefficient == 0 {
        return 0;
    }
    let digits = coefficient.ilog10() + 1;
    u64::from(digits + 14 - scale) * UNIT + coefficient * 10_u64.pow(15 - digits)
}

fn key(negative: bool, coefficient: u64, scale: u32) -> u64 {
    let delta = rank(coefficient, scale) * 16;
    if negative { ZERO - delta } else { ZERO + delta }
}

/// Accept only explicit signs and one whole digit or more. The scale
/// participates in RDF identity, even for integral and zero values.
pub fn encode(text: &str) -> Option<TermId> {
    let negative = match text.as_bytes().first()? {
        b'-' => true,
        b'+' => false,
        _ => return None,
    };
    let text = &text[1..];
    let (whole, fraction) = match text.split_once('.') {
        Some((_, "")) => return None,
        Some(parts) => parts,
        None => (text, ""),
    };
    if whole.is_empty()
        || (whole.len() > 1 && whole.starts_with('0'))
        || fraction.len() > 15
        || whole.len() > 15
    {
        return None;
    }
    let mut n = 0;
    for digit in whole.bytes().chain(fraction.bytes()) {
        if !digit.is_ascii_digit() {
            return None;
        }
        n = n * 10 + u64::from(digit - b'0');
        if n >= UNIT {
            return None;
        }
    }
    if n == 0 && negative {
        return None;
    }
    Some(TermId(
        key(negative, n, fraction.len() as u32) + fraction.len() as u64,
    ))
}

/// First possible ID at (or strictly above) an integer. Never shift
/// the value by one, as a fractional value can lie between two integers.
pub fn cut(value: i64, after: bool) -> TermId {
    if value.unsigned_abs() >= UNIT {
        return TermId(if value < 0 { BASE } else { BASE + (1 << 60) });
    }
    TermId(key(value < 0, value.unsigned_abs(), 0) + 16 * u64::from(after))
}

pub fn decode(id: TermId) -> Option<Term> {
    if id_tag::of(id) != id_tag::SIGNED_DECIMAL {
        return None;
    }
    let scale = (id.0 & 15) as u32;
    let magnitude = (id.0 & !15).abs_diff(ZERO) / 16;
    let n = if magnitude == 0 {
        0
    } else {
        let digits = (magnitude / UNIT) as u32 + scale;
        if !(15..=29).contains(&digits) {
            return None;
        }
        magnitude % UNIT / 10_u64.pow(29 - digits)
    };
    let sign = if id.0 < ZERO { "-" } else { "+" };
    let text = if scale == 0 {
        format!("{sign}{n}")
    } else {
        let unit = 10_u64.pow(scale);
        format!(
            "{sign}{}.{:0width$}",
            n / unit,
            n % unit,
            width = scale as usize
        )
    };
    if encode(&text) != Some(id) {
        return None;
    }
    Some(Literal::new_typed_literal(text, xsd::DECIMAL).into())
}
