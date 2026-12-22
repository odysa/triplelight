use super::*;
use crate::{
    adaptive::{Policy, Strategy},
    contract::{Index, ORDERS},
};

fn check(rows: &[Triple], strategy: Strategy, cap: usize) {
    let policy = Policy {
        strategy,
        ..Default::default()
    };
    let mut bytes = Vec::new();
    Relation::with_policy(rows, policy, |_, _, _| 1)
        .write(&mut bytes)
        .unwrap();
    let index = Relation::open(&bytes).unwrap();
    let mut distinct = rows.to_vec();
    distinct.dedup();
    for order in ORDERS {
        distinct.sort_unstable_by_key(|r| order.map(|f| r[f]));
        let fixed = distinct.first().map_or(0, |r| r[order[0]]);
        for (prefix, lo, hi) in [
            (&[][..], 0, None),
            (&[fixed], 0, None),
            (&[], 1, Some(u64::MAX)),
        ] {
            let mut expected = Vec::new();
            let mut reference = Work::default();
            index.visit(order, prefix, lo, hi, &mut reference, &mut |row| {
                expected.push(row);
                true
            });
            if prefix.is_empty() && lo == 0 {
                assert_eq!(expected, distinct);
            }
            for plan in SweepPlan::ALL {
                for take in [1, 5, usize::MAX] {
                    let mut stats = SweepBill::new(cap);
                    let mut work = Work::default();
                    let mut output = vec![];
                    let request = Sweep {
                        order,
                        prefix,
                        lo,
                        hi,
                        plan,
                    };
                    index.sweep(request, &mut work, &mut stats, &mut |row| {
                        output.push(row);
                        output.len() < take
                    });
                    assert_eq!(output, expected[..take.min(expected.len())]);
                    assert!(stats.space.peak <= cap);
                    assert_eq!(stats.space.live, 0);
                    if take == usize::MAX {
                        assert_eq!(work.decoded, output.len() as u64);
                        if plan == SweepPlan::Current || stats.fallback {
                            assert_eq!(work.read_bytes, reference.read_bytes + stats.inspected);
                            assert_eq!(work.sorted, reference.sorted);
                            assert_eq!(work.buffered, reference.buffered);
                        }
                        if matches!(plan, SweepPlan::Ranks | SweepPlan::Combined) && !stats.fallback
                        {
                            assert_eq!(stats.heap, stats.heads + stats.tails);
                        }
                    }
                }
            }
        }
    }
}

#[test]
fn empty_sparse_duplicates_extremes_and_ordered_ties() {
    check(&[], Strategy::Anchors, 0);
    let values = [0, 1, 2, 17, u64::MAX];
    let mut rows = vec![];
    for (i, &x) in values.iter().enumerate() {
        for (j, &p) in values.iter().enumerate() {
            for (k, &y) in values.iter().enumerate() {
                if (i + j * 7 + k * 5) % 3 != 1 {
                    rows.extend([[x, p, y], [x, p, y]]);
                }
            }
        }
    }
    for strategy in [Strategy::Anchors, Strategy::Bands, Strategy::Positions] {
        for cap in [0, 11, 64, 65536] {
            check(&rows, strategy, cap);
        }
    }
}

#[test]
fn mixed_admission_under_an_exact_shared_limit() {
    let mut rows = vec![];
    for i in 0..257u64 {
        for p in 0..7 {
            for j in 0..(1 + (i + p) % 5) {
                rows.push([i, p, (i * 17 + p + j * 37) % 101]);
            }
        }
    }
    rows.sort_unstable();
    check(&rows, Strategy::Anchors, 509);
}
