use super::*;
use crate::contract::Triple;

mod first;
mod gaps;

const PROJECTIONS: [Projection; 7] = [
    Projection::Raw,
    Projection::Group,
    Projection::Coalesced,
    Projection::Cells,
    Projection::Marks,
    Projection::Stream,
    Projection::Gaps,
];
const SCHEDULES: [Schedule; 5] = [
    Schedule::Forward,
    Schedule::Reverse,
    Schedule::Early,
    Schedule::Paired,
    Schedule::Meeting,
];

fn check<const JOINT: bool>(input: &[Triple], expected: [u128; 2]) {
    let db = Fibers::<JOINT>::build(input);
    let mut data = Vec::new();
    db.write(&mut data).unwrap();
    let db = Fibers::<JOINT>::open(&data).unwrap();
    let a = [(0, 2), (1, 7), (u64::MAX, 5), (0, 3), (7, 3), (9, 0)];
    let b = [(1, 3), (0, 1), (u64::MAX, 13), (1, 5), (7, 2)];
    for (mode, positions) in PROJECTIONS
        .into_iter()
        .flat_map(|p| [(p, false), (p, true)])
    {
        let nav = Navigator::prepare(
            &db,
            mode,
            usize::MAX,
            usize::MAX,
            &mut Preparation::default(),
        )
        .unwrap();
        let nav = if positions { nav.positions() } else { nav };
        let mut compact = Navigator::prepare(
            &db,
            mode,
            usize::MAX,
            usize::MAX,
            &mut Preparation::default(),
        )
        .unwrap()
        .retire()
        .defer();
        if positions {
            compact = compact.positions();
        }
        let support = Navigator::prepare(
            &db,
            mode,
            usize::MAX,
            usize::MAX,
            &mut Preparation::default(),
        )
        .unwrap()
        .support(Support::Either);
        let support = if positions {
            support.positions()
        } else {
            support
        };
        for policy in SCHEDULES {
            for star in [false, true] {
                let mut stats = Stats::default();
                let result = nav.count([&a, &b], 7, star, policy, 1000, &mut stats);
                assert_eq!(
                    result,
                    Ok(expected[star as usize]),
                    "{input:?} {mode:?} {policy:?} {star}"
                );
                let mut paid = Stats::default();
                assert_eq!(
                    support.count([&a, &b], 7, star, policy, stats.peak_records, &mut paid),
                    result
                );
                assert_eq!(
                    (paid.events, paid.reused, paid.meetings, paid.starts),
                    (stats.events, stats.reused, stats.meetings, stats.starts)
                );
                assert!(paid.peak_records <= stats.peak_records);
                for reuse in [
                    Reuse::Leader,
                    Reuse::Minimum,
                    Reuse::Raw,
                    Reuse::Joint,
                    Reuse::Epoch,
                    Reuse::Refined(Seed::Implicit),
                    Reuse::Stamped(Seed::Implicit),
                    Reuse::Refined(Seed::Late),
                    Reuse::Stamped(Seed::Late),
                    Reuse::Refined(Seed::Unit),
                    Reuse::Stamped(Seed::Unit),
                    Reuse::Refined(Seed::Split),
                    Reuse::Stamped(Seed::Split),
                    Reuse::Refined(Seed::Vector(8)),
                    Reuse::Refined(Seed::Vector(64)),
                    Reuse::Refined(Seed::Vector(usize::MAX)),
                    Reuse::Stamped(Seed::Vector(8)),
                    Reuse::Stamped(Seed::Vector(64)),
                    Reuse::Stamped(Seed::Vector(usize::MAX)),
                ] {
                    let plan = Navigator::prepare(
                        &db,
                        mode,
                        usize::MAX,
                        usize::MAX,
                        &mut Preparation::default(),
                    )
                    .unwrap()
                    .support(Support::Either)
                    .reuse(reuse);
                    let plan = if positions { plan.positions() } else { plan };
                    let mut smaller = Stats::default();
                    assert_eq!(
                        plan.count([&a, &b], 7, star, policy, paid.peak_records, &mut smaller),
                        result,
                        "{input:?} {mode:?} {policy:?} reuse {reuse:?} {star}"
                    );
                    assert_eq!(smaller.events, paid.events);
                    assert_eq!(smaller.starts, paid.starts);
                    assert_eq!(smaller.meetings, paid.meetings);
                    assert_eq!(smaller.reused, paid.reused);
                    assert_eq!(smaller.releases, paid.releases);
                    assert_eq!(smaller.prepaid_pairs, paid.prepaid_pairs);
                    assert_eq!(smaller.work.read_bytes, paid.work.read_bytes);
                    assert!(smaller.peak_records <= paid.peak_records);
                    assert!(smaller.tables.peak[0] <= smaller.tables.peak[1]);
                }
                let mut compact_stats = Stats::default();
                assert_eq!(
                    compact.count(
                        [&a, &b],
                        7,
                        star,
                        policy,
                        stats.peak_records,
                        &mut compact_stats
                    ),
                    result
                );
                assert_eq!(compact_stats.events, stats.events);
                assert_eq!(compact_stats.reused, stats.reused);
                assert_eq!(compact_stats.meetings, stats.meetings);
                assert!(compact_stats.peak_records <= stats.peak_records);
                assert_eq!(
                    stats.events[0] + stats.events[1],
                    stats.steps
                        * if matches!(policy, Schedule::Paired | Schedule::Meeting) {
                            2
                        } else {
                            1
                        }
                        + if policy == Schedule::Early {
                            stats.events[1]
                        } else {
                            0
                        }
                );
            }
        }
    }
}

