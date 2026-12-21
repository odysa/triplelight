//! Verify actual bags, fallback after a failed second step and the
//! consequences of losing the original completion guarantee.
use super::{
    Scratch, attempt,
    contraction::{controls, multiplicity},
    product,
};

const CORE: &[&str] = &["single", "single_credit", "double", "double_credit"];

pub(super) fn fresh(mut run: impl FnMut(&str, usize, usize, usize)) {
    for late in [0, 249, 252, 300, 303] {
        run("via", 185, 399, late);
    }
    for late in [63, 64, 70, 71, 84, 85] {
        run("jump", 185, 500, late);
    }
    for late in [1, 15, 16, 29, 30, 36, 37, 51, 52] {
        run("risk", 256, 513, late);
    }
    for late in [0, 660, 664, 696, 700] {
        run("small", 185, 2, late);
    }
    run("tiny", 1, 1, 1);
}

#[test]
fn arbitrary_safe_replacements_are_covered_by_at_most_two_transactions() {
    let scratch = Scratch::new("repack");
    let mut failures = Vec::new();
    let mut trials = 0;
    let mut run = |profile: &str, n, early, late, fresh: bool| {
        let (left, right) = multiplicity(profile, n, early, late);
        let expected = product(&left, &right);
        assert_eq!(expected.len(), early + late);
        let extra: &[&str] = match profile {
            "via" => &[
                "fail_rows_first",
                "fail_tags_first",
                "fail_rows_second",
                "fail_tags_second",
            ],
            "risk" => &["unguarded", "unguarded_fail"],
            "small" => &["uncapped"],
            _ => &[],
        };
        let mut previous = false;
        for mode in fresh
            .then_some("prior")
            .into_iter()
            .chain(CORE.iter().copied())
            .chain(extra.iter().copied())
        {
            let (ok, valid, body) = attempt(&scratch, "narrow", mode, &left, &right, &expected);
            trials += 1;
            let line = format!("{profile} {n} {early} {late} {body}");
            eprintln!("repack-check {line}");
            // Either admission relaxation can only enlarge the feasible
            // set. The optional fault and guard-removal controls have
            // separate exact forecasts in the receipt verifier.
            let preserves = mode != "double_credit" || !previous || ok;
            if !valid || !preserves {
                failures.push(line);
            }
            previous |= ok;
        }
    };
    controls(|profile, n, early, late| run(profile, n, early, late, false));
    fresh(|profile, n, early, late| run(profile, n, early, late, true));
    assert_eq!(trials, 405);
    assert!(failures.is_empty(), "{failures:?}");
}

#[test]
fn matched_continuations_hide_their_output_size_until_the_last_probe_file() {
    let (left, right) = multiplicity("via", 185, 399, 0);
    for late in [0, 249, 252, 300, 303] {
        let (a, b) = multiplicity("via", 185, 399, late);
        assert_eq!(b, right);
        assert_eq!(&a[..513], &left[..513]);
        assert_eq!(a.len(), left.len());
        assert!(a.iter().flatten().all(|v| v.0.rotate_left(4) < 256));
        assert_eq!(product(&a, &b).len(), 399 + late);
    }
}
