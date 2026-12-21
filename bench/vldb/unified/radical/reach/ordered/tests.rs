use super::*;
use crate::contract::{Index, Triple};
use crate::radical::{Cover, Routing, Shape, SpanIndex};
use std::collections::{BTreeMap, VecDeque};

const P: u64 = 7;
const LIMIT: usize = 8 << 20;

/// Seed outside the settled map so a diagonal requires a real return.
fn lengths(rows: &[Triple], s: u64) -> BTreeMap<u64, usize> {
    let mut queue = VecDeque::from([(s, 0)]);
    let mut lengths = BTreeMap::new();
    while let Some((from, d)) = queue.pop_front() {
        for &[u, p, v] in rows {
            if p == P && u == from && !lengths.contains_key(&v) {
                lengths.insert(v, d + 1);
                queue.push_back((v, d + 1));
            }
        }
    }
    lengths
}

fn checked(db: Relation, rows: &[Triple], left: &[Endpoint], right: &[Endpoint]) -> Proof {
    let mut bytes = Vec::new();
    db.write(&mut bytes).unwrap();
    let db = Relation::open(&bytes).unwrap();
    let mut w = Work::default();
    let got = Advance::Certified
        .solve(&db, P, left, right, LIMIT, &mut w)
        .unwrap();
    assert_eq!(w.decoded, 0);
    let literal = Advance::Every
        .solve(&db, P, left, right, LIMIT, &mut w)
        .unwrap();
    let shared = Advance::Shared
        .solve(&db, P, left, right, LIMIT, &mut w)
        .unwrap();
    assert_eq!(w.decoded, 0);
    assert_eq!(shared.count(), literal.count());
    assert_eq!(shared.witnesses().len(), literal.witnesses().len());
    let cache = shared.metrics();
    let reference = literal.metrics();
    assert_eq!(cache.search.scheduled, reference.search.scheduled);
    assert_eq!(cache.search.expanded, reference.search.expanded);
    assert_eq!(cache.links, reference.links);
    if let Some(info) = &cache.reuse {
        let observed = &cache.search.exploration;
        let original = &reference.search.exploration;
        assert_eq!(observed.probes + info.skipped, original.probes);
        assert!(info.successors <= rows.len() as u64);
        assert!(info.ranges <= info.slots && info.slots <= rows.len() as u64);
        assert!(observed.transitions <= original.transitions);
        assert!(observed.transitions <= rows.len() as u64 * cache.subject_classes as u64);
    }
    assert_eq!(got.count(), literal.count());
    assert_eq!(got.witnesses().len(), literal.witnesses().len());
    let sorted = |input: &[Endpoint]| {
        let mut x = input.to_vec();
        x.retain(|r| r.1 > 0);
        x.sort_unstable();
        x
    };
    let l = sorted(left);
    let r = sorted(right);
    assert_eq!(got.sources(), l);
    assert_eq!(got.targets(), r);
    let shortest = l.iter().map(|x| lengths(rows, x.0)).collect::<Vec<_>>();
    let mut pairs = vec![vec![false; r.len()]; l.len()];
    let mut last = None;
    for ((witness, other), reuse) in got
        .witnesses()
        .zip(literal.witnesses())
        .zip(shared.witnesses())
    {
        assert_eq!(witness.rectangle(), reuse.rectangle());
        assert_eq!(witness.terminal_head(), reuse.terminal_head());
        let (a, b) = witness.rectangle();
        assert_eq!(other.rectangle(), (a.clone(), b.clone()));
        assert_eq!(witness.terminal_head(), other.terminal_head());
        assert!(witness.terminal_head() < db.incidence_dimensions()[0]);
        if let Some((prev, next)) = last {
            assert!(prev < a.start || prev == a.start && next <= b.start);
        }
        last = Some((a.start, b.end));
        let mut example = vec![999];
        assert!(!witness.path(a.end, b.start, &mut example));
        assert!(!witness.path(a.start, b.end, &mut example));
        assert_eq!(example, vec![999]);
        let mut first = vec![];
        assert!(witness.path(a.start, b.start, &mut first));
        assert!(first.len() >= 2);
        for i in a.clone() {
            for j in b.clone() {
                assert!(!std::mem::replace(&mut pairs[i][j], true));
                let mut chain = vec![];
                assert!(witness.path(i, j, &mut chain));
                let mut second = vec![];
                assert!(other.path(i, j, &mut second));
                assert_eq!(chain, second);
                second.clear();
                assert!(reuse.path(i, j, &mut second));
                assert_eq!(chain, second);
                assert_eq!(chain[0], l[i].0);
                assert_eq!(*chain.last().unwrap(), r[j].0);
                assert_eq!(chain.len() - 1, shortest[i][&r[j].0]);
                assert_eq!(chain[1..chain.len() - 1], first[1..first.len() - 1]);
                for edge in chain.windows(2) {
                    assert!(rows.contains(&[edge[0], P, edge[1]]));
                }
            }
        }
    }
    let mut total = 0u128;
    for (i, &(_, u)) in l.iter().enumerate() {
        for (j, &(o, v)) in r.iter().enumerate() {
            let reached = shortest[i].contains_key(&o);
            assert_eq!(pairs[i][j], reached);
            if reached {
                total += u128::from(u) * u128::from(v);
            }
        }
    }
    let mut ordered = vec![];
    assert!(got.visit_pairs(|i, j, item| {
        let (a, b) = item.rectangle();
        assert!(a.contains(&i) && b.contains(&j));
        ordered.push((i, j));
        true
    }));
    let mut expected = vec![];
    for (i, left) in pairs.iter().enumerate() {
        for (j, ok) in left.iter().enumerate() {
            if *ok {
                expected.push((i, j));
            }
        }
    }
    assert_eq!(ordered, expected);
    let mut called = 0;
    assert_eq!(
        got.visit_pairs(|_, _, _| {
            called += 1;
            false
        }),
        expected.is_empty()
    );
    assert_eq!(called, expected.len().min(1));
    assert_eq!(total, got.count());
    got
}

