use super::*;

const ARMS: [Guard; 18] = [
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
];

pub(super) fn same_steps(old: &Stats, new: &Stats) {
    assert_eq!(old.starts, new.starts);
    assert_eq!(old.events, new.events);
    assert_eq!(old.ends, new.ends);
    assert_eq!(old.steps, new.steps);
    assert_eq!(old.meetings, new.meetings);
    assert_eq!(old.positions, new.positions);
    assert_eq!(old.class_pairs - old.reused, new.class_pairs - new.reused);
    assert!(new.peak_records <= old.peak_records);
    let removed = old.class_pairs - new.class_pairs;
    let f = &new.selection.fold;
    assert!(removed <= f.slots);
    assert!(removed + f.rows >= f.slots);
    assert!(removed >= f.capacity + f.rows);
    assert!(f.credited <= f.hits && f.hits <= f.capacity);
    assert!(f.rejected <= f.tested);
}

fn pad(rows: &mut Vec<Triple>) {
    // An unreachable pivot with a deep reverse queue. Under predicate
    // 8, each trailing target gets a distinct owner.
    rows.extend((100..116).flat_map(|s| [[s, 7, 20], [s, 8, s]]));
    rows.extend((30..51).map(|s| [s, 8, s]));
    rows.push([81, 8, 80]);
    rows.sort_unstable();
}

#[test]
fn late_star_payment_on_either_shore_including_a_resumed_source() {
    for left_promoted in [false, true] {
        let mut graph = Vec::new();
        let (left, mut right, expected) = if left_promoted {
            graph.extend([[1, 7, 1], [1, 7, 80], [2, 7, 1], [2, 7, 80]]);
            (vec![(1, 3), (2, 5)], vec![(20, 3), (1, 11)], 88)
        } else {
            graph.extend([[1, 7, 1], [1, 7, 3], [1, 7, 80]]);
            (vec![(1, 3)], vec![(1, 11), (20, 3), (3, 5)], 48)
        };
        pad(&mut graph);
        right.extend((30..51).map(|s| (s, 2)));
        let db = Fibers::<false>::build(&graph);
        let bags = [&left[..], &right[..]];
        for policy in POLICIES {
            for projection in PROJECTIONS {
                let mut old = Stats::default();
                let original = select(&db, projection).guard(Guard::Selected);
                assert_eq!(
                    original.count(bags, 7, true, policy, usize::MAX, &mut old),
                    Ok(expected)
                );
                for arm in ARMS {
                    let nav = select(&db, projection).guard(arm);
                    let mut now = Stats::default();
                    assert_eq!(
                        nav.count(bags, 7, true, policy, usize::MAX, &mut now),
                        Ok(expected)
                    );
                    same_steps(&old, &now);
                    let f = &now.selection.fold;
                    if arm != Guard::Narrow && policy != Schedule::Reverse {
                        assert!(f.rows > 0);
                        if projection != Projection::Raw {
                            assert_eq!(f.credited, 1, "{policy:?} {projection:?} {arm:?} promoted={left_promoted} {now:?}");
                            assert_eq!(f.rows, if left_promoted { 2 } else { 1 });
                        }
                    } else {
                        assert_eq!(now.class_pairs, old.class_pairs);
                    }
                    if arm != Guard::Fold && policy != Schedule::Reverse {
                        assert!(f.rejected > 0);
                    }
                    let limit = now.peak_records;
                    assert_eq!(
                        nav.count(bags, 7, true, policy, limit, &mut now),
                        Ok(expected)
                    );
                    assert_eq!(
                        nav.count(bags, 7, true, policy, limit - 1, &mut now),
                        Err(Failure::Budget)
                    );
                }
            }
        }
    }
}

#[test]
fn an_unreachable_overflow_must_not_disappear_in_the_skipped_suffix() {
    let mut rows = vec![[1, 7, 2]];
    pad(&mut rows);
    let db = Fibers::<false>::build(&rows);
    let left = [(1, u64::MAX), (1, u64::MAX)];
    let mut right = vec![(20, 1)];
    right.extend((30..50).map(|s| (s, 1)));
    right.push((50, u64::MAX));
    for mode in [
        Guard::Selected,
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
        let nav = select(&db, Projection::Marks).guard(mode);
        let mut stats = Stats::default();
        assert_eq!(
            nav.count(
                [&left, &right],
                7,
                false,
                Schedule::Meeting,
                usize::MAX,
                &mut stats
            ),
            Err(Failure::Overflow)
        );
        assert_eq!(
            stats.selection.fold.overflow_fallback,
            mode != Guard::Selected
        );
    }
}

#[test]
fn a_nondemanded_arrival_advances_a_pending_cut() {
    // The aliases 4 and 7 share a role. The compressed list omits 7.
    // The out-of-demand hit 9 must move the cut past the request for 7.
    let db = Fibers::<false>::build(&[[1, 7, 4], [1, 7, 7], [1, 7, 9], [2, 7, 9]]);
    let bags = [&[(1, 1)][..], &[(7, 2)][..]];
    let mut stats = Stats::default();
    let nav = select(&db, Projection::Marks).guard(Guard::Combined);
    assert_eq!(
        nav.count(bags, 7, false, Schedule::Forward, usize::MAX, &mut stats),
        Ok(2)
    );
    assert_eq!(stats.selection.fold.rejected, 1);
    assert_eq!(stats.events[0], 2);
}

