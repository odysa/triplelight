//! Compare true per-pair prices with grouped observations and
//! prefix upper bounds on the very same immutable runs.
use super::super::super::{CAP, invoke};
use super::{Scratch, Triplet, attempt, product, reprice};
use crate::{Interrupt, limits::Interrupted};
use std::panic::{AssertUnwindSafe, catch_unwind};

const MODES: &[&str] = &[
    "hold", "pay65535", "value1", "value8", "value32", "value128", "all1", "all128",
];
const GAP: &[&str] = &["hold", "pay672", "bounded1"];

fn fixture(
    profile: &str,
    n: usize,
    m: usize,
    late: usize,
    order: &str,
) -> (Vec<Triplet>, Vec<Triplet>) {
    let Some(number) = order.strip_prefix("gap") else {
        return reprice::fixture(profile, n, m, late, order);
    };
    let cut = number.parse::<usize>().unwrap();
    let hits = if profile == "compressed" {
        late / 3
    } else {
        late
    };
    assert!((1..hits).contains(&cut));
    let (mut left, right) = reprice::fixture(profile, n, m, late, "front");
    left[513 + cut..].rotate_left(hits - cut);
    (left, right)
}

#[test]
fn observed_prices_preserve_the_full_bag_including_the_last_partner() {
    let scratch = Scratch::new("observed");
    let mut count = 0;
    let mut failures = Vec::new();
    let mut run = |profile: &str, n, m, late, order: &str, modes: &[&str]| {
        let (left, right) = fixture(profile, n, m, late, order);
        let expected = product(&left, &right);
        assert_eq!(expected.len(), m + late);
        let mut baseline = None;
        for &mode in modes {
            let (ok, valid, body) = attempt(&scratch, "narrow", mode, &left, &right, &expected);
            let body = if mode == "hold" || mode.starts_with("pay") {
                let (rest, flag) = body.rsplit_once(' ').unwrap();
                format!("{rest} 0 0 0 0 {flag}")
            } else {
                body
            };
            let line = format!("{profile} {n} {m} {late} {order} {body}");
            eprintln!("observed-check {line}");
            if !valid || ok != *baseline.get_or_insert(ok) {
                failures.push(line);
            }
            count += 1;
        }
    };
    reprice::cases(|p, n, m, late, order, _| run(p, n, m, late, order, MODES));
    for (m, late, gap) in [
        (258, 258, 14),
        (258, 258, 30),
        (258, 258, 31),
        (296, 219, 1),
        (296, 216, 2),
    ] {
        run("compressed", 256, m, late, &format!("gap{gap}"), MODES);
    }
    for gap in 1..=15 {
        run("wide", 412, 258, 287, &format!("gap{gap}"), GAP);
    }
    assert_eq!(count, 237);
    assert!(failures.is_empty(), "{failures:?}");
}

#[test]
fn observed_choices_count_the_private_work_even_on_cancellation() {
    let scratch = Scratch::new("observed-cancel");
    let (left, right) = fixture("compressed", 256, 258, 258, "gap14");
    for after in [false, true] {
        let budget = scratch
            .budget(CAP)
            .with_inline_packed_spills()
            .with_packed_join_index()
            .with_observed_checkpoint_spill_growth(0, u16::MAX, 1);
        let interrupt = Interrupt::new();
        let result = catch_unwind(AssertUnwindSafe(|| {
            invoke(&budget, "narrow", &left, &right, true, || {
                let state = budget.report().unwrap();
                let stop = if after {
                    state.spill_checkpoint_rows > 0
                } else {
                    state.spill_rewinds > 0
                };
                if stop {
                    interrupt.cancel();
                }
                interrupt.check();
            })
        }));
        assert!(result.unwrap_err().is::<Interrupted>());
        let r = budget.report().unwrap();
        assert_eq!(r.spill_price_positions, 16);
        assert_eq!(r.spill_price_evaluations, 6);
        assert_eq!(r.spill_price_selections, 2);
        assert_eq!(r.spill_price_certificates, 1);
        assert_eq!(r.spill_discarded_rows, 214);
        assert_eq!(r.spill_checkpoint_rows, 42 * u64::from(after));
        assert_eq!(r.spill_skipped_probe_bytes, 4532 * u64::from(after));
        assert_eq!(r.aborted_spill_bytes, 16676);
        assert!(r.unwound_bytes > 0);
        eprintln!(
            "observed-interrupt {after} {} {} {} {} {}",
            r.spill_checkpoint_rows,
            r.spill_skipped_probe_bytes,
            r.spill_replay_records,
            r.unwound_bytes,
            r.aborted_spill_bytes
        );
        scratch.clean(&budget);
        super::super::super::super::recover(&budget);
        scratch.clean(&budget);
    }
}

#[test]
fn observed_zero_value_and_zero_allowance_keep_the_reference_prefix() {
    let scratch = Scratch::new("observed-fixed");
    let (left, right) = fixture("compressed", 256, 258, 258, "gap14");
    let expected = product(&left, &right);
    for (value, allowance) in [(0, u16::MAX), (128, 0)] {
        let budget = scratch
            .budget(CAP)
            .with_inline_packed_spills()
            .with_packed_join_index()
            .with_observed_checkpoint_spill_growth(0, allowance, value);
        let rows = invoke(&budget, "narrow", &left, &right, true, || {});
        assert_eq!(rows, expected);
        let r = budget.report().unwrap();
        assert_eq!(r.spill_price_positions, 0);
        assert_eq!(r.spill_checkpoint_rows, 39);
        assert_eq!(r.spill_skipped_probe_bytes, 104);
        scratch.clean(&budget);
    }
}
