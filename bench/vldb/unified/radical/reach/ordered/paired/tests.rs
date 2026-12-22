use super::*;
use crate::{
    contract::{Index, Triple},
    radical::{Routing, Shape},
};
use std::collections::{BTreeMap, VecDeque};

const P: u64 = 17;
const LIMIT: usize = 16 << 20;

fn raw(data: &[Triple], s: u64) -> BTreeMap<u64, usize> {
    let mut q = VecDeque::from([(s, 0)]);
    let mut result = BTreeMap::new();
    while let Some((u, d)) = q.pop_front() {
        for &[x, p, v] in data {
            if x == u && p == P && !result.contains_key(&v) {
                q.push_back((v, d + 1));
                result.insert(v, d + 1);
            }
        }
    }
    result
}

fn ledger(stats: &Stats, trace: bool) {
    let cost = stats.paging.unwrap();
    assert_eq!(cost.fixed, 64 << 10);
    assert_eq!(cost.margin, 64 * cost.allocations);
    assert_eq!(cost.fixed + cost.requested + cost.margin, stats.reserved);
    assert!(cost.requested >= cost.inputs + cost.output + cost.superseded + cost.page_bytes);
    assert!(cost.page_bytes >= cost.populated);
    assert!(cost.pages <= cost.allocations);
    assert_eq!(
        cost.populated,
        stats.reached.iter().sum::<u64>() as usize * if trace { 20 } else { 8 }
    );
    assert_eq!(
        cost.pages * if trace { 2560 } else { 2048 },
        cost.page_bytes
    );
}

fn spell(proof: &Product) -> Vec<(usize, usize, Vec<u64>)> {
    proof
        .pairs()
        .map(|(i, j, w)| {
            let mut path = Vec::new();
            assert!(w.path(i, j, &mut path));
            (i, j, path)
        })
        .collect()
}

