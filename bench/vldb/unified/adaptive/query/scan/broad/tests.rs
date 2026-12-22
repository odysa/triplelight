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
            for plan in SweepPlan::ALL
                .into_iter()
                .chain(SweepPlan::RUNS)
                .chain(SweepPlan::DENSE)
                .chain(SweepPlan::WINDOWS)
                .chain(SweepPlan::CHAINS)
            {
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

fn measured(
    index: &Relation,
    rows: &[Triple],
    order: Order,
    plan: SweepPlan,
    cap: usize,
) -> SweepBill {
    let mut expected = rows.to_vec();
    expected.sort_unstable_by_key(|r| order.map(|i| r[i]));
    let runs = expected.chunk_by(|a, b| a[1] == b[1]).count() as u64;
    let mut bill = SweepBill::new(cap);
    let mut w = Work::default();
    let mut i = 0;
    index.sweep(
        Sweep {
            order,
            prefix: &[],
            lo: 0,
            hi: None,
            plan,
        },
        &mut w,
        &mut bill,
        &mut |r| {
            assert_eq!(r, expected[i]);
            i += 1;
            true
        },
    );
    assert_eq!(i, expected.len());
    assert_eq!(w.decoded, i as u64);
    if matches!(
        plan,
        SweepPlan::Deferred | SweepPlan::Released | SweepPlan::Batch
    ) {
        assert_eq!(bill.runs, runs);
        assert_eq!(bill.heap, bill.bursts + bill.empty);
        assert!(bill.bursts >= bill.runs);
    }
    bill
}

#[test]
fn parking_a_finished_band_lets_the_next_predicate_use_its_space() {
    let mut rows = Vec::new();
    for x in 0..384 {
        let p = (x / 16) % 8;
        for y in [0, 1] {
            rows.push([x, p, y]);
        }
    }
    let policy = Policy {
        strategy: Strategy::Anchors,
        band_bits: Some(4),
        ..Policy::default()
    };
    let index = Relation::with_policy(&rows, policy, |_, _, _| 1);
    for order in [ORDERS[0], ORDERS[1]] {
        let cap = 4 * (32 + 16);
        for plan in [SweepPlan::Turns, SweepPlan::Batch, SweepPlan::Deferred] {
            let prior = measured(&index, &rows, order, plan, cap);
            assert!(prior.space.refused > 0);
        }
        let r = measured(&index, &rows, order, SweepPlan::Released, cap);
        assert_eq!(
            (r.space.peak, r.space.refused, r.retired, r.heap),
            (cap, 0, 16, 24)
        );
        let short = measured(&index, &rows, order, SweepPlan::Released, cap - 1);
        assert_eq!((short.space.peak, short.space.refused), (0, 24));
    }
}

#[test]
fn contested_maximal_first_and_last_fields_defeat_the_dormant_key() {
    let rows: Vec<_> = [0, 1, 2, u64::MAX]
        .into_iter()
        .map(|p| [u64::MAX, p, u64::MAX])
        .collect();
    let policy = Policy {
        strategy: Strategy::Anchors,
        ..Policy::default()
    };
    let index = Relation::with_policy(&rows, policy, |_, _, _| 1);
    for order in [ORDERS[0], ORDERS[1], ORDERS[4], ORDERS[5]] {
        let base = measured(&index, &rows, order, SweepPlan::Combined, 0);
        let eager = measured(&index, &rows, order, SweepPlan::Batch, 0);
        assert_eq!(eager.heap, 4);
        let delay = measured(&index, &rows, order, SweepPlan::Released, 0);
        assert!(delay.heap <= base.heap);
        assert_eq!(delay.empty, if order[2] == 1 { 4 } else { 0 });
    }
}
