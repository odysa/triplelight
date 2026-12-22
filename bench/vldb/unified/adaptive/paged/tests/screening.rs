use super::*;
use crate::adaptive::{Compression, Grouping};

fn build(rows: &[Triple], cap: usize, mode: Option<Screening>) -> io::Result<(Vec<u8>, Estimate)> {
    let mut out = Vec::new();
    let mut stats = Estimate::default();
    let plan = Plan::Known(rows.len() as u64);
    let policy = Policy {
        strategy: Strategy::Minimum {
            policy: Compression::PrivateBoth,
            prices: [1; 4],
        },
        ..Policy::default()
    };
    let input = rows.iter().copied().map(Ok);
    let bytes = if let Some(variant) = mode {
        screened(input, &mut out, cap, plan, policy, variant, &mut stats)?
    } else {
        grid(input, &mut out, cap, plan, policy, |_, _, _| 1)?
    };
    assert_eq!(bytes.replicas, 0);
    assert_eq!(
        out.len() as u64,
        bytes.payload + bytes.framing + bytes.navigation
    );
    Ok((out, stats))
}

fn charged(
    data: &[u8],
    q: Query<'_>,
    batch: usize,
    limit: usize,
    physical: bool,
) -> (Vec<Triple>, Traffic) {
    let mut t = Traffic::default();
    if physical {
        t.schedule.traversal = Some(crate::adaptive::Traversal {
            order: crate::adaptive::RunOrder::Physical,
            ..Default::default()
        });
    }
    let mut archive = Archive::open(Cursor::new(data), &mut t).unwrap();
    let mut got = vec![];
    archive
        .buffered(q, batch, &mut t, &mut |row| {
            got.push(row);
            got.len() < limit
        })
        .unwrap();
    (got, t)
}

#[test]
fn joint_projection_removes_a_false_hit_with_dense_marginals() {
    let rows: Vec<_> = (0..(16 * 130)).map(|i| [i, 9, i]).collect();
    let (plain, _) = build(&rows, 16, None).unwrap();
    let (axes, stats) = build(&rows, 16, Some(Screening::Axes)).unwrap();
    let (joint, charged) = build(&rows, 16, Some(Screening::Best)).unwrap();
    assert_eq!(stats.active, 0);
    assert!(charged.joint >= 130 && charged.expected < stats.expected);
    assert_eq!(plain.len(), joint.len());
    let query = Query::new([0, 2, 1], &[0, 15], 0, None).unwrap();
    for source in [&plain, &axes] {
        let (rows, t) = visit(source, query, 1).unwrap();
        assert!(rows.is_empty());
        assert_eq!(t.leaves, 1);
    }
    let (rows, t) = visit(&joint, query, 1).unwrap();
    assert!(rows.is_empty());
    assert_eq!(t.leaves, 0);
    assert_eq!(t.schedule.screening.rejects, 1);
}

#[test]
fn marginal_and_joint_summaries_preserve_early_order_and_avoid_extra_io() {
    let mut rows = vec![];
    for s in [0, 3, 29, 1u64 << 62, u64::MAX] {
        for p in [0u64, 2, 9, u64::MAX] {
            for j in 0..14u64 {
                if (s ^ p ^ j) % 5 != 3 {
                    rows.push([s, p, if j == 13 { u64::MAX } else { 3 * j }]);
                }
            }
        }
    }
    let (plain, _) = build(&rows, 11, None).unwrap();
    let mut avoided = 0;
    for mode in [
        Screening::One,
        Screening::Axes,
        Screening::Joint,
        Screening::Best,
    ] {
        let (filtered, stats) = build(&rows, 11, Some(mode)).unwrap();
        assert_eq!(plain.len(), filtered.len());
        assert_eq!(stats.occupied, 7 * rows.len() as u64);
        for order in ORDERS {
            for r in [[0, 0, 0], [3, 2, 6], [3, 9, 8], [1, 1, 1], [u64::MAX; 3]] {
                let key = order.map(|i| r[i]);
                for len in 0..=3 {
                    for (lo, hi) in [(0, None), (7, Some(9)), (1, Some(1)), (u64::MAX, None)] {
                        let q = Query::new(order, &key[..len], lo, hi).unwrap();
                        for (batch, limit, physical) in
                            [(2, 5, true), (11, 1, false), (11, usize::MAX, true)]
                        {
                            let (want, before) = charged(&plain, q, batch, limit, physical);
                            let (got, after) = charged(&filtered, q, batch, limit, physical);
                            assert_eq!(got, want);
                            assert!(
                                after.directory <= before.directory
                                    && after.images <= before.images
                            );
                            assert!(after.leaves <= before.leaves);
                            assert!(
                                after.schedule.directory_calls <= before.schedule.directory_calls
                            );
                            assert_eq!(
                                after.schedule.screening.metadata,
                                if after.schedule.screening.records == 0 {
                                    0
                                } else {
                                    after.schedule.screening.records * 8 + stats.redundant * 8
                                }
                            );
                            avoided += before.leaves - after.leaves;
                        }
                    }
                }
            }
        }
    }
    assert!(avoided > 0);
}

#[test]
fn fixed_width_tree_carries_preserve_native_counts_and_degrees() {
    let rows: Vec<_> = (0..4097u64).map(|i| [i, i % 3, u64::MAX - i]).collect();
    for n in [0, 1, 2, 63, 64, 65, 4095, 4096, 4097] {
        let (plain, _) = build(&rows[..n], 1, None).unwrap();
        let (masked, stats) = build(&rows[..n], 1, Some(Screening::Best)).unwrap();
        assert_eq!(plain.len(), masked.len());
        let all = Query::new(ORDERS[0], &[], 0, None).unwrap();
        let (output, bill) = visit(&masked, all, usize::MAX).unwrap();
        assert_eq!(output, &rows[..n]);
        assert_eq!(bill.schedule.screening.tests, 0);
        assert_eq!(bill.schedule.screening.records, stats.records);
        assert_eq!(bill.directory + bill.images, masked.len() as u64);
        let degrees = |data: &[u8]| {
            let mut t = Traffic::default();
            let mut a = Archive::open(Cursor::new(data), &mut t).unwrap();
            let mut pairs = vec![];
            degree_join(
                &mut a,
                [(0, false), (1, true)],
                DegreePlan::Grouped(Grouping::Adaptive),
                &mut t,
                |x, m| pairs.push((x, m)),
            )
            .unwrap();
            pairs
        };
        assert_eq!(degrees(&plain), degrees(&masked));
    }
}

#[test]
fn rejected_caps_duplicates_order_and_truncation() {
    for cap in [0, 257] {
        assert!(build(&[], cap, Some(Screening::Best)).is_err());
    }
    for rows in [[[0; 3], [0; 3]], [[1; 3], [0; 3]]] {
        assert!(build(&rows, 1, Some(Screening::Best)).is_err());
    }
    let (image, _) = build(&[[0; 3], [u64::MAX; 3]], 1, Some(Screening::Best)).unwrap();
    let q = Query::new(ORDERS[0], &[], 0, None).unwrap();
    for k in 0..image.len() {
        assert!(visit(&image[..k], q, usize::MAX).is_err());
    }
}
