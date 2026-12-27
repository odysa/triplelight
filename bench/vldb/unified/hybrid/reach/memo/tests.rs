use super::super::Fibers;
use super::super::{Failure, Guard, Learning, Navigator, Preparation, Projection, Schedule, Stats};
use super::{decode, encode, EMPTY, UNKNOWN};
use crate::contract::Index;
use crate::contract::Triple;

#[test]
fn lane_boundaries_and_independent_span_bit() {
    for id in [0, 125, 126, u64::MAX] {
        for bit in [0, EMPTY] {
            assert_eq!(decode(id, bit), None);
            assert_eq!(decode(id, encode(id, None) | bit), Some(None));
            for distance in 0..=125.min(id) {
                let role = Some(id - distance);
                assert_eq!(decode(id, encode(id, role) | bit), Some(role));
            }
        }
    }
    assert_eq!(encode(126, Some(0)), UNKNOWN);
    assert_eq!(encode(0, Some(u64::MAX)), UNKNOWN);
}

type Outcome = (Result<u128, Failure>, Stats);

fn assert_schedule(observed: &Outcome, expected: &Outcome) {
    assert_eq!(observed.0, expected.0);
    let check = |s: &Stats| {
        (
            s.events,
            s.ends,
            s.positions,
            s.seeks,
            s.alias_reads,
            s.suppressed,
            s.starts,
            s.steps,
            s.peak_records,
            s.meetings,
            s.reused,
            s.class_pairs,
        )
    };
    assert_eq!(check(&observed.1), check(&expected.1));
    assert_eq!(
        observed.1.selection.comparisons,
        expected.1.selection.comparisons
    );
}

fn controls<const J: bool>(values: &[u64], edges: &[Triple]) {
    let db = Fibers::<J>::build(edges);
    let mut src: Vec<_> = values
        .iter()
        .enumerate()
        .map(|(i, &v)| (v, i as u64 + 1))
        .collect();
    src.push((values[0], 3));
    let mut dst = src.clone();
    dst.reverse();
    let base =
        || Navigator::prepare(&db, Projection::Stream, 0, 0, &mut Preparation::default()).unwrap();
    let mut hits = [0u64; 3];
    for positions in [true, false] {
        for (schedule, guard) in [
            (Schedule::Forward, None),
            (Schedule::Reverse, Some(Guard::Selected)),
            (Schedule::Paired, Some(Guard::Borrowed)),
            (Schedule::Meeting, Some(Guard::Sealed)),
        ] {
            for star in [false, true] {
                let invoke = |config: Option<(Learning, usize)>, budget| {
                    let mut nav = base().retire();
                    if positions {
                        nav = nav.positions();
                    }
                    if let Some(g) = guard {
                        nav = nav.guard(g);
                    }
                    if let Some((style, bytes)) = config {
                        nav = nav.learn(style, bytes).unwrap();
                    }
                    let mut stats = Stats::default();
                    let result = nav.count([&src, &dst], 7, star, schedule, budget, &mut stats);
                    (result, stats)
                };
                let reference = invoke(None, usize::MAX);
                assert!(reference.0.is_ok());
                let peak = reference.1.peak_records;
                let refusal = invoke(None, peak - 1);
                assert_eq!(refusal.0, Err(Failure::Budget));
                for (policy, bytes) in [
                    (Learning::Roles, 2048),
                    (Learning::Reciprocal, 2048),
                    (Learning::Singletons, 2048),
                    (Learning::Singletons, 1),
                ] {
                    let spec = Some((policy, bytes));
                    let answer = invoke(spec, peak);
                    assert_schedule(&answer, &reference);
                    assert_schedule(&invoke(spec, peak - 1), &refusal);
                    let t = &answer.1.learned;
                    assert!(t.bytes <= bytes);
                    if bytes == 1 {
                        assert_eq!(t.hits, 0);
                    }
                    for (sum, n) in hits.iter_mut().zip([t.hits, t.span_hits, t.unique]) {
                        *sum += n
                    }
                }
            }
        }
    }
    assert!(hits.iter().all(|&n| n > 0), "{J} {hits:?}");
}

#[test]
fn repeated_roles_at_both_id_extremes_preserve_events_and_refusals() {
    for base in [0, u64::MAX - 255] {
        let ids: Vec<_> = (0..16).map(|v| base + v).collect();
        // Two cycles force repeated work in each direction. 16 and 17
        // have identical incoming sets but only 17 can continue on 7.
        let mut graph: Vec<_> = (0..16)
            .map(|i| [ids[i], 7, ids[(i + 1) % 8 + i / 8 * 8]])
            .collect();
        graph.extend([
            [base + 1, 7, base + 16],
            [base + 1, 7, base + 17],
            [base + 17, 7, base + 4],
            [base + 1, 7, base + 18],
            [base + 9, 7, base + 18],
            [base + 18, 11, base + 3],
            [base + 1, 7, base + 190],
            [base + 190, 7, base + 4],
            [base + 15, 11, base + 255],
        ]);
        graph.sort_unstable();
        controls::<false>(&ids, &graph);
        controls::<true>(&ids, &graph);
    }
}

#[test]
fn full_width_declines_even_with_unbounded_byte_grant() {
    let graph: Vec<_> = (0..12)
        .map(|v| [v, 7, (v + 1) % 12])
        .chain([[u64::MAX, 7, u64::MAX]])
        .collect();
    let db = Fibers::<false>::build(&graph);
    let mut prep = Preparation::default();
    assert!(matches!(
        Navigator::prepare(&db, Projection::Raw, 0, 0, &mut prep)
            .unwrap()
            .learn(Learning::Roles, 100),
        Err(Failure::Incompatible)
    ));
    let nav = Navigator::prepare(&db, Projection::Stream, 0, 0, &mut prep)
        .unwrap()
        .learn(Learning::Reciprocal, usize::MAX)
        .unwrap();
    let left: Vec<_> = (0..12).map(|n| (n, 1)).collect();
    let mut s = Stats::default();
    assert_eq!(
        nav.count(
            [&left, &[(u64::MAX, 1)]],
            7,
            false,
            Schedule::Forward,
            usize::MAX,
            &mut s
        ),
        Ok(0)
    );
    assert!(s.learned.declined);
    assert!(!s.learned.activated);
    assert_eq!(s.learned.bytes, 0);
}
