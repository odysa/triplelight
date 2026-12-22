use super::super::{ends, repair};
use super::*;

fn verify(grid: &Positions, pairs: &[[u32; 2]], input: &[Vec<u64>; 2]) -> [FactorCost; 3] {
    assert!(grid.valid());
    let mut expected = grid.dims.map(|d| vec![0u64; d]);
    for &[x, y] in pairs {
        expected[0][x as usize] |= input[1][y as usize];
        expected[1][y as usize] |= input[0][x as usize];
    }
    let results = [Partition::Classes, Partition::Lanes, Partition::Cover].map(|plan| {
        let mut w = Work::default();
        let mut c = FactorCost::default();
        let output = grid.project(input.each_ref().map(Vec::as_slice), plan, 0, &mut c, &mut w);
        assert_eq!(output, expected, "{:?} {plan:?}", grid.shape);
        assert_eq!(c.rows.iter().sum::<u64>(), pairs.len() as u64);
        assert_eq!(c.reads, w.read_bytes);
        assert_eq!(w.decoded, 0);
        assert_eq!(
            c.active,
            input.iter().flatten().filter(|&&x| x != 0).count() as u64
        );
        c
    });
    let [classes, lanes, cover] = &results;
    assert_eq!(classes.deposits, classes.active);
    assert!(classes.deposits <= cover.deposits && cover.deposits <= lanes.deposits);
    assert!(cover.tests <= classes.tests.min(lanes.tests));
    results
}

fn check(pairs: &[[u32; 2]], dims: [usize; 2], shape: Shape, turn: usize) {
    let ends = [0, 1].map(|a| ends(pairs, a, dims[a]));
    let grid = Positions::assemble(pairs, dims, ends, shape, turn);
    // All 64 lanes, missing requests, repeated masks, and differing directions.
    let masks = std::array::from_fn(|side| {
        (0..dims[side])
            .map(|i| {
                let value = [0u64, 1, 2, 3, 20, 24, u64::MAX, 1 << 63][(i + side * 3) % 8];
                value.rotate_left(((i / 8) % 64) as u32)
            })
            .collect()
    });
    verify(&grid, pairs, &masks);
    let singles = std::array::from_fn(|side| (0..dims[side]).map(|i| 1u64 << (i % 64)).collect());
    verify(&grid, pairs, &singles);
}

#[test]
fn every_small_fragment_works_in_either_plane_orientation() {
    for bits in 1..512 {
        let mut pairs: Vec<_> = (0..9)
            .filter(|i| bits & (1 << i) != 0)
            .map(|i| [i / 3, i % 3])
            .collect();
        let dims = [0, 1].map(|a| {
            let mut used: Vec<_> = pairs.iter().map(|e| e[a]).collect();
            used.sort_unstable();
            used.dedup();
            for edge in &mut pairs {
                edge[a] = used.binary_search(&edge[a]).unwrap() as u32;
            }
            used.len()
        });
        check(&pairs, dims, Shape::Dense, 0);
        for major in [0, 1] {
            check(
                &pairs,
                dims,
                Shape::Planes {
                    major,
                    marked: true,
                },
                0,
            );
        }
    }
}

#[test]
fn unaligned_rows_and_maximal_slots_with_repairs() {
    for n in [
        1usize, 7, 8, 9, 63, 64, 65, 127, 128, 129, 191, 192, 193, 255, 256,
    ] {
        let pairs: Vec<_> = (0..n)
            .map(|x| [x as u32, ((n / 2 + n - x - 1) % n) as u32])
            .collect();
        check(&pairs, [n, n], Shape::Dense, 0);
        for major in [0, 1] {
            check(
                &pairs,
                [n, n],
                Shape::Planes {
                    major,
                    marked: false,
                },
                0,
            );
        }
        if n == 1 {
            continue;
        }
        let mut positions = pairs;
        for i in 0..n / 7 {
            let j = n - i - 1;
            let saved = positions[i][1];
            positions[i][1] = positions[j][1];
            positions[j][1] = saved;
        }
        let bounds = [0, 1].map(|a| ends(&positions, a, n));
        for reversed in [false, true] {
            let turn = n / 2;
            let moved = repair::scores(&bounds, &positions, reversed)[turn];
            check(
                &positions,
                [n, n],
                Shape::Aligned {
                    reversed,
                    shifted: true,
                    marks: 3,
                    moved,
                },
                turn,
            );
        }
    }
    let dense: Vec<_> = (0..256).map(|i| [i / 16, i % 16]).collect();
    check(&dense, [16, 16], Shape::Product, 0);
    for major in [0, 1] {
        let pairs: Vec<_> = dense
            .iter()
            .copied()
            .filter(|e| (3..249).contains(&(16 * e[major] + e[1 - major])))
            .collect();
        check(&pairs, [16, 16], Shape::Interval(major), 3);
    }
}

#[test]
fn mixed_uses_fewer_terms_with_three_repeated_classes_and_inactive_side() {
    let pairs: Vec<_> = (0..40).map(|i| [i / 5, i % 5]).collect();
    let bounds = [0, 1].map(|a| ends(&pairs, a, [8, 5][a]));
    let grid = Positions::assemble(&pairs, [8, 5], bounds, Shape::Product, 0);
    let [classes, lanes, cover] =
        verify(&grid, &pairs, &[vec![1, 2, 3, 20, 24, 1, 2, 3], vec![0; 5]]);
    assert_eq!([classes.tests, lanes.tests, cover.tests], [25, 25, 20]);
    assert_eq!(
        [classes.deposits, lanes.deposits, cover.deposits],
        [8, 12, 10]
    );
    assert_eq!((cover.hybrid, cover.strict, cover.frozen), (1, 1, 2));
}
