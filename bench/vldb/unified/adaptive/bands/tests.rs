use super::{choice, Bands, Policy, Work};
use crate::adaptive::Strategy;
use std::collections::BTreeSet;

fn edges(dims: [usize; 2]) -> Vec<[u32; 2]> {
    let mut out = Vec::new();
    for i in 0..dims[0] {
        for j in 0..dims[1] {
            if j < 2 || i % 127 == 0 || (i * 17 + j * 31) % 61 == 0 {
                out.push([i as u32, j as u32]);
            }
        }
    }
    out
}

#[test]
fn exact_physical_price_all_widths_and_cross_chunk_borrow() {
    let dims = [1047, 117];
    let input = edges(dims);
    let options = Policy {
        strategy: Strategy::Bands,
        ..Policy::default()
    };
    let mut smallest = usize::MAX;
    for bits in 0..=choice::MAX_BITS {
        let policy = Policy {
            band_bits: Some(bits as u8),
            ..options
        };
        let grid = Bands::build(dims, input.clone(), policy, |_, _| 0);
        let distinct: BTreeSet<_> = input.iter().map(|&[i, j]| [i >> bits, j]).collect();
        let stored = grid.encoded_bytes();
        assert_eq!(
            stored,
            choice::price(bits, dims, input.len(), distinct.len(), false)
        );
        smallest = smallest.min(stored);
        for side in 0..2 {
            let n = dims[1 - side];
            let mut neighbors = vec![vec![]; dims[side]];
            for edge in &input {
                neighbors[edge[side] as usize].push(edge[1 - side] as usize);
            }
            let mut work = Work::default();
            for (i, values) in neighbors.iter().enumerate() {
                for range in [0..n, 1..2, 63..n, 65..72, n..n] {
                    let mut stripe = grid.stripe(side, i, range.clone(), &mut work);
                    let actual: Vec<_> = std::iter::from_fn(|| stripe.next(&mut work)).collect();
                    let expected: Vec<_> = values
                        .iter()
                        .copied()
                        .filter(|x| range.contains(x))
                        .collect();
                    assert_eq!(
                        actual, expected,
                        "width {bits}, origin {i}, limits {range:?}"
                    );
                }
                if side != 0 {
                    continue;
                }
                let group = (i >> bits) << bits;
                let last = (group + (1 << bits)).min(neighbors.len()) - 1;
                for j in [i, group, last, neighbors.len() - 1] {
                    let a = grid.stripe(side, i, 0..n, &mut work);
                    let b = grid.stripe(side, j, 0..n, &mut work);
                    let mut count_work = Work::default();
                    let count = a.together(&b, &mut count_work, None);
                    if (j >> bits) != (i >> bits) {
                        assert_eq!(count, None);
                        continue;
                    }
                    let expected: Vec<_> = values
                        .iter()
                        .copied()
                        .filter(|x| neighbors[j].contains(x))
                        .collect();
                    assert_eq!(count, Some(expected.len() as u64));
                    assert_eq!(
                        (count_work.decoded, count_work.buffered, count_work.sorted),
                        (0, 0, 0)
                    );
                    let mut actual = Vec::new();
                    assert_eq!(
                        a.together(
                            &b,
                            &mut work,
                            Some(&mut |rank, _| {
                                actual.push(rank);
                                true
                            })
                        ),
                        count
                    );
                    assert_eq!(actual, expected);
                    let mut seen = 0;
                    a.together(
                        &b,
                        &mut work,
                        Some(&mut |rank, _| {
                            assert_eq!(Some(&rank), expected.first());
                            seen += 1;
                            false
                        }),
                    );
                    assert_eq!(seen, usize::from(!expected.is_empty()));
                }
            }
        }
    }
    let selected = Bands::build(dims, input, options, |_, _| 0);
    assert_eq!(selected.encoded_bytes(), smallest);
}

#[test]
fn skipped_chunks_preserve_a_borrow_only_when_the_target_continues() {
    let mut input = Vec::new();
    for i in 0..1024u32 {
        for j in 0..4 {
            if (i, j) != (0, 2) && (i, j) != (1023, 1) {
                input.push([i, j]);
            }
        }
    }
    let mut traffic = Vec::new();
    for strategy in [Strategy::Anchors, Strategy::Pruned] {
        let policy = Policy {
            strategy,
            band_bits: Some(10),
            ..Policy::default()
        };
        let grid = Bands::build([1024, 4], input.clone(), policy, |_, row| {
            if row == 0 || row == 1023 {
                u16::MAX
            } else {
                0
            }
        });
        let mut work = Work::default();
        let first = grid.stripe(0, 0, 0..4, &mut work);
        let last = grid.stripe(0, 1023, 0..4, &mut work);
        let mut seen = Vec::new();
        let count = first.together(
            &last,
            &mut work,
            Some(&mut |j, _| {
                seen.push(j);
                true
            }),
        );
        assert_eq!(seen, [0, 3]);
        assert_eq!(count, Some(2));
        assert_eq!(last.together(&first, &mut work, None), Some(2));
        traffic.push((grid.encoded_bytes(), work.read_bytes));
        for (row, target) in [(0, vec![1, 3]), (1023, vec![2, 3])] {
            let mut stripe = grid.stripe(0, row, 1..4, &mut work);
            let values: Vec<_> = std::iter::from_fn(|| stripe.next(&mut work)).collect();
            assert_eq!(values, target);
        }
    }
    assert_eq!(traffic[1].0, traffic[0].0 + 4 + 2 * 16 + 2 * 8);
    assert!(traffic[1].1 < traffic[0].1);
}

#[test]
fn arbitrary_rectangles_and_word_coalescing_match_explicit_edges() {
    let dims = [2057, 131];
    let input = edges(dims);
    let mut seed = 31u64;
    let mut random = || {
        seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
        seed >> 32
    };
    for bits in 0..=choice::MAX_BITS {
        for strategy in [Strategy::Bands, Strategy::Anchors] {
            let policy = Policy {
                strategy,
                band_bits: Some(bits as u8),
                ..Policy::default()
            };
            let grid = Bands::build(dims, input.clone(), policy, |_, _| 0);
            for trial in 0..32 {
                let x = (0..dims[0] as u32)
                    .filter(|_| trial == 0 || random() % 103 < trial * 3)
                    .collect::<Vec<_>>();
                let y = (0..dims[1] as u32)
                    .filter(|_| trial % 8 == 0 || random() % 97 < trial * 3)
                    .collect::<Vec<_>>();
                let expected = input
                    .iter()
                    .filter(|[i, j]| x.binary_search(i).is_ok() && y.binary_search(j).is_ok())
                    .count();
                let mut w = Work::default();
                let got = grid.rectangle(&x, &y, dims[0], &mut w);
                assert_eq!(got, expected as u64, "{bits} {strategy:?} {trial}");
                assert_eq!(w.decoded + w.sorted, 0);
            }
        }
    }
}

#[test]
fn a_full_rectangle_needs_only_the_band_limits() {
    let dims = [1024, 17];
    let input = edges(dims);
    let rows: Vec<_> = (0..dims[0] as u32).collect();
    let targets: Vec<_> = (0..dims[1] as u32).collect();
    let policy = Policy {
        strategy: Strategy::Anchors,
        band_bits: Some(10),
        ..Policy::default()
    };
    let bands = Bands::build(dims, input.clone(), policy, |_, _| 0);
    let mut work = Work::default();
    assert_eq!(
        bands.rectangle(&rows, &targets, dims[0], &mut work),
        input.len() as u64
    );
    assert!(work.read_bytes <= 21);
}