fn checked(db: Relation, data: &[Triple], left: &[Endpoint], right: &[Endpoint]) {
    let mut wire = Vec::new();
    db.write(&mut wire).unwrap();
    let db = Relation::open(&wire).unwrap();
    let order = |input: &[Endpoint]| {
        let mut v = input
            .iter()
            .copied()
            .filter(|e| e.1 > 0)
            .collect::<Vec<_>>();
        v.sort_unstable();
        v
    };
    let a = order(left);
    let b = order(right);
    let mut oracle = BTreeMap::new();
    let mut count = 0u128;
    for (i, &(s, x)) in a.iter().enumerate() {
        let distances = raw(data, s);
        for (j, &(t, y)) in b.iter().enumerate() {
            if let Some(&d) = distances.get(&t) {
                oracle.insert((i, j), d);
                count += x as u128 * y as u128;
            }
        }
    }
    for policy in [
        Policy::Forward,
        Policy::Reverse,
        Policy::Paired,
        Policy::Credit,
        Policy::Sliced,
        Policy::Funded,
    ] {
        let mut w = Work::default();
        let product = policy.product(&db, P, left, right, LIMIT, &mut w).unwrap();
        assert_eq!(w.decoded, 0);
        assert_eq!(product.count(), count);
        assert_eq!(product.sources(), a);
        assert_eq!(product.targets(), b);
        assert!(product.storage() <= product.stats().reserved);
        assert_eq!(
            w.read_bytes,
            product
                .stats()
                .setup_bytes
                .iter()
                .chain(&product.stats().expansion_bytes)
                .sum::<u64>()
        );
        let mut seen = BTreeMap::new();
        for witness in product.witnesses() {
            let (l, r) = witness.rectangle();
            for i in l {
                for j in r.clone() {
                    let mut path = Vec::new();
                    assert!(witness.path(i, j, &mut path));
                    assert_eq!(path.len(), witness.edges() + 1);
                    assert_eq!(path.len(), witness.sides().iter().sum::<usize>() + 2);
                    assert!(path.len() >= 2);
                    assert_eq!(path.first().copied(), Some(a[i].0));
                    assert_eq!(path.last().copied(), Some(b[j].0));
                    assert!(path
                        .windows(2)
                        .all(|pair| data.contains(&[pair[0], P, pair[1]])));
                    assert!(seen.insert((i, j), path.len() - 1).is_none());
                }
            }
            let mut prefix = vec![0];
            assert!(!witness.path(usize::MAX, 0, &mut prefix));
            assert_eq!(prefix, [0]);
        }
        assert_eq!(seen, oracle);
        assert!(product
            .pairs()
            .map(|(i, j, w)| ((i, j), w.edges()))
            .eq(oracle.iter().map(|(ij, d)| (*ij, *d))));
        let mut scalar = Work::default();
        let (total, stats) = policy
            .total(&db, P, left, right, LIMIT, &mut scalar)
            .unwrap();
        assert_eq!(total, count);
        if let Some(serial) = policy.serial() {
            let mut sw = Work::default();
            let proof = serial.product(&db, P, left, right, LIMIT, &mut sw).unwrap();
            assert_eq!(proof.count(), count);
            assert_eq!(spell(&proof), spell(&product));
            assert_eq!(proof.stats().expanded, product.stats().expanded);
            assert_eq!(proof.stats().contacts, product.stats().contacts);
            assert_eq!(proof.stats().reached, product.stats().reached);
            assert_eq!(sw.read_bytes, w.read_bytes);
            let mut tw = Work::default();
            let (number, summary) = serial.total(&db, P, left, right, LIMIT, &mut tw).unwrap();
            assert_eq!(number, count);
            assert_eq!(tw.read_bytes, scalar.read_bytes);
            if let Some(cost) = &proof.stats().retired {
                let active = usize::from(cost.backward);
                let other = 1 - active;
                let vertices = proof.stats().reached[other] as usize + cost.longest;
                let slots = cost.links as usize + cost.roots as usize;
                assert_eq!(cost.probes, proof.stats().rectangles as u64 + cost.links);
                assert!(cost.cleared <= proof.stats().reached[active]);
                assert_eq!(summary.retired.as_ref().unwrap().probes, 0);
                assert_eq!(
                    proof.stats().paging.unwrap().populated,
                    vertices * 20 + slots * 12
                );
                assert!(slots <= proof.stats().reached[active] as usize);
                assert_eq!(summary.paging.unwrap().populated, vertices * 8);
                assert!(cost.longest <= db.heads());
                assert_eq!(
                    sw.sorted,
                    w.sorted
                        + if cost.backward {
                            proof.stats().rectangles as u64
                        } else {
                            0
                        }
                );
            }
        }

        let mut logged = Work::default();
        let paged = policy
            .plan(true)
            .product(&db, P, left, right, LIMIT, &mut logged)
            .unwrap();
        ledger(paged.stats(), true);
        assert_eq!(product.count(), paged.count());
        assert_eq!(paged.stats().expanded, product.stats().expanded);
        assert_eq!(paged.stats().contacts, product.stats().contacts);
        assert_eq!(paged.stats().reached, product.stats().reached);
        assert_eq!(logged.read_bytes, w.read_bytes);
        assert_eq!(spell(&product), spell(&paged));
        assert!(paged.storage() <= paged.stats().reserved);
        let mut scalar_paged = Work::default();
        let (value, bill) = policy
            .plan(true)
            .total(&db, P, left, right, LIMIT, &mut scalar_paged)
            .unwrap();
        assert_eq!(value, count);
        ledger(&bill, false);
        assert_eq!(bill.expanded, stats.expanded);
        assert_eq!(scalar_paged.read_bytes, scalar.read_bytes);
        assert_eq!(stats.expanded, product.stats().expanded);
        assert!(stats.reserved <= product.stats().reserved);
        assert!(scalar.read_bytes <= w.read_bytes);
        if data.iter().any(|r| r[1] == P) && !a.is_empty() && !b.is_empty() {
            assert_eq!(w.read_bytes, scalar.read_bytes);
            assert_eq!(stats.reached, product.stats().reached);
        }
    }
}

#[test]
fn positive_diagonals_on_all_three_vertex_digraphs() {
    let ids = [0, 3, u64::MAX];
    let left = [(0, 0), (u64::MAX, 3), (0, 2), (3, 5), (3, 7), (9, 11)];
    let right = [(9, 5), (3, 4), (u64::MAX, 7), (0, 3), (0, 9)];
    for mask in 0..512 {
        let mut data = vec![[0, P + 1, 0], [9, P + 1, 3]];
        for k in 0..9 {
            if mask & (1 << k) != 0 {
                let e = [ids[k / 3], P, ids[k % 3]];
                data.extend([e, e]);
            }
        }
        data.sort_unstable();
        checked(
            Relation::routed(&data, Shape::Runs, Routing::Reverse),
            &data,
            &left,
            &right,
        );
    }
}

