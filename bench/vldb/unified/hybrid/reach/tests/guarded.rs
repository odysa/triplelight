use super::*;
mod fold;
mod sealed;

const POLICIES: [Schedule; 4] = [
    Schedule::Forward,
    Schedule::Reverse,
    Schedule::Paired,
    Schedule::Meeting,
];

fn select<const J: bool>(db: &Fibers<J>, mode: Projection) -> Navigator<'_, J> {
    Navigator::prepare(
        db,
        mode,
        usize::MAX,
        usize::MAX,
        &mut Preparation::default(),
    )
    .unwrap()
    .positions()
    .retire()
}

pub(super) fn exhaustive<const J: bool>(rows: &[Triple], expected: [u128; 2]) {
    let db = Fibers::<J>::build(rows);
    let left = [(7, 0), (u64::MAX, 5), (1, 2), (0, 5), (1, 5), (7, 8)];
    let right = [(1, 1), (0, 1), (u64::MAX, 13), (1, 7), (7, 1)];
    let bags = [&left[..], &right[..]];
    let raw = select(&db, Projection::Raw);
    for policy in POLICIES {
        for star in [false, true] {
            let mut baseline = Stats::default();
            let result = raw.count(bags, 7, star, policy, usize::MAX, &mut baseline);
            assert_eq!(result, Ok(expected[usize::from(star)]));
            for mode in PROJECTIONS {
                let mut stats = Stats::default();
                let nav = select(&db, mode).guard(Guard::Selected);
                assert_eq!(
                    nav.count(bags, 7, star, policy, usize::MAX, &mut stats),
                    result
                );
                for arm in [
                    Guard::Narrow,
                    Guard::Fold,
                    Guard::Combined,
                    Guard::Mask,
                    Guard::Leaders,
                    Guard::Dynamic,
                    Guard::Finger,
                    Guard::Clipped,
                    Guard::Safe,
                    Guard::Aligned,
                    Guard::Dense,
                    Guard::Hull,
                    Guard::DenseHull,
                    Guard::ByteHull,
                    Guard::Small,
                    Guard::Implicit,
                    Guard::Borrowed,
                    Guard::Sealed,
                ] {
                    let trial = select(&db, mode).guard(arm);
                    let mut next = Stats::default();
                    assert_eq!(
                        trial.count(bags, 7, star, policy, usize::MAX, &mut next),
                        result
                    );
                    fold::same_steps(&stats, &next);
                    if policy == Schedule::Meeting
                        && matches!(arm, Guard::Combined | Guard::Leaders)
                    {
                        for reuse in [Reuse::Oldest, Reuse::Newest] {
                            let probe = select(&db, mode).guard(arm).reuse(reuse);
                            let mut measured = Stats::default();
                            assert_eq!(
                                probe.count(bags, 7, star, policy, usize::MAX, &mut measured),
                                result
                            );
                            assert_eq!(measured.events, next.events);
                            assert_eq!(measured.starts, next.starts);
                            assert_eq!(measured.meetings, next.meetings);
                            assert_eq!(measured.steps, next.steps);
                            assert_eq!(measured.reused, next.reused);
                            assert!(measured.peak_records >= next.peak_records);
                            assert!(measured.history.probes <= measured.tables.probes);
                            assert!(measured.history.pushes <= measured.events.iter().sum());
                        }
                    }
                }
                let c = &stats.selection;
                assert!(c.cells <= stats.class_pairs && stats.class_pairs <= 4 * c.cells);
                assert!(c.occupied <= c.capacity && c.capacity <= c.extra_peak);
                for d in 0..2 {
                    assert!(
                        stats.events[d] <= baseline.events[d],
                        "{rows:?} {policy:?} {mode:?} {star:?} {stats:?} {baseline:?}"
                    );
                }
                if c.collisions > 0 {
                    assert!(star);
                    if policy == Schedule::Reverse {
                        let mut explicit = Stats::default();
                        let mut original = select(&db, mode).guard(Guard::Selected);
                        original.retire = false;
                        assert_eq!(
                            original.count(bags, 7, star, policy, usize::MAX, &mut explicit),
                            result
                        );
                        assert_eq!(explicit.events, stats.events);
                        assert_eq!(explicit.reused, stats.reused);
                        assert_eq!(explicit.starts, stats.starts);
                    }
                    let mut other = Stats::default();
                    let fallback = select(&db, mode).guard(Guard::Fallback);
                    assert_eq!(
                        fallback.count(bags, 7, star, policy, usize::MAX, &mut other),
                        result
                    );
                    assert!(other.selection.fallback);
                    assert_eq!(other.events, baseline.events);
                    assert_eq!(other.selection.collisions, c.collisions);
                }
            }
        }
    }
}

