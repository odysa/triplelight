use super::{oracle, OrderedRequest, Traversal, Work, MAX, ORDERS};
use crate::{
    adaptive::{
        packed::Layout,
        query::fixture::{leaf, prescribed},
        Natural, Relation, Synthesis,
    },
    contract::Index,
};

fn certify(edges: &[[u64; 2]], major: usize, marked: bool, layout: Layout) {
    let physical = prescribed(edges, major, marked, layout);
    let sorted = leaf(&[(17, edges, Some((major, marked)))]);
    assert_eq!(physical.len(), sorted.len());
    let mut charge = Synthesis::default();
    let loaded = Relation::restore(&physical, &mut Work::default(), &mut charge).unwrap();
    assert!(charge.reorder_slots > 0);
    assert_eq!(
        charge.reorder_reads,
        edges.len() as u64 * (1 + u64::from(marked)) + charge.reorder_slots
    );
    let mut fresh = Vec::new();
    loaded.write(&mut fresh).unwrap();
    assert_eq!(physical, fresh);
    let degrees = |bytes: &[u8]| {
        Relation::natural_degrees(
            bytes,
            [Some((17, false)), Some((17, true))],
            &mut Work::default(),
            &mut Natural::default(),
        )
        .unwrap()
    };
    assert_eq!(degrees(&physical), degrees(&sorted));
    let rows: Vec<_> = edges.iter().map(|&[s, o]| [s, 17, o]).collect();
    let mut order: Vec<_> = (0..rows.len()).collect();
    order.sort_unstable_by_key(|&i| (edges[i][major], edges[i][1 - major]));
    let native = 1 + order.windows(2).filter(|w| w[0] + 1 != w[1]).count();
    let reverse = 1 + edges
        .windows(2)
        .filter(|w| w[0][1 - major] > w[1][1 - major])
        .count();
    for permutation in ORDERS {
        let q = OrderedRequest::new(permutation, &[], 0, None, None).unwrap();
        let t = oracle(&physical, &rows, &q, usize::MAX);
        let leading = permutation.into_iter().find(|&x| x != 1).unwrap();
        assert_eq!(t.runs, reverse as u64);
        assert_eq!(
            t.intervals,
            if leading == 2 * major {
                native
            } else {
                reverse
            } as u64
        );
        let pivot = permutation.map(|j| rows[rows.len() / 2][j]);
        for (prefix, lo, after, limit) in [
            (&pivot[..2], 0, None, usize::MAX),
            (&pivot[..1], pivot[1], None, 1),
            (&pivot[..0], 0, Some(pivot), usize::MAX),
        ] {
            let query = OrderedRequest::new(permutation, prefix, lo, None, after).unwrap();
            oracle(&physical, &rows, &query, limit);
        }
    }
}

#[test]
fn cyclic_physical_words_with_shared_values_and_both_orientations() {
    let labels = [0, 13, MAX];
    let mut peers = Vec::new();
    for mask in 1..8 {
        let mut list: Vec<_> = (0..3)
            .filter(|i| mask & (1 << i) != 0)
            .map(|i| labels[i])
            .collect();
        for _ in 0..list.len() {
            peers.push(list.clone());
            list.rotate_left(1);
        }
    }
    let mut fixtures = 0;
    for a in &peers {
        for b in &peers {
            for c in &peers {
                let lists = [a, b, c];
                if lists.iter().all(|p| p.is_sorted()) {
                    continue;
                }
                for major in 0..2 {
                    let mut edges = Vec::new();
                    for (i, list) in lists.iter().enumerate() {
                        for &x in list.iter() {
                            edges.push(if major == 0 {
                                [labels[i], x]
                            } else {
                                [x, labels[i]]
                            });
                        }
                    }
                    certify(&edges, major, true, Layout::Cyclic);
                    fixtures += 1;
                }
            }
        }
    }
    assert_eq!(fixtures, 2770);
}