#[test]
fn a_first_contact_can_be_too_long() {
    // Every non-noise owner is separated physically. FIFO admits
    // 0,2,6,8,12,14 one round before the shorter 0,4,10,12,14.
    let mut rows = vec![
        [0, P, 2],
        [0, P, 4],
        [2, P, 6],
        [6, P, 8],
        [8, P, 12],
        [4, P, 10],
        [10, P, 12],
        [12, P, 14],
    ];
    rows.extend((1..14).step_by(2).map(|s| [s, P + 1, s]));
    rows.sort_unstable();
    let db = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
    let product = Policy::Paired
        .product(&db, P, &[(0, 3)], &[(14, 7)], LIMIT, &mut Work::default())
        .unwrap();
    assert_eq!(product.stats().improved, 1);
    assert_eq!(product.count(), 21);
    let mut chain = vec![99];
    assert!(product.witnesses().next().unwrap().path(0, 0, &mut chain));
    assert_eq!(chain, [99, 0, 4, 10, 12, 14]);
    checked(
        db,
        &rows,
        &[(8, 1), (0, 2), (4, 3)],
        &[(10, 2), (12, 1), (14, 1)],
    );
}

#[test]
fn row_and_column_signatures_including_empty_and_repeated_classes() {
    use crate::radical::{Cover, SpanIndex};
    let mut rows = Vec::new();
    for x in 0..28 {
        for y in 0..28 {
            let band = x < 7 && (1..12).contains(&y) || x > 17 && (8..17).contains(&y);
            if band || y == x % 3 || x % 4 == y % 4 || y > 25 && x > 4 && x < 22 {
                rows.push([x, P, y]);
            }
        }
        rows.push([x, P + 1, x]);
    }
    let left = [
        (2, 3),
        (1, 2),
        (5, 7),
        (10, 5),
        (25, 8),
        (27, 9),
        (24, 4),
        (28, 7),
        (48, 1),
    ];
    let right = [
        (1, 7),
        (2, 4),
        (10, 1),
        (7, 1),
        (10, 5),
        (18, 1),
        (22, 1),
        (26, 8),
        (27, 2),
        (50, 2),
    ];
    for route in [
        Routing::Forward,
        Routing::Reverse,
        Routing::Grid,
        Routing::Mirrored,
    ] {
        for db in [
            Relation::routed(&rows, Shape::Balanced, route),
            Relation::routed(&rows, Shape::Runs, route),
            Relation::rectangles(&rows, Cover::Minimum, route),
            Relation::rectangles(&rows, Cover::Vertical, route),
            Relation::strided(&rows, route, Some(4)),
            Relation::spliced(&rows, route, Some(4)),
        ] {
            checked(db.fold_spans(SpanIndex::Rank), &rows, &left, &right);
        }
    }
}

#[test]
fn a_receiver_opening_skips_end_events_across_many_bridges() {
    use crate::radical::{Cover, SpanIndex};
    let mut rows = Vec::new();
    rows.extend((1..=256).map(|i| [0, P, i]));
    rows.extend((1..=256).map(|i| [i, P, 700]));
    rows.extend([[700, P, 701], [800, P, 801]]);
    let left = [(0, 7), (800, 11)];
    let right = [(701, 4)];
    let db = Relation::rectangles(&rows, Cover::Vertical, Routing::Reverse)
        .fold_spans(SpanIndex::Search);
    let proof = Policy::Reverse
        .product(&db, P, &left, &right, LIMIT, &mut Work::default())
        .unwrap();
    let r = &proof.stats().explored[1];
    assert!(r.jumps > 0 && r.probes <= 6);
    assert_eq!(r.transitions, 2);
    let mut path = vec![];
    assert!(proof.witnesses().next().unwrap().path(0, 0, &mut path));
    assert_eq!(path, [0, 1, 700, 701]);
    checked(db, &rows, &left, &right);
}

