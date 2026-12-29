use super::super::compact;
use super::*;
use crate::expr::sort::iri_rank::tests::{Dict, id, node};

// Either arm can be the propagation source, independently of key order.
#[test]
fn direction_and_lexical_variants_match_row_sort() {
    let dict = Dict::new(
        (0..17)
            .map(|i| node(&format!("urn:tag-{}", i * 7 % 17)))
            .collect(),
    );
    for flip in [false, true] {
        for swap in [false, true] {
            for desc in 0..16 {
                let fields = if swap { [0, 2, 1, 3] } else { [0, 1, 2, 3] };
                let keys = fields.map(|c| (c, desc & (1 << c) != 0));
                let projection = [2, 0, 3, 1];
                let mut grouped = MaskBuilder::default();
                let mut all = Vec::new();
                for (i, j) in [(0, 5), (0, 1), (2, 5), (4, 2), (2, 6), (1, 2), (3, 0)] {
                    let a = vec![vec![id(4), id(7 + i), UNBOUND, id(6)]; i + 1];
                    let b = vec![vec![id(4), UNBOUND, id(j), UNBOUND]; 2];
                    let mut u = (i, a.as_slice());
                    let mut v = (j, b.as_slice());
                    if flip {
                        std::mem::swap(&mut u, &mut v);
                    }
                    grouped.hit(1, u, v, &keys, &|| {}).unwrap();
                    all.extend(std::iter::repeat_n(
                        vec![id(4), id(7 + i), id(j), id(6)],
                        a.len() * b.len(),
                    ));
                }
                let expected = compact(&dict, &all, &keys, &projection, || {}).unwrap();
                let (n, ids) = grouped.finish(&dict, &keys, &projection, &|| {}).unwrap();
                assert_eq!(n, all.len());
                assert_eq!(ids, expected);
            }
        }
    }
}

#[test]
fn exact_mask_boundary_and_repeated_rows() {
    let dict = Dict::new(
        (0..135)
            .map(|i| node(&format!("urn:tag-{}", i * 7 % 137)))
            .collect(),
    );
    let keys = [(0, false), (1, true)];
    for flip in [false, true] {
        for count in [127, 128, 129] {
            let mut grouped = MaskBuilder::default();
            let mut all = Vec::new();
            for i in 0..2 {
                let a = [vec![id(i), UNBOUND]];
                let b: Vec<_> = (0..count).map(|j| vec![UNBOUND, id(j + 2)]).collect();
                let mut u = (i, a.as_slice());
                let mut v = (0, b.as_slice());
                if flip {
                    std::mem::swap(&mut u, &mut v);
                }
                grouped.hit(1, u, v, &keys, &|| {}).unwrap();
                all.extend((0..count).map(|j| vec![id(i), id(j + 2)]));
            }
            let output = grouped.finish(&dict, &keys, &[1, 0], &|| {});
            if count < 129 {
                assert_eq!(
                    output.unwrap().1,
                    compact(&dict, &all, &keys, &[1, 0], || {}).unwrap()
                );
            } else {
                assert!(output.is_none());
            }
        }
    }
}

#[test]
fn ties_and_shape_changes_decline_before_publication() {
    let dict = Dict::new(
        ["urn:a", "urn:b", "urn:b", "urn:c", "urn:d", "urn:f"]
            .map(node)
            .into(),
    );
    // A tie on the prefix must select exactly one key and one mask.
    for (a, b) in [
        ([1, 2, 5], [3, 4, 0]),
        ([3, 4, 0], [1, 2, 5]),
        ([1, 1, 5], [3, 4, 0]),
    ] {
        let keys = [(0, false), (1, false)];
        let mut grouped = MaskBuilder::default();
        for i in 0..3 {
            let u = [vec![id(a[i]), UNBOUND]];
            let v = [vec![UNBOUND, id(b[i])]];
            grouped.hit(1, (i, &u), (i, &v), &keys, &|| {}).unwrap();
        }
        assert!(grouped.finish(&dict, &keys, &[1, 0], &|| {}).is_none());
    }
    let keys = [(0, false)];
    let a = [vec![id(1)]];
    let b = [vec![UNBOUND]];
    for (part, i, j) in [(2, 1, 0), (1, 0, 0), (1, 128, 0)] {
        let mut plan = MaskBuilder::default();
        plan.hit(1, (0, &a), (0, &b), &keys, &|| {}).unwrap();
        assert!(plan.hit(part, (i, &a), (j, &b), &keys, &|| {}).is_none());
    }
}

#[test]
fn constant_prefix_opens_the_other_direction() {
    let dict = Dict::new(["urn:b", "urn:d", "urn:c"].map(node).into());
    let keys = [(0, false), (1, false)];
    let mut grouped = MaskBuilder::default();
    for i in 0..2 {
        let u = [vec![id(0), UNBOUND]];
        let v = [vec![UNBOUND, id(i + 1)]];
        grouped.hit(1, (i, &u), (i, &v), &keys, &|| {}).unwrap();
    }
    assert_eq!(
        grouped.finish(&dict, &keys, &[1, 0], &|| {}).unwrap(),
        (2, vec![id(2), id(0), id(1), id(0)])
    );
}

#[test]
fn reordered_aliases_decline_while_stable_projection_keeps_ids() {
    let dict = Dict::new(vec![node("urn:x"), node("urn:x"), node("urn:y")]);
    let left = [vec![id(0), UNBOUND], vec![id(1), UNBOUND]];
    let right = [vec![UNBOUND, id(2)]];
    let keys = [(0, false), (1, true)];
    let mut packed = Builder::default();
    let mut masks = MaskBuilder::default();
    packed
        .hit(1, (0, &left), (0, &right), &keys, &|| {})
        .unwrap();
    masks
        .hit(1, (0, &left), (0, &right), &keys, &|| {})
        .unwrap();
    assert!(packed.finish(&dict, &keys, &[0, 1], &|| {}).is_none());
    assert!(masks.finish(&dict, &keys, &[0, 1], &|| {}).is_none());
    let rows = [vec![id(1), id(2)], vec![id(0), id(2)]];
    assert_eq!(
        compact(&dict, &rows, &keys, &[0, 1], || {}),
        Some(vec![id(1), id(2), id(0), id(2)])
    );
}
