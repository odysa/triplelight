use super::*;

// Both disconnected shores have a fan of m leaves. A separate predicate
// distinguishes all the endpoints even in the quotient representation.
// In the positive case the last leaf is also a demanded terminal.
fn separate<const J: bool>(n: u64, positive: bool) {
    let m = 128;
    let left: Vec<_> = (1..=n).map(|s| (s, 1)).collect();
    let mut right: Vec<_> = (n + 1..=2 * n).map(|t| (t, 1)).collect();
    let mut rows: Vec<_> = (1..=2 * n + 2 * m).map(|x| [x, 1, x]).collect();
    for i in 1..=n {
        for j in 1..=m {
            rows.extend([[i, 0, 2 * n + j], [2 * n + m + j, 0, n + i]]);
        }
    }
    if positive {
        right.push((2 * n + m, 2));
    }
    rows.sort_unstable();
    let db = Fibers::<J>::build(&rows);
    let expected = Ok(if positive { u128::from(2 * n) } else { 0 });
    let (before, after) = if positive {
        (34303, 1921)
    } else {
        (34564, 1925)
    };
    for (arm, grant) in [(Guard::Borrowed, before), (Guard::Sealed, after)] {
        let nav = select(&db, Projection::Raw).guard(arm);
        let mut stats = Stats::default();
        let run = |records, state: &mut Stats| {
            nav.count([&left, &right], 0, false, Schedule::Meeting, records, state)
        };
        assert_eq!(run(grant, &mut stats), expected);
        assert_eq!(stats.peak_records, grant);
        assert_eq!(stats.events, [n * (2 * m + 1); 2]);
        assert_eq!(stats.ends, 2 * n * (m + 1));
        if arm == Guard::Sealed {
            let h = &stats.residency;
            assert_eq!(h.ends, 2 * n as usize);
            assert_eq!(h.records_returned, (2 * n * (2 * m + 1)) as usize);
            assert_eq!(h.present, n as usize + 1);
            assert_eq!(h.active, 2);
            assert_eq!(h.closed, n as usize + 1);
            if cfg!(target_pointer_width = "64") {
                assert_eq!((h.pair_bytes, h.body_bytes), (56, 336));
                assert_eq!(h.boxed, h.present * 56 + 672);
            }
            assert!(h.with_slots >= h.with_tables);
            assert!(h.boxed_growth >= h.boxed_slots);
            assert_eq!(run(2048, &mut stats), expected);
        } else {
            assert_eq!(run(2048, &mut stats), Err(Failure::Budget));
        }
        assert_eq!(run(grant - 1, &mut stats), Err(Failure::Budget));
    }
}

#[test]
fn sealed_disconnected_and_weighted_frontiers() {
    for (n, positive) in [(128, false), (127, true)] {
        separate::<false>(n, positive);
        separate::<true>(n, positive);
    }
}
