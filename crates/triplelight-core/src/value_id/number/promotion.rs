//! Half-open numeric FILTER cuts across the three inline domains.
//!
//! Integer and decimal comparison is exact. With a double operand the
//! other value is rounded **once** to binary64, nearest with ties to even.
//! The scalar evaluator must use that same conversion for residual values.
//! These cuts do not define ORDER BY, sameTerm or aggregate arithmetic.

use super::{BIAS, UNIT, binary64, float, signed};
use crate::model::{
    TermId,
    id_tag::{self, INLINE_DBL, INLINE_DEC, INLINE_INT},
};

#[cfg(test)]
mod tests;

/// Correctly round a decimal with a 96-bit magnitude and scale up to 28.
/// Return None outside that domain. Zero has no sign in this representation.
pub fn decimal_to_binary64(coefficient: i128, scale: u32) -> Option<f64> {
    let magnitude = coefficient.unsigned_abs();
    if scale > 28 || magnitude >= 1 << 96 {
        return None;
    }
    let divisor = 10u128.pow(scale);
    // All significant digits of both operands fit. Division does the
    // sole rounding. Integers can always use the native conversion.
    if scale == 0 {
        return Some(coefficient as f64);
    }
    if magnitude <= 1 << 53 && divisor <= 1 << 53 {
        return Some(coefficient as f64 / divisor as f64);
    }
    if magnitude == 0 {
        return Some(0.0);
    }

    // Normalize the quotient into [1,2). Both shifted operands fit in
    // 96 bits before the correction. Every nonzero result is normal.
    let mut exponent = magnitude.ilog2() as i32 - divisor.ilog2() as i32;
    let mut numerator = magnitude << (-exponent).max(0);
    let denominator = divisor << exponent.max(0);
    if numerator < denominator {
        numerator <<= 1;
        exponent -= 1;
    }
    // Each remainder has fewer than 2^96 possible values. Two limbs
    // yield all fraction bits without a shifted 148-bit dividend.
    let mut remainder = numerator - denominator;
    let mut significand = 1u64;
    for _ in 0..2 {
        remainder <<= 26;
        significand = (significand << 26) | (remainder / denominator) as u64;
        remainder %= denominator;
    }
    let twice = remainder * 2;
    significand += u64::from(twice > denominator || (twice == denominator && significand & 1 != 0));
    // Include the leading bit in the addition. A carry goes directly
    // into the exponent, including at a power-of-two rounding boundary.
    let bits = (((exponent + 1022) as u64) << 52) + significand;
    let result = f64::from_bits(bits);
    Some(if coefficient < 0 { -result } else { result })
}

/// First key in `target` whose promoted value is at least `bound`
/// (strictly greater when `after` is true). The result may be the
/// exclusive end of the target tag. Reject malformed endpoints and
/// unsupported domains. Callers must keep unproved domains in the scan.
pub fn cut(bound: TermId, target: u64, after: bool) -> Option<TermId> {
    let source = id_tag::of(bound);
    let payload = bound.0 & crate::value_id::MASK;
    if target == INLINE_DBL {
        let key = match source {
            INLINE_DBL => {
                float(payload)?;
                payload
            }
            INLINE_INT => binary64(signed(payload) as f64)?,
            INLINE_DEC => binary64(decimal_to_binary64(
                i128::from(signed(payload)),
                UNIT.ilog10(),
            )?)?,
            _ => return None,
        };
        return Some(TermId((target << 60) + key + u64::from(after)));
    }

    // Lattice coordinates are integers or millionths. Products of a
    // decoded fixed-point coordinate and either scale fit in i128.
    let units = |tag| match tag {
        INLINE_INT => Some(1i128),
        INLINE_DEC => Some(i128::from(UNIT)),
        _ => None,
    };
    let target_units = units(target)?;
    let first = if source == INLINE_DBL {
        inverse_rounding(float(payload)?, target_units, after)
    } else {
        let n = i128::from(signed(payload)) * target_units;
        let d = units(source)?;
        n.div_euclid(d) + i128::from(after || n.rem_euclid(d) != 0)
    };
    let offset = (first + i128::from(BIAS)).clamp(0, 1 << 60);
    Some(TermId((target << 60) + offset as u64))
}

/// Invert rounding on a fixed lattice at one valid inline double.
/// Adjacent lattice points are far enough apart to keep zero unique.
fn inverse_rounding(value: f64, units: i128, after: bool) -> i128 {
    if value == 0.0 {
        return i128::from(after);
    }
    // For a negative bound, reverse the comparison and reflect the first
    // key on the positive lattice into the successor of the last rejected key.
    let negative = value.is_sign_negative();
    let upper = after != negative;
    let bits = value.abs().to_bits();
    let exponent = (bits >> 52) as i32 - 1023;
    let leading = 1 << 52;
    let sig = (bits & (leading - 1)) | leading;

    // Express the chosen midpoint in quarter ULPs. At a power of two
    // the preceding bin has half the spacing. The decoded exponent is
    // in [-63,63], so the denominator takes at most 118 bits and the
    // scaled numerator takes fewer than 86 even after the left shift.
    let midpoint = if upper {
        4 * sig + 2
    } else if sig == leading {
        4 * sig - 1
    } else {
        4 * sig - 2
    };
    let shift = 54 - exponent;
    let n = (i128::from(midpoint) * units) << (-shift).max(0);
    let floor = n >> shift.max(0);
    // At an exact midpoint the endpoint wins precisely when even.
    let strict = upper == (sig & 1 == 0);
    let exact = (floor << shift.max(0)) == n;
    let first = floor + i128::from(strict || !exact);
    if negative { 1 - first } else { first }
}
