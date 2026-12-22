use super::*;

fn take(f: &Factor, seen: u128, start: u8, id: u64, mode: Guard) -> (Option<usize>, u8, u64) {
    let mut w = Window::new(Some(mode)).unwrap();
    w.next = if mode == Guard::Dynamic { 0 } else { start };
    let mut bill = Lookup::default();
    let rank = w.find(f.roster(), seen, id, &mut bill);
    let cost = bill.comparisons + bill.probes;
    if let Some(t) = bill.charges(mode) {
        let (roots, nodes) = (t.roots, t.nodes);
        let live = (!seen & (u128::MAX >> (128 - f.roster().len())))
            & u128::MAX.checked_shl(start.into()).unwrap_or(0);
        match mode {
            Guard::Safe => {
                assert_eq!(roots, u64::from(live.count_ones() > 2));
                assert_eq!(t.size, 88_977);
                assert_eq!(t.bytes, u128::from(2 * roots + 5 * nodes));
            }
            Guard::Aligned | Guard::Dense | Guard::DenseHull => {
                assert!(roots <= t.codes && t.codes <= u64::from(live.count_ones() > 2));
                assert!(roots <= t.directories && t.directories <= nodes);
                if mode != Guard::Aligned {
                    assert_eq!(t.directories, nodes);
                }
            }
            _ => unreachable!(),
        }
        assert_eq!(
            nodes,
            if roots == 0 {
                0
            } else {
                cost + bill.projection.scheduled_skipped
            }
        );
    }
    (rank, w.next, cost)
}

#[test]
fn both_favorable_midpoints_cannot_be_the_root() {
    let (f, _) = factor(&[Some(1), Some(3), Some(5), Some(7), Some(9)]);
    for (mode, middle, right) in [
        (Guard::Dynamic, 3, 4),
        (Guard::Finger, 4, 3),
        (Guard::Clipped, 3, 4),
    ] {
        let (found, start, probes) = take(&f, 0, 0, 2, mode);
        assert_eq!((found, probes), (None, 4));
        // Each alternative is the next arrival after 2 in a fresh copy.
        assert_eq!(take(&f, 0, start, 5, mode).2, middle);
        assert_eq!(take(&f, 0, start, 7, mode).2, right);
    }
}

fn check(f: &Factor, seen: u128, start: u8) {
    let n = f.roster().len() as u64;
    // The sorted roster holds odd IDs. All even IDs are distinct gaps.
    for id in 2 * u64::from(start)..=2 * n {
        let expect = (id % 2 == 1 && seen & (1 << (id / 2)) == 0).then_some((id / 2) as usize);
        let (old, _, limit) = take(f, seen, start, id, Guard::Dynamic);
        let (finger, next, suffix) = take(f, seen, start, id, Guard::Finger);
        let (rank, cut, cost) = take(f, seen, start, id, Guard::Clipped);
        assert_eq!((old, finger, rank), (expect, expect, expect));
        assert_eq!(cut, next);
        assert!(cost <= limit);
        let (scheduled, from, dag) = take(f, seen, start, id, Guard::Safe);
        assert_eq!((scheduled, from), (finger, next));
        assert!(dag <= limit && dag <= suffix + 2);
        let triple = take(f, seen, start, id, Guard::Aligned);
        assert_eq!(triple, take(f, seen, start, id, Guard::Dense));
        assert_eq!((triple.0, triple.1), (finger, next));
        assert!(triple.2 <= limit && triple.2 <= suffix.min(cost) + 2);
        for (mode, price) in [(Guard::Hull, cost), (Guard::DenseHull, triple.2)] {
            let (found, after, charged) = take(f, seen, start, id, mode);
            assert_eq!(found, expect);
            // Cuts may cross only holes, never another eligible rank.
            assert!(after >= next && charged <= price);
            let remaining = |p: u8| !seen & u128::MAX.checked_shl(p.into()).unwrap_or(0);
            assert_eq!(remaining(after), remaining(next));
        }
    }
}

#[test]
fn every_small_unseen_set_and_suffix_has_a_pointwise_bound() {
    for n in 1..=11 {
        let ids: Vec<_> = (0..n).rev().map(|i| Some(2 * i + 1)).collect();
        let (f, _) = factor(&ids);
        for seen in 0..1u128 << n {
            for cut in 0..=n {
                check(&f, seen, cut as u8);
            }
        }
    }
}

#[test]
fn clipped_pivots_stay_free_at_all_binary_widths() {
    for n in 1..=128 {
        let ids: Vec<_> = (0..n).rev().map(|i| Some(2 * i + 1)).collect();
        let (f, _) = factor(&ids);
        for cut in 0..=n {
            for seen in [0, u128::MAX / 3, u128::MAX / 7, u128::MAX] {
                check(&f, seen, cut as u8);
            }
        }
    }
}

#[test]
fn a_moved_pivot_can_discard_an_inactive_equality_or_force_a_child() {
    let ids: Vec<_> = (0..11).map(|x| Some(2 * x + 1)).collect();
    let (f, _) = factor(&ids);
    // Inactive rank 4 relative to the first live rank, then a gap
    // immediately following the first live rank in the second case.
    for (start, hi, id, prior, after, tests, forced) in
        [(2u8, 8, 13, 7, 8, 3, 0), (1, 9, 4, 2, 2, 4, 1)]
    {
        let unseen: u128 = 1 | ((7u128 | (1 << hi)) << start);
        assert_eq!(take(&f, !unseen, start, id, Guard::Dense), (None, prior, 5));
        let mut w = Window::new(Some(Guard::DenseHull)).unwrap();
        w.next = start;
        let mut bills = Lookup::default();
        assert_eq!(w.find(f.roster(), !unseen, id, &mut bills), None);
        assert_eq!(w.next, after);
        assert_eq!((bills.exact, bills.comparisons + bills.probes), (0, tests));
        assert_eq!(bills.projection.scheduled_skipped, forced);
        assert_eq!(bills.projection.scheduled_clamped, 1);
        assert_eq!(
            bills.charges(Guard::DenseHull).unwrap().nodes,
            tests + forced
        );
    }
}