#[test]
fn allocation_refusal_at_the_boundary_never_publishes_partial_counts() {
    let mut rows = (0..310).map(|i| [i, P, i + 1]).collect::<Vec<_>>();
    rows.push([310, P, 0]);
    let db = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
    let left = [(0, 5), (311, 2), (310, 7)];
    let right = [(0, 5), (0, 1), (128, 11), (290, 9)];
    for plan in [
        Policy::Forward,
        Policy::Reverse,
        Policy::Paired,
        Policy::Credit,
        Policy::Sliced,
        Policy::Funded,
    ]
    .into_iter()
    .flat_map(|p| [p.plan(false), p.plan(true)])
    {
        let full = |lim| plan.product(&db, P, &left, &right, lim, &mut Work::default());
        let total = |lim| plan.total(&db, P, &left, &right, lim, &mut Work::default());
        let proof = full(LIMIT).unwrap();
        let bound = proof.stats().reserved;
        let (count, stats) = total(bound).unwrap();
        assert_eq!(count, 12 * 26);
        assert!(stats.reserved < bound);
        assert!(matches!(full(bound-1),Err(Failure::Budget{bound:b,..}) if b==bound as u128));
        assert_eq!(full(bound).unwrap().count(), count);
        assert!(matches!(
            total(stats.reserved - 1),
            Err(Failure::Budget { .. })
        ));
        assert_eq!(total(stats.reserved).unwrap().0, count);
        let mut chain = Vec::new();
        assert!(proof.witnesses().next().unwrap().path(0, 0, &mut chain));
        assert_eq!(chain, (0..=310).chain([0]).collect::<Vec<_>>());
        if let Some(cost) = proof.stats().paging {
            ledger(proof.stats(), true);
            assert_eq!(cost.inputs, 16 * 7);
            assert_eq!(cost.output, 312 * 8);
        }
    }
}

#[test]
fn zero_absent_and_both_overflow_modes() {
    let m = u64::MAX;
    let rows = [[1, P, 1], [2, P, 2]];
    let db = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
    for plan in [
        Policy::Forward,
        Policy::Reverse,
        Policy::Paired,
        Policy::Credit,
        Policy::Sliced,
        Policy::Funded,
    ] {
        let scalar = |left: &[Endpoint], right: &[Endpoint]| {
            plan.total(&db, P, left, right, LIMIT, &mut Work::default())
                .map(|x| x.0)
        };
        assert_eq!(scalar(&[(1, m), (2, m)], &[(1, m), (2, 2)]), Ok(u128::MAX));
        assert_eq!(
            scalar(&[(1, m), (2, m)], &[(1, m), (2, 3)]),
            Err(Failure::Overflow)
        );
        assert_eq!(scalar(&[(1, m), (1, m)], &[(1, m)]), Err(Failure::Overflow));
        assert_eq!(scalar(&[(1, m), (1, m)], &[(2, m), (2, m)]), Ok(0));
        assert_eq!(scalar(&[(1, 0), (1, 3)], &[(1, 2), (2, m)]), Ok(6));
        for (p, l, r) in [
            (P, &[][..], &[(1, m)][..]),
            (P, &[(1, m)], &[(1, 0)]),
            (P + 1, &[(1, m)], &[(1, m)]),
        ] {
            let (n, s) = plan.total(&db, p, l, r, 0, &mut Work::default()).unwrap();
            assert_eq!((n, s.reserved), (0, 0));
        }
        assert!(matches!(
            plan.product(
                &db,
                P,
                &[(1, m), (2, m)],
                &[(1, m), (2, m)],
                LIMIT,
                &mut Work::default()
            ),
            Err(Failure::Overflow)
        ));
    }
    let paged = Policy::Paired.plan(true);
    assert!(matches!(
        paged.total(
            &db,
            P,
            &[(1, m), (1, m)],
            &[(1, m)],
            LIMIT,
            &mut Work::default()
        ),
        Err(Failure::Overflow)
    ));
    assert!(matches!(
        paged.total(&db, P, &[], &[], (64 << 10) - 1, &mut Work::default()),
        Err(Failure::Budget { .. })
    ));
    checked(db, &rows, &[], &[(1, m), (2, m)]);
}

