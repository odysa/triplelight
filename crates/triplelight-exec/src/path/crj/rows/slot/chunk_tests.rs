use super::*;
use crate::{Interrupt, MemoryBudget};
use std::panic::{AssertUnwindSafe, catch_unwind};

const MODES: [SlotMode; 6] = [
    SlotMode::Negative,
    SlotMode::Chunks {
        rule: WeightRule::Stride,
        retain: false,
    },
    SlotMode::Chunks {
        rule: WeightRule::Anchored,
        retain: false,
    },
    SlotMode::Chunks {
        rule: WeightRule::Priced,
        retain: false,
    },
    SlotMode::Chunks {
        rule: WeightRule::Certified,
        retain: false,
    },
    SlotMode::Chunks {
        rule: WeightRule::Certified,
        retain: true,
    },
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
        let d = loan.table.len();
        let positive = (0..d).filter(|&id| yes(id)).count();
        for id in 0..d {
            loan.table.commit(id as u32, yes(id));
        }
        let choice = loan.choose(&space).unwrap();
        let marks = loan.mark(&choice, &space).unwrap();
        let p = expected.len();
        let n = input.len();
        let (a, b) = (positive + 3 * p, d - positive + 3 * (n - p));
        let flip = match mode {
            SlotMode::Negative => true,
            SlotMode::Chunks {
                rule: WeightRule::Priced | WeightRule::Certified,
                ..
            } => a > b,
            _ => p > n - p,
        };
        assert_eq!(choice.complement, flip);
        assert_eq!(marks.labels, if flip { d - positive } else { positive });
        assert_eq!(marks.rows, if flip { n - p } else { p });
        if let Some([reads, chunks]) = choice.weighed {
            let w = d / 32;
            assert!(reads * 2 <= d - w && chunks <= w);
            assert!(choice.mass[0] <= n - p && choice.mass[1] <= p);
            if let SlotMode::Chunks {
                rule: WeightRule::Priced | WeightRule::Certified,
                ..
            } = mode
            {
                let oracle = d + 2 * n.div_ceil(32) + a.min(b);
                let total = oracle + reads + 3 * w + chunks;
                assert!(64 * total <= 77 * oracle);
                if matches!(
                    mode,
                    SlotMode::Chunks {
                        rule: WeightRule::Certified,
                        ..
                    }
                ) {
                    assert!(1153 * total <= 1387 * oracle);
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
            for i in 0..96 {
                loan.table.commit(i, false);
            }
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
            for i in 0..33 {
                loan.table.commit(i, i % 2 == 0);
            }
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