#[test]
fn exhaustive_weighted_role_bags() {
    let ids = [0, 1, u64::MAX];
    for graph in 0..512 {
        let mut rows = Vec::new();
        let mut closure = [[false; 3]; 3];
        let mut active = [false; 3];
        for i in 0..3 {
            for j in 0..3 {
                if graph & (1 << (i * 3 + j)) != 0 {
                    let edge = [ids[i], 7, ids[j]];
                    rows.extend([edge, edge]);
                    closure[i][j] = true;
                    active[i] = true;
                    active[j] = true;
                }
            }
        }
        // A node may be active solely through a different predicate.
        if graph % 2 == 1 {
            rows.push([1, u64::MAX, 1]);
            active[1] = true;
        }
        rows.sort_unstable();
        for k in 0..3 {
            for i in 0..3 {
                for j in 0..3 {
                    closure[i][j] |= closure[i][k] && closure[k][j];
                }
            }
        }
        let mut answer = [0; 2];
        for i in 0..3 {
            for j in 0..3 {
                let mass = [5u128, 7, 5][i] * [1, 8, 13][j];
                if closure[i][j] {
                    answer[0] += mass;
                    answer[1] += mass;
                } else if i == j && active[i] {
                    answer[1] += mass;
                }
            }
        }
        check::<false>(&rows, answer);
        check::<true>(&rows, answer);
        guarded::exhaustive::<false>(&rows, answer);
        guarded::exhaustive::<true>(&rows, answer);
    }
}

#[test]
fn early_half_can_starve_shared_reverse() {
    let input: Vec<_> = (0..64).map(|i| [i, 8, i]).chain([[128, 7, 128]]).collect();
    let a: Vec<_> = (0..64).map(|i| (i, 1)).collect();
    let db = Fibers::<false>::build(&input);
    let nav =
        Navigator::prepare(&db, Projection::Cells, 0, 0, &mut Preparation::default()).unwrap();
    let mut stats = Stats::default();
    for (policy, events) in [
        (Schedule::Early, [64, 0]),
        (Schedule::Paired, [1, 1]),
        (Schedule::Meeting, [1, 1]),
    ] {
        assert_eq!(
            nav.count([&a, &[(99, 1)]], 7, false, policy, 1024, &mut stats),
            Ok(0)
        );
        assert_eq!(stats.events, events);
    }
}

#[test]
fn reservations_and_overflow_never_return_prefix() {
    let db = Fibers::<false>::build(&[[0, 1, 0], [0, 1, 1], [0, 1, 2], [1, 1, 0]]);
    assert!(matches!(
        Navigator::prepare(&db, Projection::Cells, 0, 100, &mut Preparation::default()),
        Err(Failure::Budget)
    ));
    let nav =
        Navigator::prepare(&db, Projection::Cells, 10, 10, &mut Preparation::default()).unwrap();
    let mut stats = Stats::default();
    let a = [(0, 2), (1, 5)];
    assert_eq!(
        nav.count([&a, &a], 1, true, Schedule::Meeting, 200, &mut stats),
        Ok(49)
    );
    let used = stats.peak_records;
    for budget in 0..used {
        assert_eq!(
            nav.count([&a, &a], 1, true, Schedule::Meeting, budget, &mut stats),
            Err(Failure::Budget)
        );
        assert!(stats.peak_records <= budget);
    }
    let huge = [(0, u64::MAX); 2];
    for star in [false, true] {
        assert_eq!(
            nav.count([&huge, &huge], 1, star, Schedule::Paired, 200, &mut stats),
            Err(Failure::Overflow)
        );
    }
}

