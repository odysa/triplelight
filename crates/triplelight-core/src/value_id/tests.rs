use super::*;
use std::ops::Bound::{Excluded, Included, Unbounded};
use triplelight_rdf::{LiteralRef, NamedNodeRef};

fn check(datatype: NamedNodeRef<'_>, text: &str) -> TermId {
    let source = LiteralRef::new_typed_literal(text, datatype);
    let id = try_encode_canonical(source).unwrap_or_else(|| panic!("rejected {source}"));
    assert!(valid(id));
    assert_eq!(decode_inline(id), Some(Term::Literal(source.into_owned())));
    id
}

fn ordered(datatype: NamedNodeRef<'_>, tag: u64, values: &[&str]) {
    let ids: Vec<_> = values.iter().map(|v| check(datatype, v)).collect();
    assert!(ids.iter().all(|&id| id_tag::of(id) == tag));
    assert!(ids.windows(2).all(|pair| pair[0] < pair[1]));
}

#[test]
fn boundaries_and_order() {
    ordered(xsd::BOOLEAN, 5, &["false", "true"]);
    ordered(
        xsd::INTEGER,
        6,
        &[
            "-576460752303423488",
            "-2",
            "-1",
            "0",
            "1",
            "11",
            "576460752303423487",
        ],
    );
    ordered(
        xsd::DECIMAL,
        7,
        &[
            "-576460752303.423488",
            "-1.0",
            "-0.000001",
            "0.0",
            "0.000001",
            "0.025",
            "10.0",
            "576460752303.423487",
        ],
    );
    ordered(
        xsd::DOUBLE,
        8,
        &[
            "-1.0E19",
            "-1.25E0",
            "-1.0E-18",
            "0.0E0",
            "1.0E-18",
            "1.1E0",
            "1.1000000000000003E0",
            "1.0E19",
        ],
    );
    ordered(
        xsd::DATE,
        9,
        &[
            "-9999-12-31",
            "-0004-02-29",
            "-0001-12-31",
            "0001-01-01",
            "2000-02-29",
            "9999-12-31",
        ],
    );
    ordered(
        xsd::DATE_TIME,
        10,
        &[
            "-9999-01-01T00:00:00",
            "-0001-12-31T23:59:59.999999",
            "0001-01-01T00:00:00",
            "2000-02-29T23:59:59.000001",
            "2000-02-29T23:59:59.1",
            "2000-03-01T00:00:00",
            "9999-12-31T23:59:59.999999",
        ],
    );
    assert_eq!(
        inline_num(check(xsd::DECIMAL, "-0.000012")),
        Some(InlineNum::Decimal {
            coefficient: -12,
            scale: 6
        })
    );
    assert_eq!(
        inline_num(check(xsd::DECIMAL, "1.0")),
        Some(InlineNum::Decimal {
            coefficient: 1,
            scale: 0
        })
    );
    assert_eq!(
        inline_num(check(xsd::INTEGER, "-12")),
        Some(InlineNum::Integer(-12))
    );
    assert_eq!(inline_num(check(xsd::BOOLEAN, "true")), None);
}