#[test]
fn all_three_node_digraphs_have_exact_weighted_shortest_witnesses() {
    let ids = [0, 5, u64::MAX];
    let left = [(0, 2), (5, 0), (77, 1), (u64::MAX, 3), (5, 7), (0, 7)];
    let right = [(5, 8), (5, 4), (0, 2), (0, 1), (87, 10), (u64::MAX, 13)];
    for mask in 0..512 {
        let mut rows = vec![[0, 2, 77], [5, 11, 0], [u64::MAX, 0, 87]];
        for i in 0..9 {
            if mask >> i & 1 != 0 {
                rows.extend([[ids[i / 3], P, ids[i % 3]]; 2]);
            }
        }
        rows.sort_unstable();
        for db in [
            Relation::routed(&rows, Shape::Runs, Routing::Reverse),
            Relation::rectangles(&rows, Cover::Minimum, Routing::Forward),
            Relation::spliced(&rows, Routing::Mirrored, None),
        ] {
            checked(db, &rows, &left, &right);
        }
    }
}

#[test]
fn direct_rectangles_stop_without_expanding_one_terminal() {
    let rows = (0..32)
        .flat_map(|s| (0..32).map(move |o| [s, P, o]))
        .collect::<Vec<_>>();
    let ends = [(0, 1), (2, 3), (14, 3), (2, 1), (31, 7)];
    let proof = checked(
        Relation::routed(&rows, Shape::Runs, Routing::Reverse),
        &rows,
        &ends,
        &ends,
    );
    assert_eq!(proof.count(), 225);
    assert_eq!(proof.witnesses().len(), 1);
    assert_eq!(proof.metrics().search.expanded, 0);
    assert_eq!(proof.metrics().links, 0);
}