#[test]
fn inactive_star_identity_and_absent_predicate_are_free() {
    let db = Fibers::<false>::build(&[[1, 7, 2]]);
    for mode in PROJECTIONS {
        let nav = Navigator::prepare(&db, mode, 100, 100, &mut Preparation::default()).unwrap();
        for policy in SCHEDULES {
            for (id, p, expected) in [(7, 7, 0), (99, 7, 0), (1, 8, 6), (2, 7, 6)] {
                let mut stats = Stats::default();
                assert_eq!(
                    nav.count([&[(id, 2)], &[(id, 3)]], p, true, policy, 100, &mut stats),
                    Ok(expected)
                );
                assert_eq!((stats.class_pairs, stats.events), (0, [0, 0]));
            }
        }
    }
}

#[test]
fn defer_an_entire_row_and_retire_interrupted_queues() {
    let input: Vec<_> = (0..64).map(|i| [i, 8, i]).chain([[128, 7, 128]]).collect();
    let a: Vec<_> = (0..64).map(|i| (i, 1)).collect();
    let b = [(1024, 1)];
    let db = Fibers::<false>::build(&input);
    let nav =
        || Navigator::prepare(&db, Projection::Cells, 0, 0, &mut Preparation::default()).unwrap();
    let mut stats = Stats::default();
    let mut count = |reader: Navigator<'_, false>, budget| {
        let answer = reader.count([&a, &b], 7, false, Schedule::Paired, budget, &mut stats);
        (answer, stats.starts, stats.peak_records)
    };
    let eager = count(nav(), 1000);
    let deferred = count(nav().defer(), 1000);
    assert_eq!(eager.1, [64, 1]);
    assert_eq!(deferred.1, [1, 1]);
    assert_eq!(count(nav(), deferred.2).0, Err(Failure::Budget));
    for reader in [nav().defer(), nav().retire().defer()] {
        assert_eq!(count(reader, deferred.2).0, Ok(0));
    }
    assert_eq!(count(nav().defer(), deferred.2 - 1).0, Err(Failure::Budget));
    // The first positive ends its unfinished list with work still queued.
    let mut stats = Stats::default();
    let compact = nav().retire();
    assert_eq!(
        compact.count([&a, &a], 8, false, Schedule::Reverse, 500, &mut stats),
        Ok(64)
    );
    assert_eq!(stats.starts, [0, 64]);
    let peak = stats.peak_records;
    assert_eq!(
        compact.count([&a, &a], 8, false, Schedule::Reverse, peak - 1, &mut stats),
        Err(Failure::Budget)
    );
    assert_eq!(
        nav().count([&a, &a], 8, false, Schedule::Reverse, peak, &mut stats),
        Err(Failure::Budget)
    );
}

#[test]
fn every_release_policy_consumes_the_current_pivot_before_prepayment() {
    let input = [
        [0, 3, 0],
        [0, 3, 1],
        [1, 3, 2],
        [2, 3, 1],
        [4, 3, 7],
        [9, 1, 2],
    ];
    let mut bags = [(0, 1), (1, 2), (2, 3), (1, 4), (3, 1), (9, 5)];
    let targets = [(2, 1), (1, 7), (0, 2), (4, 1), (2, 5), (7, 2), (3, 3)];
    let db = Fibers::<false>::build(&input);
    for policy in SCHEDULES {
        for mode in PROJECTIONS {
            for star in [false, true] {
                bags.rotate_left(1);
                let run = |reclaim, defer, cap| {
                    let nav = Navigator::prepare(&db, mode, 256, 256, &mut Preparation::default())
                        .unwrap()
                        .positions()
                        .retire()
                        .support(reclaim);
                    let nav = if defer { nav.defer() } else { nav };
                    let mut stats = Stats::default();
                    let answer = nav.count([&bags, &targets], 3, star, policy, cap, &mut stats);
                    (answer, stats)
                };
                for defer in [false, true] {
                    let (answer, base) = run(Support::All, defer, usize::MAX);
                    assert!(answer.is_ok());
                    for reclaim in [
                        Support::Pending,
                        Support::Last,
                        Support::Exhaust,
                        Support::Saturate,
                        Support::Either,
                    ] {
                        let (value, test) = run(reclaim, defer, base.peak_records);
                        assert_eq!(value, answer);
                        assert_eq!(
                            (
                                test.events,
                                test.reused,
                                test.meetings,
                                test.steps,
                                test.starts
                            ),
                            (
                                base.events,
                                base.reused,
                                base.meetings,
                                base.steps,
                                base.starts
                            )
                        );
                        assert_eq!(
                            run(reclaim, defer, test.peak_records - 1).0,
                            Err(Failure::Budget)
                        );
                    }
                }
            }
        }
    }
}

mod guarded;