#[test]
fn lexical_aliases_and_unsupported_forms_must_be_interned_verbatim() {
    fn reject(datatype: NamedNodeRef<'_>, values: &[&str]) {
        for &v in values.iter().chain(
            [
                "",
                " ",
                "+",
                "-",
                "٠",
                "🦀",
                "1\n",
                " true",
                "2000-02-29 ",
                "1234567890é",
            ]
            .iter(),
        ) {
            assert_eq!(
                try_encode_canonical(LiteralRef::new_typed_literal(v, datatype)),
                None,
                "{v:?}"
            );
        }
    }
    reject(xsd::BOOLEAN, &["0", "1", "True", "FALSE"]);
    reject(
        xsd::INTEGER,
        &[
            "01",
            "-00",
            "+0",
            "+5",
            "-0",
            "1.0",
            "576460752303423488",
            "-576460752303423489",
            "-9223372036854775808",
        ],
    );
    reject(
        xsd::DECIMAL,
        &[
            "01.0",
            "1.00",
            "1.10",
            "-0.0",
            "+1.1",
            "1",
            ".5",
            "1.",
            "0.0000001",
            "1.+1",
            "1e3",
            "576460752303.423488",
            "-576460752303.423489",
            "9223372036854.999999",
        ],
    );
    reject(
        xsd::DOUBLE,
        &[
            "NaN",
            "-Inf",
            "INF",
            "-INF",
            "-0.0",
            "-0.0E0",
            "+1.0E0",
            "1.0",
            "1.0e0",
            "1E0",
            "1.00E0",
            "1.000000000000000001E0",
            "1.0E-30",
            "1.0E20",
            "1.0E500",
            "1.0E-500",
        ],
    );
    reject(
        xsd::DATE,
        &[
            "1900-02-29",
            "2001-02-29",
            "0000-01-01",
            "-0000-01-01",
            "+2020-01-01",
            "02000-01-01",
            "2020-02-29Z",
            "2020-02-29+01:00",
            "2021-00-01",
            "2021-13-01",
            "2000-04-31",
            "2021-01-00",
        ],
    );
    reject(
        xsd::DATE_TIME,
        &[
            "2012-01-01T00:00:00Z",
            "2020-01-01T00:00:00-08:00",
            "2001-02-29T00:00:00",
            "2000-01-01T24:00:00",
            "2000-01-01T00:60:00",
            "2000-01-01T00:00:60",
            "2000-01-01T00:00:00.10",
            "2000-01-01T00:00:00.0000001",
            "2000-01-01T00:00:00.0",
        ],
    );
    for ty in [
        xsd::INT,
        xsd::FLOAT,
        xsd::STRING,
        xsd::UNSIGNED_INT,
        xsd::DATE_TIME_STAMP,
    ] {
        reject(ty, &["1", "1.0E0", "2020-01-01T00:00:00"]);
    }
    assert_eq!(try_encode_canonical(xsd::INTEGER), None);
    let language = Literal::new_language_tagged_literal("1", "en").unwrap();
    assert_eq!(try_encode_canonical(&language), None);
}

#[test]
fn generated_integer_and_decimal_pairs_compare_as_exact_coefficients() {
    let mut state = 17u64;
    let mut last = (0i64, check(xsd::INTEGER, "0"), check(xsd::DECIMAL, "0.0"));
    for _ in 0..20_000 {
        state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
        let x = (state as i64) >> 4;
        let integer = check(xsd::INTEGER, &x.to_string());
        let sign = if x < 0 { "-" } else { "" };
        let fixed = format!("{sign}{}.{:06}", x.abs() / 1_000_000, x.abs() % 1_000_000);
        let stripped = fixed.trim_end_matches('0');
        let text = if stripped.ends_with('.') {
            &fixed[..stripped.len() + 1]
        } else {
            stripped
        };
        let decimal = check(xsd::DECIMAL, text);
        assert_eq!(x.cmp(&last.0), integer.cmp(&last.1));
        assert_eq!(x.cmp(&last.0), decimal.cmp(&last.2));
        let Some(InlineNum::Decimal { coefficient, scale }) = inline_num(decimal) else {
            panic!()
        };
        assert_eq!(coefficient * 10i64.pow(6 - scale), x);
        last = (x, integer, decimal);
    }
}

#[test]
fn every_binary_exponent_edge_preserves_all_mantissa_bits_or_declines() {
    for negative in [true, false] {
        let mut last = None;
        for exponent in 0..=2046u64 {
            for fraction in [0, 1, 2, (1 << 51) - 1, 1 << 51, (1 << 52) - 1] {
                let bits = (u64::from(negative) << 63) | (exponent << 52) | fraction;
                let n = f64::from_bits(bits);
                let text = number::scientific(n);
                if !(960..=1086).contains(&exponent) && bits != 0 {
                    assert!(
                        try_encode_canonical(LiteralRef::new_typed_literal(&text, xsd::DOUBLE))
                            .is_none()
                    );
                    continue;
                }
                let id = check(xsd::DOUBLE, &text);
                let Some(InlineNum::Double(back)) = inline_num(id) else {
                    panic!()
                };
                assert_eq!(back.to_bits(), bits);
                if let Some(old) = last {
                    assert_eq!(id < old, negative);
                    assert_ne!(id, old);
                }
                last = Some(id);
            }
        }
    }
}

#[test]
fn complete_gregorian_cycle_and_invalid_holes() {
    let mut count = 0;
    let mut last = TermId(0);
    for year in 2000..2400 {
        for month in 1..=12 {
            for day in 1..=31 {
                let date = format!("{year}-{month:02}-{day:02}");
                let leap = year % 4 == 0 && ![2100, 2200, 2300].contains(&year);
                let end = [
                    31,
                    28 + usize::from(leap),
                    31,
                    30,
                    31,
                    30,
                    31,
                    31,
                    30,
                    31,
                    30,
                    31,
                ][month - 1];
                if day > end {
                    assert!(
                        try_encode_canonical(LiteralRef::new_typed_literal(&date, xsd::DATE))
                            .is_none()
                    );
                    assert!(decode_inline(TermId(last.0 + (day - end) as u64)).is_none());
                } else {
                    let id = check(xsd::DATE, &date);
                    assert!(id > last);
                    last = id;
                    count += 1;
                }
            }
        }
    }
    assert_eq!(count, 146_097);
}