#[test]
fn both_marker_forms_all_physical_widths_and_terminal_slot() {
    for width in 1..=64 {
        let last = MAX >> (64 - width);
        for major in 0..2 {
            let rows = if major == 0 {
                [[MAX, last], [MAX, 0]]
            } else {
                [[last, MAX], [0, MAX]]
            };
            for marked in [false, true] {
                certify(&rows, major, marked, Layout::Cyclic);
            }
        }
    }
    let rows: Vec<_> = (0..128).flat_map(|i| [[i, MAX], [i, 0]]).collect();
    for marked in [false, true] {
        certify(&rows, 0, marked, Layout::Cyclic);
    }
}

#[test]
fn reject_bad_cuts_before_any_answer() {
    for (list, cyclic) in [
        (vec![1, 0, 3, 2], true), // two descents
        (vec![1, 2, 0, 3], true), // overlapping ranges
        (vec![1, 2, 0, 1], true), // repeated across pieces
        (vec![0, 0, 1], true),    // duplicate
        (vec![0, 1, 2], true),    // missing promised rotation
        (vec![2, 0, 1], false),   // rotation without permission
    ] {
        let mut edges = vec![[0, MAX]];
        edges.extend(list.into_iter().map(|x| [1, x]));
        let image = prescribed(
            &edges,
            0,
            true,
            if cyclic {
                Layout::Cyclic
            } else {
                Layout::Ascending
            },
        );
        assert!(Relation::open(&image).is_err());
        assert!(Relation::natural_degrees(
            &image,
            [None, Some((17, true))],
            &mut Work::default(),
            &mut Natural::default()
        )
        .is_err());
        let q = OrderedRequest::new(ORDERS[0], &[0], 0, None, None).unwrap();
        assert!(q
            .visit(
                &image,
                &mut Work::default(),
                &mut Traversal::default(),
                &mut |_| panic!("partial output")
            )
            .is_err());
    }
}

fn verify_point_prices(image: &[u8], edges: &[[u64; 2]], major: usize) {
    let rows: Vec<_> = edges.iter().map(|e| [e[0], 17, e[1]]).collect();
    // Price every exact prefix directly, including repeated carriers
    // whose adjacent physical slots are in distinct owner lists.
    for first in 0..2 {
        let mut labels: Vec<_> = edges.iter().map(|e| e[first]).collect();
        labels.sort_unstable();
        labels.dedup();
        let mut total = 0;
        for id in labels {
            let order = [2 * first, 1, 2 * (1 - first)];
            let query = OrderedRequest::new(order, &[id], 0, None, None).unwrap();
            let walk = oracle(image, &rows, &query, usize::MAX);
            let mut selected: Vec<_> = (0..rows.len()).filter(|&i| edges[i][first] == id).collect();
            selected.sort_unstable_by_key(|&i| edges[i][1 - first]);
            let runs = 1 + selected.windows(2).filter(|w| w[0] + 1 != w[1]).count();
            assert_eq!(walk.intervals, runs as u64);
            assert_eq!(walk.prefix_intervals, walk.intervals);
            total += runs;
        }
        if first != major {
            assert_eq!(
                total,
                1 + edges
                    .windows(2)
                    .filter(|w| w[0][first] != w[1][first])
                    .count()
            );
        }
    }
}

