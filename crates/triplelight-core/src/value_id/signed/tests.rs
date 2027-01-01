use super::*;
const UNIT: i128 = 1_000_000_000_000_000;

// Independent fixed-grid interpretation. Even the largest whole times
// 10^15 fits i128. Check the code gaps and every height transition.
fn check(id: TermId) -> i128 {
    let Some(Term::Literal(lit)) = decode(id) else {
        panic!("invalid {id:?}")
    };
    assert_eq!(lit.datatype(), xsd::DECIMAL);
    let text = lit.value();
    assert_eq!(encode(text), Some(id), "{text}");
    let (w, f) = text[1..].split_once('.').unwrap_or((&text[1..], ""));
    let n = format!("{w}{f}").parse::<i128>().unwrap() * 10i128.pow(15 - f.len() as u32);
    let value = if text.starts_with('-') { -n } else { n };
    let int = (value / UNIT) as i64;
    for k in [int - 1, int, int + 1] {
        assert_eq!(id < cut(k, false), value < i128::from(k) * UNIT);
        assert_eq!(id < cut(k, true), value <= i128::from(k) * UNIT);
    }
    value
}

#[test]
fn adjacent_ranks_at_all_heights_and_across_domain() {
    assert!(decode(TermId(ZERO - TOTAL - 1)).is_none());
    assert!(decode(TermId(ZERO + TOTAL)).is_none());
    let mut ranks = vec![0, 1, TOTAL - 1];
    for h in 0..=DEPTH {
        let edge = (DEPTH - h) as u64 * CAP + (CAP / 10u64.pow(h as u32)) * nodes(h);
        ranks.push(edge - 1);
        if edge < TOTAL {
            ranks.push(edge)
        }
    }
    let mut state = 123u64;
    for _ in 0..20000 {
        state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
        ranks.push(state % TOTAL);
    }
    for r in ranks {
        for id in [ZERO + r, ZERO - 1 - r] {
            let a = check(TermId(id));
            if id + 1 < ZERO + TOTAL {
                assert!(a <= check(TermId(id + 1)))
            }
        }
    }
}

#[test]
fn no_aliases_or_rounding() {
    for invalid in [
        "",
        "1",
        "--3",
        "+",
        "+.2",
        "+1.",
        "+01",
        "-0e1",
        "+3.0.1",
        "+36000000000000000",
        "+36.000000000000000",
        "+0.0000000000000001",
        "-３",
    ] {
        assert_eq!(encode(invalid), None, "{invalid}");
    }
    for n in [-1, 0, 1, 36, 360, 35999999999999999] {
        let begin = cut(n, false).0;
        let end = cut(n, true).0;
        assert!(end > begin && end - begin <= 32);
        for id in begin..end {
            assert_eq!(check(TermId(id)), i128::from(n) * UNIT)
        }
    }
}
