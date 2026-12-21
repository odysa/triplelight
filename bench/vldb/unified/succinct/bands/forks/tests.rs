use super::super::super::{
    tests::{check_intersections, check_lookups, sorted},
    Orientation, Relation, Shape,
};
use super::*;
use crate::contract::{Index, Triple, ORDERS};

fn image(data: &[Triple], axis: Orientation, forest: Option<&str>) -> Vec<u8> {
    let index = Relation::residual::<u32>(
        data,
        None,
        vec![],
        None,
        "off",
        None,
        Shape { axis, forest },
    );
    let mut bytes = Vec::new();
    index.write(&mut bytes).unwrap();
    let size = index.size();
    assert_eq!(
        size.payload + size.navigation + size.framing,
        bytes.len() as u64
    );
    assert_eq!(size.replicas, 0);
    assert_eq!(Relation::open(&bytes).unwrap().size(), size);
    bytes
}

#[test]
fn every_depth_has_the_same_ordered_set_semantics() {
    let mut rows = vec![];
    for s in 0..37u64 {
        for p in 0..3 {
            if (s + 2 * p) % 5 == 0 {
                continue;
            }
            for a in 0..1 + (s + p) % 9 {
                let x = if s == 36 { u64::MAX } else { s };
                let o = if a == 8 {
                    u64::MAX
                } else {
                    (s * a + 5 * p) % 39
                };
                rows.extend([[x, p, o], [x, p, o]]);
            }
        }
    }
    rows.sort_unstable();
    let qs = [
        [0, 1, 5],
        [3, 1, 8],
        [16, 2, 10],
        [22, 0, 0],
        [19, 3, 9],
        [u64::MAX, 1, u64::MAX],
    ];
    for policy in (1..=6).map(Orientation::BranchDepth).chain([
        Orientation::Binary,
        Orientation::BranchPrice,
        Orientation::Ternary(None),
        Orientation::Ternary(Some(3)),
        Orientation::Ternary(Some(6)),
    ]) {
        let bytes = image(&rows, policy, Some("cover"));
        let rel = Relation::open(&bytes).unwrap().with_alignment("direct");
        for order in ORDERS {
            let oracle = sorted(&rows, order);
            for &q in &qs {
                check_lookups(&rel, &oracle, order, q);
            }
        }
        check_intersections(&rel, &rows, &qs);
    }
}

#[test]
fn histogram_price_matches_all_forced_serializations() {
    for (r, o) in [
        (0, 0),
        (1, 1),
        (63, 1),
        (1, 128),
        (17, 31),
        (151, 64),
        (511, 129),
    ] {
        for density in [1u64, 7, 29] {
            let mut data = vec![];
            for i in 0..r {
                for j in 0..o {
                    if i == 0 || j == i % o || (i * 13 + j * 41) % density == 0 {
                        data.push([i, i % 2, j]);
                    }
                }
            }
            let mut best = image(&data, Orientation::Rows, None);
            for depth in 1..=width(o as usize) {
                let bytes = image(&data, Orientation::BranchDepth(depth), None);
                if bytes.len() < best.len() {
                    best = bytes;
                }
            }
            let actual = image(&data, Orientation::BranchPrice, None);
            assert!(best == actual, "failed at size {r}×{o} density 1/{density}");
            let mut nested = image(&data, Orientation::Rows, None);
            for depth in 1..=width(o as usize) {
                let bytes = image(&data, Orientation::Ternary(Some(depth)), None);
                if bytes.len() < nested.len() {
                    nested = bytes;
                }
            }
            let chosen = image(&data, Orientation::Ternary(None), None);
            assert!(nested == chosen && chosen.len() <= actual.len());
        }
    }
}

#[test]
fn all_forks_are_implicit_and_one_missing_cell_stays_missing() {
    let mut data: Vec<_> = (0..64)
        .flat_map(|s| (0..64).map(move |o| [s, 0, o]))
        .collect();
    let bytes = image(&data, Orientation::BranchPrice, None);
    assert_eq!(&bytes[..8], b"TLSUCC13");
    assert!(bytes.len() * 8 < data.len());
    let rel = Relation::open(&bytes).unwrap();
    let tree = rel.bands.tree().unwrap();
    assert!(tree.levels.iter().all(|l| matches!(l, Level::Both(_))));
    let w = &mut Work::default();
    let p = ([0, 1, 2], [3, 0]);
    let q = ([0, 1, 2], [31, 0]);
    assert_eq!(rel.intersect_count(p, q, w), 64);
    data.retain(|t| *t != [31, 0, 61]);
    for axis in [Orientation::Branch, Orientation::BranchPrice] {
        let rel = Relation::open(&image(&data, axis, None)).unwrap();
        assert_eq!(rel.intersect_count(p, q, w), 63);
        assert_eq!(rel.count([0, 1, 2], &[31, 0, 61], w), 0);
        assert_eq!(rel.count([0, 1, 2], &[31, 0], w), 63);
    }
    for i in 0..bytes.len() {
        assert!(Relation::open(&bytes[..i]).is_err());
    }
}

#[test]
fn global_row_cut_and_inverse_across_duplicate_runs() {
    let rows: Vec<_> = (0..1103usize)
        .map(|i| {
            (0..79)
                .filter(|&o| (i * 23 + o * 19) % 41 <= i % 15 || o == i % 79)
                .collect::<Vec<_>>()
        })
        .collect();
    let mut live = Vec::new();
    let mut positions = Vec::new();
    for row in &rows {
        positions.push(live.len());
        live.extend_from_slice(row);
    }
    for depth in [1, 3, 7] {
        let b = Bands::forks(
            live.clone(),
            positions.clone(),
            79,
            Orientation::BranchDepth(depth),
        );
        let w = &mut Work::default();
        for o in 0..79 {
            let span = b.map(0..rows.len(), o, w);
            let mut at = span.start;
            for (i, row) in rows.iter().enumerate() {
                if i % 17 == 0 {
                    assert_eq!(b.boundary(i, o, w), at);
                }
                if row.contains(&o) {
                    assert_eq!(b.owner(at, w), i);
                    at += 1;
                }
            }
            assert_eq!(at, span.end);
        }
    }
}