#[test]
fn a_complete_block_never_expands_or_builds_position_pages() {
    let rows = (0..24)
        .flat_map(|s| (0..24).map(move |o| [s, P, o]))
        .collect::<Vec<_>>();
    let db = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
    let bag = (0..24)
        .map(|s| (s, 1 + s % 3))
        .chain([(4, 5), (0, 7)])
        .collect::<Vec<_>>();
    let mass = bag.iter().map(|v| v.1 as u128).sum::<u128>();
    let product = Policy::Paired
        .product(&db, P, &bag, &bag, 8192, &mut Work::default())
        .unwrap();
    assert_eq!(product.count(), mass * mass);
    assert_eq!(product.pairs().count(), 26 * 26);
    let s = product.stats();
    assert_eq!(s.distinct, [24, 24]);
    assert_eq!(s.classes, [1, 1]);
    assert_eq!(s.seeded, [1, 1]);
    assert_eq!(s.expansion_bytes, [0, 0]);
    assert_eq!(s.expanded, [0, 0]);
    assert_eq!((s.reused, s.rectangles), (1, 1));
}

#[test]
fn sparse_position_pages_cross_directory_boundaries() {
    let mut budget = Budget::new(LIMIT);
    let mut map = positions::Positions::new(1_000_000, &mut budget).unwrap();
    for (i, h) in [0, 127, 128, 16_383, 16_384, 999_999]
        .into_iter()
        .enumerate()
    {
        assert_eq!(map.read(h), positions::NIL);
        assert!(map.claim(h, i, &mut budget).unwrap());
        assert!(!map.claim(h, i + 1, &mut budget).unwrap());
        assert_eq!(map.read(h), i);
    }
    assert_eq!(map.read(500_000), positions::NIL);
    assert!(budget.finish(&mut Work::default()) < 32768);
}

fn compare_transpose(db: &Relation) {
    let mut w = Work::default();
    let terms = db.predicate_terms(P, &mut w);
    let active = (0..db.incidence_dimensions()[0])
        .filter(|&h| db.first_local(h, terms.clone(), &mut w).is_some())
        .collect::<Vec<_>>();
    let graph = Graph::new(db, terms);
    let mut all = [BTreeMap::new(), BTreeMap::new()];
    for (side, map) in all.iter_mut().enumerate() {
        for &h in &active {
            graph.expand(
                h,
                side == 1,
                &mut |g, x| {
                    if active.binary_search(&g).is_ok() {
                        let edge = if side == 0 { (h, g) } else { (g, h) };
                        let first = map.entry(edge).or_insert(x);
                        assert!(*first <= x);
                    }
                    true
                },
                &mut Exploration::default(),
                &mut w,
            );
        }
    }
    assert_eq!(all[0], all[1]);
}

#[test]
fn all_live_head_links_and_first_bridge_ids_transpose() {
    use crate::radical::{Cover, SpanIndex};
    let mut state = 0x1835bcafe13a81u64;
    for density in [2, 4, 6, 9, 12, 16, 20, 28] {
        let mut rows = Vec::new();
        for i in 0..20 {
            rows.push([i, P - 1, i]);
            for j in 0..20 {
                state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
                if state >> 59 < density {
                    rows.push([i, P, j]);
                }
            }
        }
        let a = [(2, 1), (0, 2), (18, 1), (13, 2), (16, 8)];
        let b = [(1, 3), (10, 2), (14, 3), (19, 2)];
        for db in [
            Relation::routed(&rows, Shape::Flat, Routing::Mirrored),
            Relation::routed(&rows, Shape::Balanced, Routing::Forward),
            Relation::rectangles(&rows, Cover::Horizontal, Routing::Reverse),
            Relation::rectangles(&rows, Cover::Minimum, Routing::Grid),
            Relation::spliced(&rows, Routing::Reverse, Some(3)),
        ] {
            let db = db.fold_spans(SpanIndex::Rank);
            compare_transpose(&db);
            checked(db, &rows, &a, &b);
        }
    }
}

mod credits;