#[test]
fn half_open_bounds_cover_unbounded_extreme_empty_and_discrete_intervals() {
    let a = check(xsd::INTEGER, "-576460752303423488");
    let b = check(xsd::INTEGER, "576460752303423487");
    let next = TermId(id_tag::INLINE_DEC << 60);
    assert_eq!(inline_range_bounds(Included(a), Included(b)), Some(a..next));
    assert_eq!(inline_range_bounds(Unbounded, Excluded(a)), Some(a..a));
    assert_eq!(
        inline_range_bounds(Excluded(b), Unbounded),
        Some(next..next)
    );
    assert!(
        inline_range_bounds(Included(b), Included(a))
            .unwrap()
            .is_empty()
    );
    assert_eq!(inline_range_bounds(Included(a), Included(next)), None);
    assert_eq!(inline_range_bounds(Unbounded, Unbounded), None);
    for i in -5..=5 {
        for j in -5..=5 {
            let lo = check(xsd::INTEGER, &i.to_string());
            let hi = check(xsd::INTEGER, &j.to_string());
            for x in -6..=6 {
                let id = check(xsd::INTEGER, &x.to_string());
                for (l, r) in [(Included(lo), i <= x), (Excluded(lo), i < x)] {
                    for (u, q) in [(Included(hi), x <= j), (Excluded(hi), x < j)] {
                        assert_eq!(inline_range_bounds(l, u).unwrap().contains(&id), r && q);
                    }
                }
            }
        }
    }
}

#[test]
fn every_tag_and_malformed_payload_is_safe() {
    for tag in 0..16 {
        for payload in [0, 1, 2, MASK / 2, MASK - 1, MASK] {
            let id = TermId(tag << 60 | payload);
            let term = decode_inline(id);
            assert_eq!(term.is_some(), valid(id));
            if let Some(term) = term {
                assert_eq!(try_encode_canonical(&term), Some(id));
            } else {
                assert!(inline_num(id).is_none());
                assert!(inline_range_bounds(Excluded(id), Unbounded).is_none());
            }
        }
    }
}

#[test]
fn mixed_exact_cuts_handle_negative_fractions_saturation_and_strictness() {
    let bias = 1i128 << 59;
    let cases = [
        -bias,
        -bias + 1,
        -10_000_001,
        -1_000_000,
        -999_999,
        -1,
        0,
        1,
        999_999,
        1_000_000,
        1_000_001,
        bias - 2,
        bias - 1,
    ];
    let tags = [(id_tag::INLINE_INT, 1_000_000i128), (id_tag::INLINE_DEC, 1)];
    for (from, unit) in tags {
        for (to, step) in tags {
            for k in cases {
                let endpoint = TermId((from << 60) | (k + bias) as u64);
                for after in [false, true] {
                    let cut = fixed_cut(endpoint, to, after).unwrap();
                    let offset = i128::from(cut.0) - i128::from(to << 60) - bias;
                    assert!((-bias..=bias).contains(&offset));
                    let satisfies = |x: i128| {
                        if after {
                            x * step > k * unit
                        } else {
                            x * step >= k * unit
                        }
                    };
                    assert!(offset == bias || satisfies(offset));
                    assert!(offset == -bias || !satisfies(offset - 1));
                    for x in cases {
                        let candidate = TermId((to << 60) | (x + bias) as u64);
                        assert_eq!(candidate >= cut, satisfies(x));
                    }
                }
            }
        }
    }
    assert!(fixed_cut(check(xsd::DOUBLE, "1.0E0"), id_tag::INLINE_INT, false).is_none());
    assert!(fixed_cut(check(xsd::INTEGER, "1"), id_tag::INLINE_DBL, true).is_none());
    assert_eq!(calendar_year(check(xsd::DATE, "-0400-02-29")), Some(-400));
    assert_eq!(
        calendar_year(check(xsd::DATE_TIME, "0999-01-01T00:00:00")),
        Some(999)
    );
    assert_eq!(calendar_year(check(xsd::INTEGER, "0")), None);
}