#[test]
fn negative_demand_forces_exhaustion_but_can_jump_over_all_repeated_successors() {
    let mut rows = vec![];
    for s in 1..=256 {
        rows.push([0, P, s]);
        rows.push([s, P, 500]);
    }
    rows.extend([[500, P, 501], [777, P, 778]]);
    rows.sort_unstable();
    let left = [(0, 5), (0, 2)];
    let right = [(501, 2), (778, 13), (500, 3), (6, 5)];
    for cover in [Cover::Vertical, Cover::Minimum] {
        let db = Relation::rectangles(&rows, cover, Routing::Reverse).fold_spans(SpanIndex::Rank);
        let proof = checked(db, &rows, &left, &right);
        assert_eq!(proof.count(), 70);
        assert_eq!(proof.metrics().links, 2);
        assert!(proof.metrics().search.exploration.jumps > 0);
        assert!(proof.metrics().search.exploration.probes <= 3);
    }
}

#[test]
fn literal_and_jump_agree_across_nested_crossed_and_periodic_covers() {
    let mut rows = Vec::new();
    for s in 0..21 {
        for j in 0..3 {
            rows.push([s, P, 3 * (s % 5) + j]);
        }
        if s % 3 == 0 || s > 17 {
            rows.push([s, P, 20]);
        }
        if s < 13 {
            rows.push([s, 3, 0]);
        }
        if s >= 5 {
            rows.push([s, 9, 1]);
        }
    }
    rows.sort_unstable();
    let ends = (0..22).rev().map(|i| (i, i % 4 + 1)).collect::<Vec<_>>();
    for route in [Routing::Forward, Routing::Reverse, Routing::Mirrored] {
        for db in [
            Relation::routed(&rows, Shape::Balanced, route),
            Relation::routed(&rows, Shape::Runs, route),
            Relation::rectangles(&rows, Cover::Minimum, route),
            Relation::strided(&rows, route, None),
            Relation::spliced(&rows, route, None),
        ] {
            checked(db.fold_spans(SpanIndex::Search), &rows, &ends, &ends);
        }
    }
}

#[test]
fn empty_weights_checked_overflow_and_allocation_refusals_are_distinct() {
    let rows = [[0, P, 0], [0, P, 1], [1, P, 0]];
    let db = Relation::build(&rows);
    let mut w = Work::default();
    let max = [(0, u64::MAX); 2];
    let small = [(0, 1), (1, 2)];
    assert_eq!(
        Advance::Certified
            .solve(&db, P, &[(0, 0)], &max, LIMIT, &mut w)
            .unwrap()
            .count(),
        0
    );
    assert_eq!(
        Advance::Certified
            .solve(&db, 4, &max, &max, LIMIT, &mut w)
            .unwrap()
            .count(),
        0
    );
    assert_eq!(
        Advance::Certified
            .solve(&db, P, &max, &max, LIMIT, &mut w)
            .unwrap_err(),
        Failure::Overflow
    );
    let proof = Advance::Certified
        .solve(&db, P, &small, &small, LIMIT, &mut w)
        .unwrap();
    let use_bytes = proof.metrics().allocation_bound;
    for limit in [0, 1, 24, 1024, use_bytes - 1] {
        assert!(
            matches!(Advance::Certified.solve(&db,P,&small,&small,limit,&mut w), Err(Failure::Budget {bound,limit:l}) if bound>l as u128 && l==limit)
        );
    }
    assert_eq!(
        Advance::Certified
            .solve(&db, P, &small, &small, use_bytes, &mut w)
            .unwrap()
            .count(),
        9
    );
}

