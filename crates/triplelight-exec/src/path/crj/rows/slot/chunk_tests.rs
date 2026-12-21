use super::*;
use crate::{Interrupt, MemoryBudget};
use std::panic::{AssertUnwindSafe, catch_unwind};

const fn chunks(rule: WeightRule) -> SlotMode {
    SlotMode::Chunks {
        rule,
        retain: false,
    }
}

const MODES: [SlotMode; 13] = [
    SlotMode::Negative,
    chunks(WeightRule::Stride),
    chunks(WeightRule::Anchored),
    chunks(WeightRule::Priced),
    chunks(WeightRule::Certified),
    SlotMode::Chunks {
        rule: WeightRule::Certified,
        retain: true,
    },
    chunks(WeightRule::MaskPrice),
    chunks(WeightRule::MaskCertified),
    chunks(WeightRule::MaskPrefix),
    chunks(WeightRule::MaskBudget),
    chunks(WeightRule::MaskInterleave),
    chunks(WeightRule::MaskGroups),
    chunks(WeightRule::MaskEager),
];

fn binding(i: usize, id: usize) -> Row {
    vec![
        TermId(id as u64 + 1),
        TermId(i as u64),
        TermId(u64::MAX - 1 - id as u64),
    ]
}

fn exercise(input: &[Row], yes: impl Fn(usize) -> bool, mode: SlotMode) -> (Choice, Marks) {
    let mut rows = input.to_vec();
    let before = rows.as_ptr();
    let expected: Vec<_> = input
        .iter()
        .filter(|r| yes(r[0].0 as usize - 1))
        .cloned()
        .collect();
    let mut table = Table::new();
    let budget = MemoryBudget::new(1 << 24);
    let result = {
        let mut space = Space::new(Some(&budget), 0, None).unwrap();
        let mut loan = Loan::group(
            &mut rows,
            (0, 2),
            &mut table,
            &mut space,
            &mut Meter::default(),
            mode,
        )
        .unwrap();
        let d = loan.seed(|id| Some(yes(id)));
        let positive = (0..d).filter(|&id| yes(id)).count();
        let choice = loan.choose(&space).unwrap();
        let marks = loan.mark(&choice, &space).unwrap();
        let p = expected.len();
        let n = input.len();
        let (a, b) = (positive + 3 * p, d - positive + 3 * (n - p));
        let flip = match mode {
            SlotMode::Negative => true,
            SlotMode::Chunks {
                rule: WeightRule::Stride | WeightRule::Anchored,
                ..
            } => p > n - p,
            SlotMode::Chunks { .. } => a > b,
            _ => unreachable!(),
        };
        assert_eq!(choice.complement, flip);
        assert_eq!(marks.labels, if flip { d - positive } else { positive });
        assert_eq!(marks.rows, if flip { n - p } else { p });
        if let Some([reads, words]) = choice.weighed {
            let SlotMode::Chunks { rule, .. } = mode else {
                unreachable!()
            };
            let w = d / 32;
            assert_eq!(marks.writes, choice.labels / 32);
            if matches!(
                rule,
                WeightRule::MaskBudget
                    | WeightRule::MaskInterleave
                    | WeightRule::MaskGroups
                    | WeightRule::MaskEager
            ) {
                let passes = if rule == WeightRule::MaskBudget { 2 } else { 1 };
                assert!(reads <= d && words <= passes * w);
            } else {
                let known = w + if rule.uses_masks() { d.div_ceil(32) } else { 0 };
                assert!(2 * reads <= d - known && words <= w);
            }
            assert!(choice.mass[0] <= n - p && choice.mass[1] <= p);
            if rule != WeightRule::Anchored {
                let oracle = d + 2 * n.div_ceil(32) + a.min(b);
                let total = oracle + reads + 3 * marks.writes + words;
                assert!(64 * total <= 77 * oracle);
                if rule.certifies() {
                    assert!(1153 * total <= 1387 * oracle);
                }
                if rule.uses_masks() {
                    assert!(94 * total <= 113 * oracle);
                    if rule.certifies() {
                        assert!(565 * total <= 679 * oracle);
                    }
                }
            }
        }
        loan.compact(flip, &space);
        (choice, marks)
    };
    assert_eq!(budget.used(), 0);
    assert_eq!(rows, expected);
    assert_eq!(rows.as_ptr(), before);
    result
}

#[test]
fn chunk_heads_preserve_all_endpoint_pairs_and_ordered_payloads() {
    for n in [0, 1, 2, 31, 32, 33, 63, 64, 65, 95, 96, 97, 4097] {
        for d in [1, 32, 65, n.max(1)] {
            let input: Vec<_> = (0..n).map(|i| binding(i, i % d)).collect();
            for mode in MODES {
                for cut in [0, 1, 2] {
                    exercise(&input, |id| id % 2 < cut, mode);
                }
            }
        }
    }
}