#[test]
fn a_registration_does_not_always_justify_a_direct_hit() {
    let k = 16;
    let (x, t, s, d) = (k, 2 * k - 1, 4 * k - 1, 4 * k);
    let mut rows = Vec::new();
    rows.extend((k..2 * k).chain([d]).map(|a| [s, 0, a]));
    rows.extend((0..=k).chain([t]).map(|a| [d, 0, a]));
    for b in 2 * k..3 * k - 1 {
        rows.extend([[b, 0, x], [b, 0, t]]);
    }
    rows.extend((3 * k - 1..4 * k - 1).map(|z| [z, 0, d]));
    rows.extend(
        (0..=d)
            .filter(|a| ![0, x, t].contains(a))
            .map(|a| [a, 1, a]),
    );
    rows.extend([[x, 2, s], [0, 3, s], [t, 3, s]]);
    rows.sort_unstable();
    let db = Fibers::<false>::build(&rows);
    let left = [(s, 2), (d, 3)];
    let right = [(t, 5), (d, 7)];
    for policy in [Schedule::Meeting, Schedule::Paired] {
        for (nav, n) in [
            (select(&db, Projection::Raw), k + 2),
            (select(&db, Projection::Marks), 2 * k + 1),
            (select(&db, Projection::Marks).guard(Guard::Selected), k + 2),
        ] {
            let mut stats = Stats::default();
            assert_eq!(
                nav.count([&left, &right], 0, true, policy, 4096, &mut stats),
                Ok(60)
            );
            assert_eq!(stats.events, [n, n]);
        }
    }
}

#[test]
fn selected_star_runs_every_pivot_and_only_pays_once() {
    let mut rows = Vec::new();
    for s in 0..4 {
        for o in 3..8 {
            rows.push([s, 0, o]);
        }
    }
    for o in 4..8 {
        rows.push([7, 0, o]);
    }
    rows.extend([[8, 0, 8], [8, 0, 9], [9, 0, 8], [9, 0, 9]]);
    let left = [
        (0, 0),
        (3, 2),
        (7, 3),
        (9, 4),
        (8, 5),
        (3, 7),
        (2, 1),
        (1, 1),
        (0, 1),
    ];
    let right = [
        (7, 11),
        (3, 13),
        (9, 17),
        (7, 19),
        (8, 23),
        (6, 1),
        (5, 1),
        (4, 1),
    ];
    let bags = [&left[..], &right[..]];
    let db = Fibers::<false>::build(&rows);
    for policy in POLICIES {
        let mut stats = Stats::default();
        let nav = select(&db, Projection::Marks).guard(Guard::Selected);
        let expected = Ok(12 * 46 + 3 * 33 + 9 * 40);
        assert_eq!(
            nav.count(bags, 0, true, policy, usize::MAX, &mut stats),
            expected
        );
        assert_eq!(stats.selection.collisions, 3);
        assert_eq!(stats.selection.cells, 9);
        assert_eq!(stats.class_pairs, 17);
        if policy == Schedule::Reverse {
            let mut explicit = Stats::default();
            let rows = Navigator::prepare(
                &db,
                Projection::Marks,
                usize::MAX,
                usize::MAX,
                &mut Preparation::default(),
            )
            .unwrap()
            .positions()
            .guard(Guard::Selected);
            assert_eq!(
                rows.count(bags, 0, true, policy, usize::MAX, &mut explicit),
                expected
            );
            assert_eq!(stats.events, explicit.events);
            assert_eq!(stats.starts, explicit.starts);
            assert_eq!(stats.reused, explicit.reused);
        }
        let peak = stats.peak_records;
        for cap in [0, 1, peak - 1] {
            assert_eq!(
                nav.count(bags, 0, true, policy, cap, &mut stats),
                Err(Failure::Budget)
            );
            assert!(stats.peak_records <= cap);
        }
        assert_eq!(nav.count(bags, 0, true, policy, peak, &mut stats), expected);
        let raw = select(&db, Projection::Marks).guard(Guard::Fallback);
        assert_eq!(
            raw.count(bags, 0, true, policy, usize::MAX, &mut stats),
            expected
        );
        assert!(stats.selection.fallback);
        assert_eq!(stats.selection.collisions, 3);
    }
}

#[test]
fn reject_early_half_and_unproved_release() {
    let db = Fibers::<false>::build(&[[0, 0, 1]]);
    for (nav, policy) in [
        (select(&db, Projection::Marks), Schedule::Early),
        (
            select(&db, Projection::Marks).reuse(Reuse::Oldest),
            Schedule::Paired,
        ),
        (
            select(&db, Projection::Marks).support(Support::Either),
            Schedule::Paired,
        ),
        (select(&db, Projection::Marks).defer(), Schedule::Meeting),
    ] {
        let guarded = nav.guard(Guard::Selected);
        assert_eq!(
            guarded.count(
                [&[(0, 1)], &[(1, 1)]],
                0,
                true,
                policy,
                usize::MAX,
                &mut Stats::default()
            ),
            Err(Failure::Incompatible)
        );
    }
}
