//! Prefix preservation above the minimum header price. Keep every
//! refusal and placement error. The weak policy is a negative control.
use super::super::super::LONG;
use super::{Scratch, Triplet, UNBOUND, attempt, checkpoint, id, product};

pub(super) fn fixture(
    profile: &str,
    n: usize,
    m: usize,
    late: usize,
    order: &str,
) -> (Vec<Triplet>, Vec<Triplet>) {
    if profile != "step" {
        return checkpoint::fixture(profile, n, m, late, order);
    }
    assert_eq!((m, n, order), (258, 48, "back"));
    let mut probes = Vec::new();
    let mut build = Vec::new();
    for (key, value, count, copies, hits) in [(id(1), id(4), 44, 6, m), (id(6), LONG, n, 12, late)]
    {
        assert_eq!(hits % copies, 0);
        let matched = hits / copies;
        probes.extend(std::iter::repeat_n([key, id(2), UNBOUND], count - matched));
        probes.extend(std::iter::repeat_n([key, UNBOUND, id(3)], matched));
        build.extend(std::iter::repeat_n([key, value, id(5)], count - copies));
        build.extend(std::iter::repeat_n([key, value, id(3)], copies));
    }
    (probes, build)
}

#[test]
fn reprice_protects_every_installation_against_later_failure() {
    let scratch = Scratch::new("reprice");
    let mut count = 0;
    let mut failures = Vec::new();
    let run = |profile: &str, n, m, late, order: &str, prices: &[u16]| {
        let (left, right) = fixture(profile, n, m, late, order);
        let expected = product(&left, &right);
        assert_eq!(expected.len(), m + late);
        let mut modes = vec![String::from("hold")];
        modes.extend(prices.iter().map(|v| format!("pay{v}")));
        if profile == "via" {
            modes.push(String::from("weak"));
        }
        if order == "back"
            && matches!(
                (profile, late),
                ("wide", 287) | ("compressed", 219) | ("step", 528) | ("via", 249)
            )
        {
            for policy in ["hold", "pay65535", "weak"] {
                if policy == "weak" && profile != "via" {
                    continue;
                }
                for at in ["first", "second"] {
                    if at == "second" && !matches!(profile, "step" | "via") {
                        continue;
                    }
                    for array in ["rows", "tags"] {
                        modes.push(format!("{policy}_fail_{array}_{at}"));
                    }
                }
            }
        }
        let mut baseline = std::collections::BTreeMap::new();
        for mode in &modes {
            let (ok, valid, body) = attempt(&scratch, "narrow", mode, &left, &right, &expected);
            let line = format!("{profile} {n} {m} {late} {order} {body}");
            eprintln!("reprice-check {line}");
            let fault = mode.split_once("_fail_").map(|(_, suffix)| suffix);
            let reference = *baseline.entry(fault).or_insert(ok);
            let result = match (
                profile,
                mode.starts_with("pay"),
                mode.starts_with("weak"),
                fault.is_some_and(|x| x.ends_with("second")),
            ) {
                ("step", true, _, true) => !reference && ok,
                ("via", _, true, true) => reference && !ok,
                _ => reference == ok,
            };
            if !valid || !result {
                failures.push(line);
            }
            count += 1;
        }
    };
    cases(run);
    assert_eq!(count, 150);
    assert!(failures.is_empty(), "{failures:?}");
}

#[test]
fn reprice_does_not_buy_entry_to_a_tentative_scan() {
    use super::super::super::{CAP, invoke};
    let scratch = Scratch::new("reprice-gate");
    let (left, right) = fixture("wide", 412, 258, 287, "back");
    let expected = product(&left, &right);
    for extra in [0, u16::MAX] {
        let budget = scratch
            .budget(CAP)
            .with_inline_packed_spills()
            .with_streaming_join_scratch(true, true)
            .with_packed_join_index()
            .with_priced_checkpoint_spill_growth(1, extra);
        let rows = invoke(&budget, "narrow", &left, &right, true, || {});
        assert!(
            rows.iter()
                .map(Vec::as_slice)
                .eq(expected.iter().map(|r| r.as_slice()))
        );
        let r = budget.report().unwrap();
        // The 16,480 file bytes exceed the 12,384 minimum header
        // price even though full retention can buy 26,160 bytes.
        assert_eq!(r.spill_trials, 0);
        assert_eq!(r.spill_replacement_committed_bytes, 258 * 48);
        scratch.clean(&budget);
    }
}

pub(super) fn cases(mut run: impl FnMut(&str, usize, usize, usize, &str, &[u16])) {
    for (late, order) in [(270, "back"), (287, "back"), (288, "back"), (287, "front")] {
        run(
            "wide",
            412,
            258,
            late,
            order,
            &[0, 47, 48, 672, 13775, 13776, 65535],
        );
    }
    for (m, late) in [(258, 441), (258, 444), (297, 402), (298, 402)] {
        run("fan", 185, m, late, "back", &[0, 48, 2495, 2496, 65535]);
    }
    run("fan", 185, 299, 399, "back", &[0, 48, 2447, 2448, 65535]);
    for late in [435, 438] {
        for order in ["front", "back"] {
            run(
                "compressed",
                256,
                258,
                late,
                order,
                &[0, 48, 2447, 2448, 65535],
            );
        }
    }
    run(
        "compressed",
        256,
        296,
        219,
        "back",
        &[0, 48, 2447, 2448, 65535],
    );
    for late in [504, 528, 540] {
        run("step", 48, 258, late, "back", &[0, 48, 4799, 4800, 65535]);
    }
    for late in [249, 300] {
        run("via", 185, 399, late, "back", &[0, 48, 1152, 65535]);
    }
}