#[test]
fn admission_widths_covered_before_large_replay() {
    use super::super::steps::Stream;
    use std::mem::size_of;
    assert!(size_of::<Endpoint>() <= 16);
    assert!(size_of::<Cursor<'_>>() <= 512);
    assert!(size_of::<Trace>() <= 64);
    assert!(size_of::<Hit>() <= 128);
    assert!(size_of::<Stream>() <= 512);
    assert!(size_of::<Vec<usize>>() <= 24);
    assert!(size_of::<usize>() <= 8);
    println!(
        "endpoint={} cursor={} trace={} hit={} stream={} vec={} usize={}",
        size_of::<Endpoint>(),
        size_of::<Cursor<'_>>(),
        size_of::<Trace>(),
        size_of::<Hit>(),
        size_of::<Stream>(),
        size_of::<Vec<usize>>(),
        size_of::<usize>()
    );
}

#[test]
fn retired_chains_cross_pages_and_can_alias_an_earlier_suffix() {
    let mut rows = (0..530).map(|x| [x, P, (x + 1) % 530]).collect::<Vec<_>>();
    rows.extend((0..530).map(|x| [x, P + 1, x]));
    rows.sort_unstable();
    let db = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
    let left = [(0, 2), (1, 1), (2, 5), (50, 1), (300, 11), (399, 1)];
    let right = [(3, 4), (260, 3), (261, 2), (310, 7), (450, 5), (500, 2)];
    for policy in [Policy::Forward, Policy::Reverse] {
        let serial = policy.serial().unwrap();
        let mut w = Work::default();
        let expected = policy
            .plan(true)
            .product(&db, P, &left, &right, LIMIT, &mut w)
            .unwrap();
        let go = |limit| serial.product(&db, P, &left, &right, limit, &mut Work::default());
        let actual = go(LIMIT).unwrap();
        assert_eq!(spell(&expected), spell(&actual));
        let bill = actual.stats().retired.as_ref().unwrap();
        assert!(bill.longest > 256 && bill.cleared > 0 && bill.links > 0);
        assert!(bill.links < actual.witnesses().map(|x| x.edges() as u64 - 1).sum());
        let n = actual.stats().reserved;
        assert_eq!(go(n).unwrap().count(), actual.count());
        assert!(matches!(go(n - 1), Err(Failure::Budget { .. })));
    }
    assert!(Policy::Credit.serial().is_none());
    assert!(Policy::Paired.serial().is_none());
    checked(db, &rows, &left, &right);
}

#[test]
fn retiring_a_single_complete_cycle_costs_an_extra_trace() {
    let n = 1025u64;
    let rows = (0..n).map(|i| [i, P, (i + 1) % n]).collect::<Vec<_>>();
    let db = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
    let bag = [(0, 3), (0, 2)];
    for policy in [Policy::Forward, Policy::Reverse] {
        let run = |plan: Plan| {
            plan.product(&db, P, &bag, &bag, LIMIT, &mut Work::default())
                .unwrap()
        };
        let before = run(policy.plan(true));
        let after = run(policy.serial().unwrap());
        assert_eq!(spell(&before), spell(&after));
        assert_eq!(after.count(), 25);
        let bill = after.stats().retired.as_ref().unwrap();
        assert_eq!(
            (bill.longest, bill.links, bill.roots),
            (n as usize, n - 1, 1)
        );
        assert!(before.stats().reserved < after.stats().reserved);
        println!(
            "cycle policy={policy:?} heads={} before={} after={}",
            db.heads(),
            before.stats().reserved,
            after.stats().reserved
        );
    }
}

#[test]
fn direct_hits_retire_without_a_trace_and_unsupported_dual_is_refused() {
    let rows = [[0, P, 1], [0, P, 2], [3, P, 1], [3, P, 2]];
    let db = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
    for policy in [Policy::Forward, Policy::Reverse] {
        let plan = policy.serial().unwrap();
        let p = plan
            .product(
                &db,
                P,
                &[(0, 2), (3, 1)],
                &[(1, 4), (2, 5)],
                LIMIT,
                &mut Work::default(),
            )
            .unwrap();
        let b = p.stats().retired.as_ref().unwrap();
        assert_eq!((b.links, b.roots, b.probes), (0, 0, 1));
        assert_eq!(p.count(), 27);
        assert_eq!(spell(&p).len(), 4);
        let m = u64::MAX;
        assert!(matches!(
            plan.product(
                &db,
                P,
                &[(0, m), (0, m)],
                &[(1, m)],
                LIMIT,
                &mut Work::default()
            ),
            Err(Failure::Overflow)
        ));
    }
    for duel in [
        Policy::Paired,
        Policy::Credit,
        Policy::Sliced,
        Policy::Funded,
    ] {
        assert!(duel.serial().is_none());
    }
}

mod lifetimes;
