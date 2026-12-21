use super::*;

fn brute(pairs: &[[u32; 2]]) -> Option<Offset> {
    let mut objects: Vec<_> = pairs.iter().map(|e| e[1]).collect();
    objects.sort_unstable();
    let n = pairs.len();
    let mut found = Vec::new();
    for reversed in [false, true] {
        for turn in 0..n {
            let mut rows: Vec<_> = pairs
                .iter()
                .enumerate()
                .map(|(i, r)| {
                    let j = if reversed { turn + n - i - 1 } else { turn + i };
                    [r[0], objects[j % n]]
                })
                .collect();
            rows.sort_unstable();
            if rows == pairs {
                found.push(Offset { turn, reversed });
            }
        }
    }
    found
        .into_iter()
        .min_by_key(|c| (c.turn != 0, c.reversed, c.turn))
}

fn test_shape(pairs: &[[u32; 2]], dims: [usize; 2], align: bool) -> Shape {
    let grid = Positions::build(
        pairs,
        dims,
        if align {
            Strategy::Aligned
        } else {
            Strategy::Positions
        },
    );
    roundtrip(pairs, &grid)
}

fn roundtrip(pairs: &[[u32; 2]], grid: &Positions) -> Shape {
    let dims = grid.dims;
    let n = pairs.len();
    let mut bytes = Vec::new();
    let mut out = Sink::new(Some(&mut bytes)).unwrap();
    grid.save(&mut out).unwrap();
    let charge = out.finish().unwrap();
    assert_eq!(charge.framing, 17);
    assert_eq!(charge.payload, grid.data.len() as u64);
    let (mut src, _, _) = Input::new(&bytes).unwrap();
    let tag = src.u8().unwrap();
    let loaded = Positions::open(&mut src, dims, n, tag).unwrap();
    src.finish().unwrap();
    let mut w = Work::default();
    for side in 0..2 {
        let extent = dims[1 - side];
        for id in 0..dims[side] {
            let expected: Vec<_> = pairs
                .iter()
                .filter(|e| e[side] as usize == id)
                .map(|e| e[1 - side] as usize)
                .collect();
            assert_eq!(loaded.degree(side, id, &mut w), expected.len() as u64);
            let mut all = loaded.stripe(side, id, 0..extent, &mut w);
            let hits: Vec<_> = std::iter::from_fn(|| all.next()).collect();
            assert_eq!(hits, expected, "{pairs:?} {:?}", grid.shape);
            let lo = id % (extent + 1);
            let hi = (lo + 29).min(extent);
            let q = loaded.stripe(side, id, lo..hi, &mut w);
            assert_eq!(
                q.count(),
                expected.iter().filter(|&&i| (lo..hi).contains(&i)).count()
            );
        }
    }
    grid.shape
}

#[test]
fn exhaustive_four_by_four_subsets_and_minimal_circular_alignment() {
    for mask in 1..1u32 << 16 {
        let mut pairs: Vec<_> = (0..16)
            .filter(|i| mask & (1u32 << i) != 0)
            .map(|i| [i / 4, i % 4])
            .collect();
        let dims = [0, 1].map(|side| {
            let mut values: Vec<_> = pairs.iter().map(|e| e[side]).collect();
            values.sort_unstable();
            values.dedup();
            for pair in &mut pairs {
                pair[side] = values.binary_search(&pair[side]).unwrap() as u32;
            }
            values.len()
        });
        if !dims.contains(&1) {
            let ends = [0, 1].map(|a| ends(&pairs, a, dims[a]));
            assert_eq!(
                Offset::find(&pairs, &ends),
                brute(&pairs),
                "graph {pairs:?}"
            );
        }
        let base = test_shape(&pairs, dims, false);
        let chosen = test_shape(&pairs, dims, true);
        assert!(chosen.bytes(dims, pairs.len()) <= base.bytes(dims, pairs.len()));
    }
}

#[test]
fn wrapped_couplings_and_arbitrary_nonmonotone_rank_maps() {
    for n in [
        7usize, 8, 9, 63, 64, 65, 127, 128, 129, 191, 192, 193, 255, 256,
    ] {
        for step in [1, n - 1] {
            let pairs: Vec<_> = (0..n)
                .map(|i| [i as u32, ((n / 2 + step * i) % n) as u32])
                .collect();
            assert!(matches!(
                test_shape(&pairs, [n, n], true),
                Shape::Aligned { shifted: true, .. }
            ));
            test_shape(&pairs, [n, n], false);
        }
        let mut entries: Vec<_> = (0..n).map(|v| v as u32).collect();
        for i in 0..n {
            entries.swap(i, (i * i * 19 + n / 3) % n);
        }
        for flipped in [true, false] {
            let mut pairs: Vec<_> = entries
                .iter()
                .enumerate()
                .map(|(i, &v)| {
                    let pair = [i as u32 / 3, v];
                    if flipped {
                        [pair[1], pair[0]]
                    } else {
                        pair
                    }
                })
                .collect();
            pairs.sort_unstable();
            let major = n.div_ceil(3);
            test_shape(&pairs, if flipped { [n, major] } else { [major, n] }, true);
        }
    }
}

#[test]
fn repeated_endpoints_need_a_witness_even_when_the_counts_match() {
    let dims = [128, 128];
    let mut pairs = Vec::new();
    for i in 0..128 {
        pairs.push([i, i]);
        pairs.push([i, (i + 1) % 128]);
    }
    pairs.sort_unstable();
    assert!(matches!(
        test_shape(&pairs, dims, true),
        Shape::Aligned { shifted: true, .. }
    ));
    pairs[0][1] = 65;
    pairs[129][1] = 0;
    pairs.sort_unstable();
    assert!(matches!(
        test_shape(&pairs, dims, true),
        Shape::Planes { .. }
    ));
}

#[test]
fn reject_rechecksummed_invalid_fragments() {
    for (dims, n, tag, data) in [
        ([2, 2], 3usize, 8, vec![]),
        ([2, 3], 4, 9, vec![3]),
        ([2, 2], 3, 11, vec![0b1111]),
        ([2, 2], 3, 11, vec![0b1000_0111]),
        ([2, 3], 4, 12, vec![0, 0]),
        ([2, 2], 3, 14, vec![0, 0]),
        ([2, 2], 4, 16, vec![]),
        ([2, 2], 2, 24, vec![2]),
        ([2, 2], 2, 32, vec![0]),
        ([2, 2], 2, 32, vec![2]),
        ([2, 2], 2, 32, vec![0b101]),
        ([2, 2], 2, 240, vec![241]),
        ([3, 3], 3, 32, vec![3]),
        ([3, 2], 6, 32, vec![1]),
    ] {
        let mut buf = Vec::new();
        let mut sink = Sink::new(Some(&mut buf)).unwrap();
        sink.put(&data, Field::Data).unwrap();
        sink.finish().unwrap();
        let (mut input, _, _) = Input::new(&buf).unwrap();
        assert!(Positions::open(&mut input, dims, n, tag).is_err());
    }
}

mod recovery;
