use super::{oracle, OrderedRequest, Traversal, Work, MAX, ORDERS};
use crate::{
    adaptive::{
        query::fixture::{leaf, prescribed},
        Natural, Relation, Synthesis,
    },
    contract::Index,
};

fn certify(edges: &[[u64; 2]], major: usize, marked: bool) {
    let physical = prescribed(edges, major, marked, true);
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
                    certify(&edges, major, true);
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
                certify(&rows, major, marked);
            }
        }
    }
    let rows: Vec<_> = (0..128).flat_map(|i| [[i, MAX], [i, 0]]).collect();
    for marked in [false, true] {
        certify(&rows, 0, marked);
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
        let image = prescribed(&edges, 0, true, cyclic);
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
