//! Lexicographic rank of signed decimal spellings in a bounded decimal
//! prefix forest. Each whole number roots a full ten-way tree. A node is
//! one spelling and its children append one fractional digit. Preorder
//! visits equal values together, shortest spelling first on the positive side.
//! Reverse the entire negative side, including its distinct negative zeros.
use crate::model::{TermId, id_tag};
use triplelight_rdf::{Literal, Term, vocab::xsd};

const DEPTH: usize = 15;
// Largest multiple of 10^15 whose 16 scales fit in 59 magnitude bits.
// Divisibility makes every tree full through its last permitted level.
const CAP: u64 = 36_000_000_000_000_000;
const BASE: u64 = id_tag::SIGNED_DECIMAL << 60;
const ZERO: u64 = BASE + (1 << 59);
const TOTAL: u64 = CAP * (DEPTH as u64 + 1);
const _: () = assert!(TOTAL <= 1 << 59 && CAP.is_multiple_of(10u64.pow(DEPTH as u32)));

const fn nodes(height: usize) -> u64 {
    (10_u64.pow(height as u32 + 1) - 1) / 9
}

// At height h the deeper scales have each contributed all CAP terms.
// Every remaining scale j contributes whole * 10^j preceding terms.
fn root(whole: u64) -> (u64, usize) {
    let mut h = DEPTH;
    let mut limit = CAP / 10u64.pow(DEPTH as u32);
    while whole >= limit {
        h -= 1;
        limit *= 10;
    }
    ((DEPTH - h) as u64 * CAP + whole * nodes(h), h)
}

/// Preserve the sign, all trailing zeros and up to 15 fractional digits.
/// Unsupported lexical forms and coefficients stay in the dictionary.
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
        || whole.len() > 17
        || !whole.bytes().all(|b| b.is_ascii_digit())
    {
        return None;
    }
    let w = whole.parse::<u64>().ok()?;
    if w >= CAP {
        return None;
    }
    let (mut rank, mut h) = root(w);
    if fraction.len() > h {
        return None;
    }
    for digit in fraction.bytes() {
        if !digit.is_ascii_digit() {
            return None;
        }
        h -= 1;
        rank += 1 + u64::from(digit - b'0') * nodes(h);
    }
    Some(TermId(if negative {
        ZERO - 1 - rank
    } else {
        ZERO + rank
    }))
}

/// The whole spelling and its chain of zero children are exactly its
/// value peers. Both signs of zero must participate at a zero boundary.
pub fn cut(value: i64, after: bool) -> TermId {
    let n = value.unsigned_abs();
    if n >= CAP {
        return TermId(if value < 0 {
            ZERO - TOTAL
        } else {
            ZERO + TOTAL
        });
    }
    let (rank, h) = root(n);
    let peers = h as u64 + 1;
    TermId(if value < 0 || value == 0 && !after {
        ZERO - rank - if after { 0 } else { peers }
    } else {
        ZERO + rank + if after { peers } else { 0 }
    })
}

/// Exact signed coefficient and lexical scale, without allocating a term.
/// The sign of zero is carried separately by the original ID.
pub fn parts(id: TermId) -> Option<(i64, u32)> {
    if id.0 < ZERO - TOTAL || id.0 >= ZERO + TOTAL {
        return None;
    }
    let (sign, rank) = if id.0 < ZERO {
        ('-', ZERO - 1 - id.0)
    } else {
        ('+', id.0 - ZERO)
    };
    let mut h = DEPTH;
    let mut limit = CAP / 10u64.pow(DEPTH as u32);
    let mut offset = 0;
    while rank >= offset + limit * nodes(h) {
        offset += CAP;
        h -= 1;
        limit *= 10;
    }
    let whole = (rank - offset) / nodes(h);
    let mut rem = (rank - offset) % nodes(h);
    let mut coefficient = whole as i64;
    let mut scale = 0;
    while rem > 0 {
        h -= 1;
        let count = nodes(h);
        coefficient = coefficient * 10 + ((rem - 1) / count) as i64;
        rem = (rem - 1) % count;
        scale += 1;
    }
    Some((
        if sign == '-' {
            -coefficient
        } else {
            coefficient
        },
        scale,
    ))
}

pub fn decode(id: TermId) -> Option<Term> {
    let (coefficient, scale) = parts(id)?;
    let sign = if id.0 < ZERO { '-' } else { '+' };
    let n = coefficient.unsigned_abs();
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
    Some(Literal::new_typed_literal(text, xsd::DECIMAL).into())
}

#[cfg(test)]
mod tests;