#[test]
fn marking_an_extra_occurrence_can_save_label_head_reads() {
    // One positive label with weight 33, 32 negative singletons.
    // We can save 31 head reads by spending one extra chain visit.
    let input: Vec<_> = (0..65usize)
        .map(|i| binding(i, i.saturating_sub(32)))
        .collect();
    let (_, minority) = exercise(&input, |id| id == 0, MODES[2]);
    assert_eq!((minority.labels, minority.rows), (32, 32));
    for mode in &MODES[3..] {
        let (_, priced) = exercise(&input, |id| id == 0, *mode);
        assert_eq!((priced.labels, priced.rows), (1, 33));
    }
}

#[test]
fn complete_and_certified_weight_passes_have_distinct_tight_witnesses() {
    for m in [1, 2, 3, 7, 16, 64] {
        let mut rows: Vec<_> = (0..64 * m).map(|i| binding(i, i)).collect();
        let yes = |id: usize| id % 64 < 30 || id % 64 == 62;
        let (full, marks) = exercise(&rows, yes, MODES[3]);
        assert_eq!(full.weighed, Some([31 * m, 2 * m]));
        assert_eq!((marks.labels, marks.rows), (31 * m, 31 * m));
        let (cert, _) = exercise(&rows, yes, MODES[4]);
        assert_eq!(cert.weighed, Some([0, 0]));
        for _ in 0..8 * m / 3 + 1 {
            rows.push(binding(rows.len(), 32));
        }
        let (hard, marks) = exercise(&rows, yes, MODES[5]);
        assert_eq!(hard.weighed, Some([31 * m, 2 * m]));
        assert_eq!((marks.labels, marks.rows), (31 * m, 31 * m));
    }
}

#[test]
fn unpublished_chunks_roll_back_on_late_missing_proofs() {
    let input: Vec<_> = (0..97).map(|i| binding(i, i)).collect();
    for mode in MODES {
        let mut rows = input.clone();
        let mut table = Table::new();
        let mut space = Space::new(None, 0, None).unwrap();
        {
            let mut loan = Loan::group(
                &mut rows,
                (0, 2),
                &mut table,
                &mut space,
                &mut Meter::default(),
                mode,
            )
            .unwrap();
            loan.seed(|i| (i < 96).then_some(false));
            assert!(
                loan.choose(&space)
                    .and_then(|c| loan.mark(&c, &space))
                    .is_none()
            );
        }
        assert_eq!(rows, input);
    }
}

