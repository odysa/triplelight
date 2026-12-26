use super::{INLINE_DBL, INLINE_DEC, INLINE_INT, TermId, cut, decimal_to_binary64};
use crate::value_id::{decode_inline, valid};
use triplelight_rdf::Term;

const BIAS: i128 = 1 << 59;

fn key(tag: u64, signed: i128) -> TermId {
    TermId((tag << 60) | (signed + BIAS) as u64)
}

fn binary(id: TermId) -> f64 {
    let Some(Term::Literal(lit)) = decode_inline(id) else {
        panic!("invalid numeric key")
    };
    lit.value().parse().unwrap()
}

fn check_neighbors(bound: TermId, target: u64) {
    // An independent predicate at the two sides of a cut is sufficient
    // on each monotone domain. Skip unassigned codes at the edges.
    let threshold = binary(bound);
    for after in [false, true] {
        let first = cut(bound, target, after).unwrap();
        let base = target << 60;
        let end = (target + 1) << 60;
        assert!((base..=end).contains(&first.0));
        for raw in [base, first.0 - 1, first.0, end - 1] {
            let current = TermId(raw);
            if raw < base || raw >= end || !valid(current) {
                continue;
            }
            let value = binary(current);
            let accepts = if after {
                value > threshold
            } else {
                value >= threshold
            };
            assert_eq!(
                current >= first,
                accepts,
                "{bound:?} {current:?} {first:?} {after}"
            );
        }
    }
}

#[test]
fn all_exponent_edges_and_tie_parities() {
    let step = 1i128 << 52;
    for bucket in 0..127 {
        for offset in [0, 1, 2, step / 2, step - 3, step - 2, step - 1] {
            for sign in [-1, 1] {
                let d = key(INLINE_DBL, sign * (1 + bucket * step + offset));
                assert!(valid(d));
                for target in [INLINE_INT, INLINE_DEC, INLINE_DBL] {
                    check_neighbors(d, target);
                }
            }
        }
    }
    for target in [INLINE_INT, INLINE_DEC, INLINE_DBL] {
        check_neighbors(key(INLINE_DBL, 0), target);
    }
}

#[test]
fn true_and_false_float_neighbors_at_fixed_endpoints() {
    for bound in [-BIAS, -BIAS + 1, -1, 0, 1, BIAS - 1] {
        for tag in [INLINE_INT, INLINE_DEC] {
            check_neighbors(key(tag, bound), INLINE_DBL);
        }
    }
    // Exact decimal ordering must survive conversion across scale changes.
    for base in [34_359_738_368_000_020, 274_877_906_944_000_400] {
        for value in base - 130..=base + 130 {
            for sign in [-1, 1] {
                let endpoint = key(INLINE_DEC, value * sign);
                check_neighbors(endpoint, INLINE_DBL);
                let first = cut(endpoint, INLINE_DBL, false).unwrap();
                assert_eq!(binary(first), binary(endpoint));
                check_neighbors(first, INLINE_DEC);
            }
        }
    }
}

#[test]
fn integer_plateaus_include_even_ties_at_both_powers_of_two() {
    let x = 1i128 << 53;
    let d = cut(key(INLINE_INT, x), INLINE_DBL, false).unwrap();
    assert_eq!(cut(d, INLINE_INT, false), Some(key(INLINE_INT, x)));
    assert_eq!(cut(d, INLINE_INT, true), Some(key(INLINE_INT, x + 2)));
    let y = 1i128 << 58;
    let d = cut(key(INLINE_INT, y), INLINE_DBL, false).unwrap();
    assert_eq!(cut(d, INLINE_INT, false), Some(key(INLINE_INT, y - 16)));
    assert_eq!(cut(d, INLINE_INT, true), Some(key(INLINE_INT, y + 33)));
    let n = cut(key(INLINE_INT, -y), INLINE_DBL, false).unwrap();
    assert_eq!(cut(n, INLINE_INT, false), Some(key(INLINE_INT, -y - 32)));
    assert_eq!(cut(n, INLINE_INT, true), Some(key(INLINE_INT, -y + 17)));
}

#[test]
fn fixed_type_conversions_do_not_collapse_adjacent_values() {
    for n in [
        -BIAS,
        -BIAS + 1,
        -1_000_001,
        -1_000_000,
        -999_999,
        -1,
        0,
        1,
        999_999,
        1_000_000,
        1_000_001,
        BIAS - 1,
    ] {
        for (src, a) in [(INLINE_INT, 1_000_000), (INLINE_DEC, 1)] {
            for (dst, b) in [(INLINE_INT, 1_000_000), (INLINE_DEC, 1)] {
                for after in [false, true] {
                    let x = cut(key(src, n), dst, after).unwrap();
                    let q = i128::from(x.0 - (dst << 60)) - BIAS;
                    let ok = |m| if after { m * b > n * a } else { m * b >= n * a };
                    assert!((-BIAS..=BIAS).contains(&q));
                    assert!(q == BIAS || ok(q));
                    assert!(q == -BIAS || !ok(q - 1));
                }
            }
        }
    }
}

#[test]
fn single_rounding_matches_independent_decimal_parsing() {
    let compare = |n: i128, scale: u32| {
        let expected: f64 = format!("{n}e-{scale}").parse().unwrap();
        let actual = decimal_to_binary64(n, scale).unwrap();
        assert_eq!(actual.to_bits(), expected.to_bits(), "{n}e-{scale}");
    };
    let mut x = 13u128;
    for scale in 0..=28 {
        for n in [
            0,
            1,
            -1,
            (1 << 96) - 1,
            1 - (1 << 96),
            34_359_738_368_000_020,
            -274_877_906_944_000_400,
        ] {
            compare(n, scale);
        }
        for i in 0..512 {
            x = x
                .wrapping_mul(6364136223846793005)
                .wrapping_add(1442695040888963407);
            let n = (x >> (32 + i % 96)) as i128;
            compare(n, scale);
            compare(-n, scale);
        }
    }
    // Ties including a carry into the next exponent.
    for i in -10..=10 {
        compare(((1i128 << 54) + i) * 10, 1);
        compare(((1i128 << 53) + i) * 1_000_000, 6);
    }
}

#[test]
fn malformed_cuts_fail_closed() {
    for tag in [0, 1, 3, 5, 9, 10, 13, 14, 15] {
        assert_eq!(cut(key(tag, 0), INLINE_INT, false), None);
        assert_eq!(cut(key(INLINE_INT, 0), tag, true), None);
    }
    assert_eq!(cut(key(INLINE_INT, 0), u64::MAX, true), None);
    for n in [-BIAS, BIAS - 1] {
        for tag in [INLINE_INT, INLINE_DEC, INLINE_DBL] {
            assert_eq!(cut(key(INLINE_DBL, n), tag, true), None);
        }
    }
    for n in [i128::MIN, i128::MAX, 1 << 96, -(1 << 96)] {
        assert_eq!(decimal_to_binary64(n, 0), None);
    }
    assert_eq!(decimal_to_binary64(1, 29), None);
}