#[test]
fn expanded_pieces_survive_cross_owner_coalescing_and_all_exact_prefixes() {
    let mut examined = 0;
    for n in 3..=8 {
        let labels: Vec<_> = (0..n)
            .map(|i| ((i as u128) * u128::from(MAX) / ((n - 1) as u128)) as u64)
            .collect();
        for u in 0..n {
            for v in 0..n {
                if u == v || u == v + 1 || (u == 0 && v + 1 == n) {
                    continue;
                }
                let placed = if u > v {
                    [&labels[u..], &labels[v + 1..u], &labels[..=v]].concat()
                } else {
                    [
                        &labels[u..=u],
                        &labels[v + 1..],
                        &labels[..u],
                        &labels[u + 1..=v],
                    ]
                    .concat()
                };
                for major in 0..2 {
                    for marked in [true, false] {
                        let mut edges = Vec::new();
                        let mut rotated = labels.clone();
                        rotated.rotate_left(1);
                        let head = if marked { &labels[u..=u] } else { &rotated[..] };
                        for (owner, list) in [(0, head), (1, &placed[..]), (MAX, &labels[..])] {
                            for &carrier in list {
                                edges.push(if major == 0 {
                                    [owner, carrier]
                                } else {
                                    [carrier, owner]
                                });
                            }
                        }
                        certify(&edges, major, marked, Layout::Expanded);
                        verify_point_prices(
                            &prescribed(&edges, major, marked, Layout::Expanded),
                            &edges,
                            major,
                        );
                        examined += 1;
                    }
                }
            }
        }
    }
    assert_eq!(examined, 4 * (3..=8).map(|n| n * (n - 2)).sum::<usize>());
}

#[test]
fn reject_expanded_marker_mismatch_before_output() {
    for list in [
        vec![0, 1, 2],
        vec![2, 0, 1],
        vec![1, 3, 2, 0],
        vec![2, 4, 1, 3, 0],
        vec![1, 2, 4, 0, 3],
        vec![4, 2, 1, 0],
        vec![1, 3, 0, 1],
    ] {
        let mut edges = vec![[0, MAX]];
        edges.extend(list.into_iter().map(|x| [1, x]));
        let image = prescribed(&edges, 0, true, Layout::Expanded);
        assert!(Relation::open(&image).is_err());
        assert!(Relation::natural_degrees(
            &image,
            [None, Some((17, true))],
            &mut Work::default(),
            &mut Natural::default()
        )
        .is_err());
        for order in ORDERS {
            let query = OrderedRequest::new(order, &[], 0, None, None).unwrap();
            assert!(query
                .visit(
                    &image,
                    &mut Work::default(),
                    &mut Traversal::default(),
                    &mut |_| panic!("partial answer")
                )
                .is_err());
        }
    }
}

fn linked_certify(edges: &[[u64; 2]], major: usize, marked: bool, layout: Layout) {
    let packed = crate::adaptive::query::fixture::linked(edges, major, marked, layout);
    let plain = prescribed(edges, major, marked, layout);
    let n = edges.len();
    let copies = edges
        .windows(2)
        .filter(|w| w[0][1 - major] == w[1][1 - major])
        .count() as u64;
    let mut charge = Synthesis::default();
    let loaded = Relation::restore(&packed, &mut Work::default(), &mut charge).unwrap();
    assert_eq!(charge.rows - charge.literals, copies);
    assert_eq!(charge.expanded, n as u64);
    let mut exact = Vec::new();
    loaded.write(&mut exact).unwrap();
    assert_eq!(packed, exact);
    for subset in 0..4 {
        let legs = [0, 1].map(|j| (subset & (1 << j) != 0).then_some((17, j == 1)));
        let degrees = |bytes: &[u8]| {
            let mut usage = Natural::default();
            let out =
                Relation::natural_degrees(bytes, legs, &mut Work::default(), &mut usage).unwrap();
            (out, usage)
        };
        let (before, old) = degrees(&plain);
        let (after, new) = degrees(&packed);
        assert_eq!(before, after);
        assert_eq!(
            new.copies,
            if legs[1 - major].is_some() { copies } else { 0 }
        );
        if new.copies != 0 && new.runs > 1 {
            assert!(new.matches < old.matches && new.duels <= old.duels);
        }
    }
    let rows: Vec<_> = edges.iter().map(|&[s, o]| [s, 17, o]).collect();
    for order in ORDERS {
        let q = OrderedRequest::new(order, &[], 0, None, None).unwrap();
        let t = oracle(&packed, &rows, &q, usize::MAX);
        if t.reverse != 0 {
            assert_eq!(t.copies, copies);
        }
        for row in &rows {
            let key = order.map(|i| row[i]);
            for m in 0..=3 {
                let q = OrderedRequest::new(order, &key[..m], 0, None, None).unwrap();
                oracle(&packed, &rows, &q, usize::MAX);
                let mut w = Work::default();
                let expected = rows
                    .iter()
                    .filter(|r| order.map(|k| r[k])[..m] == key[..m])
                    .count();
                assert_eq!(loaded.count(order, &key[..m], &mut w), expected as u64);
            }
            let after = OrderedRequest::new(order, &[], 0, None, Some(key)).unwrap();
            oracle(&packed, &rows, &after, 1);
        }
    }
}