#[test]
fn one_bridge_can_induce_more_transitions_than_physical_triples() {
    for m in [2u64, 3, 6, 8] {
        let r = m * m;
        let y = 10 * r;
        let mut rows = vec![[2 * y, P, 3 * y]];
        for i in 1..=r {
            let x = 2 * i;
            rows.extend([[0, P, x], [x, P, y], [x + 1, P + 1, x]]);
        }
        for a in 0..m {
            for b in 0..m {
                for s in y - a..=y + b {
                    rows.push([s, P, 4 * y + a * m + b]);
                }
            }
        }
        rows.sort_unstable();
        assert_eq!(rows.len() as u64, m * m * m + 3 * r + 1);
        let db = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
        let proof = checked(db, &rows, &[(0, 1)], &[(3 * y, 1)]);
        assert_eq!(proof.count(), 0);
        let info = &proof.metrics().search;
        assert_eq!(info.scheduled, 2 * r + 1);
        assert_eq!(info.expanded, 2 * r + 1);
        assert_eq!(info.exploration.transitions, r * r + r);
        let db = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
        let proof = Advance::Shared
            .solve(
                &db,
                P,
                &[(0, 1)],
                &[(3 * y, 1)],
                LIMIT,
                &mut Work::default(),
            )
            .unwrap();
        assert_eq!(proof.metrics().search.exploration.transitions, 2 * r);
        let factored = proof.metrics().reuse.as_ref().unwrap();
        assert_eq!(factored.skipped, r - 1);
        assert_eq!(factored.objects, 2 * r + 1);
        assert_eq!(factored.successors, 2 * r);
    }
}

#[test]
fn touched_pages_and_successor_compression_reuse_only_structure_across_epochs() {
    let (r, d) = (40, 600);
    let mut rows = vec![[900, P, 2], [900, P, 4], [999, P, 9999]];
    for i in 1..=r {
        let x = 2 * i;
        rows.extend([[0, P, x], [x + 1, P + 1, 20]]);
        rows.extend((0..d).map(|j| [x, P, 1000 + j]));
    }
    rows.sort_unstable();
    let left = [(0, 2), (900, 3)];
    let right = [(9999, 4)];
    for db in [
        Relation::routed(&rows, Shape::Runs, Routing::Reverse),
        Relation::rectangles(&rows, Cover::Minimum, Routing::Mirrored),
    ] {
        let mut w = Work::default();
        let proof = Advance::Shared
            .solve(&db, P, &left, &right, LIMIT, &mut w)
            .unwrap();
        assert_eq!(proof.count(), 0);
        let m = proof.metrics();
        let seen = m.reuse.as_ref().unwrap();
        assert_eq!(seen.objects, r + d);
        assert_eq!(seen.successors, r);
        assert_eq!(seen.skipped, r * d);
        assert!(seen.hops <= 2 * d + r);
        assert_eq!(m.search.exploration.probes, r + 2 * d + 2);
        assert_eq!(m.search.exploration.transitions, r + 2);
        let bound = m.allocation_bound;
        assert!(matches!(
            Advance::Shared.solve(&db, P, &left, &right, bound - 1, &mut w),
            Err(Failure::Budget { .. })
        ));
        assert_eq!(
            Advance::Shared
                .solve(&db, P, &left, &right, bound, &mut w)
                .unwrap()
                .count(),
            0
        );
    }
}

#[test]
fn a_single_early_witness_can_make_eager_interval_capture_expensive() {
    for n in [128u64, 4096] {
        let mut rows = (0..2 * n).map(|j| [j % 2, P, 10 + j]).collect::<Vec<_>>();
        rows.push([10, P, u64::MAX]);
        rows.sort_unstable();
        let db = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
        let mut a = Work::default();
        let mut b = Work::default();
        let left = [(0, 1)];
        let right = [(u64::MAX, 1)];
        let simple = Advance::Every
            .solve(&db, P, &left, &right, LIMIT, &mut a)
            .unwrap();
        let shared = Advance::Shared
            .solve(&db, P, &left, &right, LIMIT, &mut b)
            .unwrap();
        assert_eq!(simple.count(), 1);
        assert_eq!(shared.count(), 1);
        let m = shared.metrics();
        assert_eq!(m.search.exploration.probes, 1);
        assert_eq!(m.reuse.as_ref().unwrap().ranges, n);
        assert!(b.read_bytes > a.read_bytes);
        assert!(m.allocation_bound > simple.metrics().allocation_bound);
        let cap = simple.metrics().allocation_bound;
        assert!(matches!(
            Advance::Shared.solve(&db, P, &left, &right, cap, &mut b),
            Err(Failure::Budget { .. })
        ));
    }
}
