use super::*;
use crate::contract::Triple;

const PROJECTIONS: [Projection; 6] = [
    Projection::Raw,
    Projection::Group,
    Projection::Coalesced,
    Projection::Cells,
    Projection::Marks,
    Projection::Stream,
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
        for policy in SCHEDULES {
            for star in [false, true] {
                let mut stats = Stats::default();
                let result = nav.count([&a, &b], 7, star, policy, 1000, &mut stats);
                assert_eq!(
                    result,
                    Ok(expected[star as usize]),
                    "{input:?} {mode:?} {policy:?} {star}"
                );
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