#[test]
fn clipped_merged_and_reconstructed_linked_occurrences() {
    for major in 0..2 {
        let orient = |edges: Vec<[u64; 2]>| {
            edges
                .into_iter()
                .map(|[a, b]| if major == 0 { [a, b] } else { [b, a] })
                .collect::<Vec<_>>()
        };
        linked_certify(
            &orient(vec![
                [0, MAX],
                [1, MAX],
                [2, 0],
                [3, 0],
                [4, 0],
                [5, 7],
                [6, MAX],
                [MAX, MAX],
            ]),
            major,
            false,
            Layout::Ascending,
        );
        linked_certify(
            &orient(vec![[0, MAX], [1, MAX], [1, 0], [1, 7], [MAX, 7]]),
            major,
            true,
            Layout::Cyclic,
        );
        linked_certify(
            &orient(vec![
                [0, 3],
                [1, 3],
                [1, MAX],
                [1, 0],
                [1, 7],
                [2, 7],
                [3, 7],
                [MAX, 0],
            ]),
            major,
            true,
            Layout::Expanded,
        );
    }
}

#[test]
fn reject_noncanonical_run_grammars_before_any_result() {
    use crate::adaptive::image::{Field, Sink};
    let raw = |mask: u8, bits: u64, owners: usize| {
        let mut bytes = vec![];
        let mut sink = Sink::new(Some(&mut bytes)).unwrap();
        sink.u32(1).unwrap();
        sink.put(&5u64.to_le_bytes(), Field::Frame).unwrap();
        sink.put(&17u64.to_le_bytes(), Field::Data).unwrap();
        sink.u32(5).unwrap();
        for (size, tag) in [(owners, 0u8), ((1 << 30) | 5, 129)] {
            sink.put(&0u64.to_le_bytes(), Field::Data).unwrap();
            sink.u32(size).unwrap();
            sink.put(&[tag], Field::Frame).unwrap();
        }
        sink.put(&[mask], Field::Index).unwrap();
        sink.put(&bits.to_le_bytes(), Field::Data).unwrap();
        sink.put(&[12], Field::Frame).unwrap();
        sink.finish().unwrap();
        bytes
    };
    // 00110 has literals 010, with copies at positions 1 and 3.
    Relation::open(&raw(5, 2, 5)).unwrap();
    for data in [
        raw(0, 6, 5),
        raw(0x85, 2, 5),
        raw(5, 6, 5),
        raw(5, 10, 5),
        raw(5, 2, 1),
        raw(15, 0, 5),
    ] {
        assert!(Relation::open(&data).is_err());
        assert!(Relation::natural_degrees(
            &data,
            [Some((17, false)), Some((17, true))],
            &mut Work::default(),
            &mut Natural::default()
        )
        .is_err());
        let req = OrderedRequest::new(ORDERS[0], &[], 0, None, None).unwrap();
        assert!(req
            .visit(
                &data,
                &mut Work::default(),
                &mut Traversal::default(),
                &mut |_| panic!("unverified row")
            )
            .is_err());
    }
}