#[test]
fn retention_interrupt_before_or_after_ownership_transfer_exposes_no_ordinal() {
    let input: Vec<_> = (0..8193).map(|i| binding(i, i % 33)).collect();
    for cutoff in 1..=3 {
        let budget = MemoryBudget::new(1 << 20);
        let interrupt = Interrupt::new();
        let mut rows = input.clone();
        let err = catch_unwind(AssertUnwindSafe(|| {
            let mut table = Table::new();
            let mut space = Space::new(Some(&budget), 0, Some(&interrupt)).unwrap();
            let mut loan = Loan::group(
                &mut rows,
                (0, 2),
                &mut table,
                &mut space,
                &mut Meter::default(),
                MODES[5],
            )
            .unwrap();
            loan.seed(|i| Some(i.is_multiple_of(2)));
            let choice = loan.choose(&space).unwrap();
            loan.mark(&choice, &space).unwrap();
            let mut checks = 0;
            loan.retain_chunks(choice.complement, || {
                checks += 1;
                if checks == cutoff {
                    interrupt.cancel();
                }
                space.check();
            });
        }))
        .unwrap_err();
        assert!(err.is::<crate::limits::Interrupted>());
        if cutoff == 1 {
            assert_eq!(rows, input);
        } else {
            assert!(rows.is_empty());
        }
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn a_mask_can_certify_the_heavy_label_before_the_first_sign_word() {
    for yes in [false, true] {
        let mut rows: Vec<_> = (0..1025).map(|i| binding(i, i)).collect();
        for _ in 0..3071 {
            rows.push(binding(rows.len(), 0));
        }
        for rule in [WeightRule::MaskPrefix, WeightRule::MaskBudget] {
            let (choice, marks) = exercise(&rows, |id| (id == 0) == yes, chunks(rule));
            assert_eq!(choice.labels, 31);
            assert_eq!(choice.weighed, Some([0, 0]));
            assert_eq!(choice.complement, yes);
            assert_eq!((marks.rows, marks.labels, marks.writes), (1024, 1024, 0));
        }
    }
}

#[test]
fn two_observed_ends_attain_the_complete_and_limiting_certified_bounds() {
    for m in [1, 2, 3, 7, 16, 64] {
        let mut rows: Vec<_> = (0..32 * m).map(|i| binding(i, i)).collect();
        let yes = |i: usize| (1..=15).contains(&(i % 32));
        let (full, marks) = exercise(&rows, yes, chunks(WeightRule::MaskPrice));
        assert_eq!(full.weighed, Some([15 * m, m]));
        assert_eq!(
            (marks.labels, marks.rows, marks.writes),
            (15 * m, 15 * m, m)
        );
        for _ in 0..8 * m / 3 + 1 {
            rows.push(binding(rows.len(), 30));
        }
        for rule in [
            WeightRule::MaskCertified,
            WeightRule::MaskPrefix,
            WeightRule::MaskBudget,
        ] {
            let (choice, marks) = exercise(&rows, yes, chunks(rule));
            assert_eq!(choice.weighed, Some([15 * m, m]));
            assert_eq!(
                (marks.labels, marks.rows, marks.writes),
                (15 * m, 15 * m, m)
            );
        }
    }
}

#[test]
fn a_free_count_can_hurt_and_the_earlier_probe_order_can_fit_the_budget() {
    let rows: Vec<_> = [0, 1, 2, 3, 3, 3, 4]
        .into_iter()
        .enumerate()
        .map(|(i, id)| binding(i, id))
        .collect();
    let reads = |rule| exercise(&rows, |id| id < 3, chunks(rule)).0.weighed;
    assert_eq!(reads(WeightRule::Certified), Some([1, 0]));
    assert_eq!(reads(WeightRule::MaskCertified), Some([2, 0]));
    assert_eq!(reads(WeightRule::MaskBudget), Some([1, 0]));
}

#[test]
fn a_failed_trial_pays_for_every_reread_before_switching_sides() {
    let m = 32;
    let yes = |id: usize| (1..=15 + usize::from(id / 32 < m / 2)).contains(&(id % 32));
    for heavy in [1, 43, 1007, 1022] {
        let mut rows: Vec<_> = (0..32 * m).map(|i| binding(i, i)).collect();
        for _ in 0..4 * m / 3 + 1 {
            rows.push(binding(rows.len(), heavy));
        }
        let reads = |rule| exercise(&rows, yes, chunks(rule)).0.weighed;
        if heavy == 1 {
            assert_eq!(reads(WeightRule::Certified), Some([1, 1]));
            assert_eq!(reads(WeightRule::MaskPrefix), Some([464, 32]));
            assert_eq!(reads(WeightRule::MaskBudget), Some([1, 1]));
        } else {
            // The first two words cover 26 positive probes. Then
            // all 32 words and 464 negative probes are needed.
            assert_eq!(reads(WeightRule::MaskBudget), Some([490, 34]));
        }
    }
}

#[test]
fn eager_probes_skip_whole_positive_prefixes_without_reweighing() {
    for (copies, expected_words) in [(33, 15), (34, 14), (128, 0)] {
        let rows: Vec<_> = (0..512 * copies).map(|i| binding(i, i % 512)).collect();
        let (choice, marks) = exercise(
            &rows,
            |id| id.is_multiple_of(2),
            chunks(WeightRule::MaskEager),
        );
        assert_eq!(choice.weighed, Some([240, expected_words]));
        assert_eq!((marks.rows, marks.labels), (256 * copies, 256));
        assert!(!choice.complement);
    }
}

#[test]
fn one_protected_word_pass_attains_the_regret_bound_on_a_hidden_excess() {
    let m = 32;
    let yes = |id: usize| (1..=15 + usize::from(id / 32 < m / 2)).contains(&(id % 32));
    for (heavy, expected) in [
        (1, [1, 1]),
        (30, [30, 1]),
        (43, [41, 2]),
        (45, [492, 32]),
        (1022, [492, 32]),
    ] {
        let mut rows: Vec<_> = (0..32 * m).map(|i| binding(i, i)).collect();
        for _ in 0..4 * m / 3 + 1 {
            rows.push(binding(rows.len(), heavy));
        }
        let reads = |rule| exercise(&rows, yes, chunks(rule)).0.weighed.unwrap();
        assert_eq!(reads(WeightRule::MaskInterleave), expected);
        if heavy == 45 {
            let [old, words] = reads(WeightRule::Certified);
            assert_eq!((old, words), (29, 2));
            assert_eq!(expected[0] + expected[1] - old - words, 493);
        }
    }
}

#[test]
fn complete_group_protection_preserves_the_maximum_and_reduces_uniform_cost() {
    for (m, maximum, sum) in [(4, 60, -232), (32, 493, -7304)] {
        let yes = |id: usize| (1..=15 + usize::from(id / 32 < m / 2)).contains(&(id % 32));
        let mut worst = i64::MIN;
        let mut uniform = 0;
        let mut rows: Vec<_> = (0..32 * m).map(|i| binding(i, i)).collect();
        for heavy in 0..32 * m {
            if matches!(heavy % 32, 0 | 31) {
                continue;
            }
            rows.truncate(32 * m);
            for _ in 0..4 * m / 3 + 1 {
                rows.push(binding(rows.len(), heavy));
            }
            let [reads, words] = exercise(&rows, yes, chunks(WeightRule::MaskGroups))
                .0
                .weighed
                .unwrap();
            // The incumbent looks for positives in index order. Finding
            // all excess decides immediately. Otherwise it scans them all.
            let end = if yes(heavy) { heavy + 1 } else { 32 * m };
            let prior = (0..end).filter(|&id| yes(id)).count() + end.div_ceil(32);
            let difference = (reads + words) as i64 - prior as i64;
            uniform += difference;
            worst = worst.max(difference);
        }
        assert_eq!((worst, uniform), (maximum, sum));
    }
}