/// The final rank is a live bit, not a sentinel. A wide opposite factor
/// declines the whole request before a direct register is constructed.
#[test]
fn rank_127_and_a_wide_opposite_factor() {
    let db = Fibers::<false>::build(&[[1, 7, 200], [200, 7, 1]]);
    for n in [127, 128, 129] {
        let right: Vec<_> = (2..=n).map(|id| (id, 3)).chain([(200, 7)]).collect();
        assert_eq!(right.len(), n as usize);
        let left = [(1, 5)];
        for bags in [[&left[..], &right[..]], [&right[..], &left[..]]] {
            for policy in POLICIES {
                let mut explicit = Stats::default();
                let raw = select(&db, Projection::Raw);
                let expected = raw.count(bags, 7, false, policy, usize::MAX, &mut explicit);
                assert_eq!(expected, Ok(35));
                for arm in [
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
                    let nav = select(&db, Projection::Raw).guard(arm);
                    let mut now = Stats::default();
                    assert_eq!(
                        nav.count(bags, 7, false, policy, usize::MAX, &mut now),
                        expected
                    );
                    assert_eq!(now.selection.wide, n > 128);
                    assert_eq!(now.events, explicit.events);
                    assert_eq!(now.ends, explicit.ends);
                    if n <= 128 {
                        assert_eq!(now.selection.fold.hits, now.selection.fold.capacity);
                    }
                    let grant = now.peak_records;
                    assert_eq!(nav.count(bags, 7, false, policy, grant, &mut now), expected);
                    assert_eq!(
                        nav.count(bags, 7, false, policy, grant - 1, &mut now),
                        Err(Failure::Budget)
                    );
                }
            }
        }
    }
}

#[test]
fn alias_of_an_unrelated_owner_must_cross_a_demanded_threshold() {
    // Only 7 is selected. 9 is an alias of 2, with a fresh continuation.
    // The demanded owner's first arrival is 4, but 7 is suppressed.
    // The undemanded alias 9 must advance the cut even if its lookup is skipped.
    let rows = [
        [1, 7, 2],
        [1, 7, 4],
        [1, 7, 7],
        [1, 7, 9],
        [3, 7, 2],
        [3, 7, 9],
        [9, 7, 11],
    ];
    let db = Fibers::<false>::build(&rows);
    let bags = [&[(1, 1)][..], &[(7, 3)][..]];
    for arm in [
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
        let mut now = Stats::default();
        let nav = select(&db, Projection::Marks).guard(arm);
        assert_eq!(
            nav.count(bags, 7, false, Schedule::Forward, usize::MAX, &mut now),
            Ok(3)
        );
        assert_eq!(now.events, [3, 0]);
        assert_eq!(now.selection.aliases, u64::from(arm != Guard::Mask));
    }
}

/// A second literal can share its owner's rank without sharing the
/// moment at which the class certifies that literal.
#[test]
fn two_terms_fit_the_last_owner_without_sharing_a_cut() {
    for last in [16, 17, 18, 33, 34, 65, 66, 129, 130] {
        let mut graph = vec![[1, 7, 1], [1, 7, 2]];
        graph.extend((3..=last).map(|x| [1000 + x, 8, x]));
        let db = Fibers::<false>::build(&graph);
        let right: Vec<_> = (1..=last).map(|id| (id, id)).collect();
        for arm in [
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
            let nav = select(&db, Projection::Marks).guard(arm);
            let mut stats = Stats::default();
            let mass = nav.count(
                [&[(1, 1)], &right],
                7,
                true,
                Schedule::Forward,
                usize::MAX,
                &mut stats,
            );
            assert_eq!(mass, Ok(3));
            let s = &stats.selection;
            assert_eq!(s.collisions, 1);
            assert_eq!(s.right, last as usize);
            assert_eq!(s.wide, last > 129);
            assert_eq!(s.largest_axis, last as usize - 1);
            if cfg!(target_pointer_width = "64") && arm == Guard::Small {
                assert_eq!(
                    s.cursor_extra,
                    if (18..=129).contains(&last) { 48 } else { 16 }
                );
            }
            if matches!(arm, Guard::Borrowed | Guard::Sealed) {
                assert_eq!(
                    s.cursor_extra,
                    match last {
                        0..=33 => 8,
                        34..=65 => 16,
                        66..=129 => 32,
                        _ => 16,
                    }
                );
            }
            if arm == Guard::Implicit {
                assert_eq!(
                    s.cursor_extra,
                    match last {
                        34..=65 => 24,
                        66..=129 => 40,
                        _ => 16,
                    }
                );
            }
            assert_eq!(s.fold.hits, 1);
            assert_eq!(s.fold.capacity, if last <= 129 { 1 } else { 3 });
        }
    }
}
