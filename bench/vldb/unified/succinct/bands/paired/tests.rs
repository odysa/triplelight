use super::super::super::{
    bits::width,
    tests::{check_intersections, check_lookups, sorted},
    Orientation, Relation, Shape,
};
use super::*;
use crate::contract::{Index, Triple, ORDERS};

fn permutations(values: &mut [u16], first: usize, run: &mut impl FnMut(&[u16])) {
    if first == values.len() {
        return run(values);
    }
    for i in first..values.len() {
        values.swap(first, i);
        permutations(values, first + 1, run);
        values.swap(first, i);
    }
}

#[test]
fn every_wire_permutation_up_to_eight_and_word_crossings() {
    let mut expected = vec![];
    let mut tiles = vec![];
    for n in 1..=8u16 {
        permutations(&mut (0..n).collect::<Vec<_>>(), 0, &mut |v| {
            tiles.push(v.to_vec());
        });
    }
    for n in [63, 64, 65, 4097, 32768] {
        tiles.push((0..n).rev().collect());
        tiles.push((0..n).map(|i| if i == 0 { n - 1 } else { i - 1 }).collect());
    }
    let n = tiles.iter().map(Vec::len).sum();
    let mut builder = wires::Builder::new(n);
    for t in &tiles {
        let base = expected.len();
        expected.extend(t.iter().map(|v| base + usize::from(*v)));
        builder.tile(base, t);
    }
    let wires = builder.finish(n);
    let w = &mut Work::default();
    for (i, j) in expected.into_iter().enumerate() {
        assert_eq!(wires.translate(i, false, w), j);
        assert_eq!(wires.translate(j, true, w), i);
    }
}

#[test]
fn edge_block_cuts_preserve_order_in_both_directions() {
    let mut data = Vec::new();
    let mut positions = vec![];
    let sigma = 127;
    for r in 0..111 {
        positions.push(data.len());
        for o in 0..sigma {
            if r == 0 || o == 0 || ((r * 871 + o * 197) % 41) < r % 13 {
                data.push(o);
            }
        }
    }
    let mut order: Vec<_> = (0..data.len()).collect();
    order.sort_by_key(|&i| data[i]);
    let mut target = vec![0; data.len()];
    for (j, &i) in order.iter().enumerate() {
        target[i] = j;
    }
    for d in [1, 2, 4, 6, 10, 15] {
        let bands = Bands::pair(data.clone(), positions.clone(), sigma, d);
        let a = bands.forward_pair().unwrap();
        let b = bands.reverse_pair().unwrap();
        let w = &mut Work::default();
        for (i, &o) in data.iter().enumerate() {
            let r = positions.partition_point(|&s| s <= i) - 1;
            let j = target[i];
            assert_eq!(a.owner(i, w), o);
            assert_eq!(b.owner(j, w), r);
            let x = bands.starts.group(r, w);
            let y = bands.paired.as_ref().unwrap().objects.group(o, w);
            for bound in [
                0,
                1,
                i,
                i + 1,
                j,
                j + 1,
                (i * 17 + 3) % data.len(),
                data.len(),
            ] {
                let left = x.start + target[x.clone()].partition_point(|&v| v < bound);
                let right = y.start + order[y.clone()].partition_point(|&v| v < bound);
                assert_eq!(a.cut(x.clone(), bound, w), left);
                assert_eq!(b.cut(y.clone(), bound, w), right);
            }
        }
    }
}

fn build(rows: &[Triple], d: usize, forest: Option<&str>) -> Vec<u8> {
    let index = Relation::residual::<u32>(
        rows,
        None,
        vec![],
        None,
        "off",
        None,
        Shape {
            forest,
            axis: Orientation::Paired(Some(d)),
        },
    );
    let mut bytes = vec![];
    index.write(&mut bytes).unwrap();
    let size = index.size();
    let n = index.bands.edges();
    assert_eq!(&bytes[..8], b"TLSUCC12");
    assert_eq!(
        size.replicas as u128,
        Bits::stream_bytes(n) * width(n.div_ceil(1 << d)) as u128
    );
    assert_eq!(
        size.payload + size.navigation + size.replicas + size.framing,
        bytes.len() as u64
    );
    assert_eq!(Relation::open(&bytes).unwrap().size(), size);
    bytes
}

#[test]
fn paired_support_crosses_endpoints_blocks_and_predicates() {
    let mut rows = vec![];
    for s in 0..53u64 {
        for p in 0..4 {
            if (s + p) % 5 == 1 {
                continue;
            }
            for a in 0..(2 * s + p) % 8 + 1 {
                let o = if a == 7 { u64::MAX } else { (a * s + p) % 71 };
                let id = if s == 52 { u64::MAX } else { s };
                rows.extend([[id, p, o], [id, p, o]]);
            }
        }
    }
    rows.sort_unstable();
    let queries = [
        [0, 0, 0],
        [23, 1, 31],
        [30, 0, 0],
        [20, 1, 17],
        [100, 2, 0],
        [u64::MAX, 3, u64::MAX],
    ];
    for (d, forest) in [
        (1, None),
        (2, Some("positive")),
        (5, Some("cover")),
        (15, None),
    ] {
        let bytes = build(&rows, d, forest);
        for mode in ["off", "direct"] {
            let index = Relation::open(&bytes).unwrap().with_alignment(mode);
            for order in ORDERS {
                let oracle = sorted(&rows, order);
                for &q in &queries {
                    check_lookups(&index, &oracle, order, q);
                }
            }
            check_intersections(&index, &rows, &queries);
        }
    }
}

#[test]
fn incomplete_pair_and_corrupted_wire_are_rejected() {
    let mut data = build(
        &[[0, 0, 2], [0, 1, 0], [1, 0, 1], [1, 1, 0], [1, 1, 2]],
        3,
        None,
    );
    for i in 0..data.len() {
        assert!(Relation::open(&data[..i]).is_err());
    }
    let end = data.len();
    data[end - 9] ^= 1;
    assert!(Relation::open(&data).is_err());
}
