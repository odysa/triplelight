use super::InlineNum;

pub mod promotion;

const BIAS: i64 = 1 << 59;

fn biased(value: i64) -> Option<u64> {
    (-BIAS..BIAS)
        .contains(&value)
        .then(|| (value + BIAS) as u64)
}

pub(super) fn signed(payload: u64) -> i64 {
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

pub(super) fn integer(text: &str) -> Option<u64> {
    sign(text, magnitude(text.strip_prefix('-').unwrap_or(text))?)
}

// Fixed millionths admit exact prices and scores. Use the executor's decimal
// spelling, including ".0" for a whole number. Never truncate a seventh digit.
const UNIT: i64 = 1_000_000;

pub(super) fn decimal(text: &str) -> Option<u64> {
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

pub(super) fn parts(payload: u64) -> InlineNum {
    let mut coefficient = signed(payload);
    let mut scale = 6;
    while scale > 0 && coefficient % 10 == 0 {
        scale -= 1;
        coefficient /= 10;
    }
    InlineNum::Decimal { coefficient, scale }
}

pub(super) fn decimal_text(payload: u64) -> String {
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

pub(super) fn double(text: &str) -> Option<u64> {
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

pub(super) fn float(payload: u64) -> Option<f64> {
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
