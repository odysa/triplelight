//! Compare compiler decisions with an independent search over bond masks.
use super::super::word::pack;
use super::{encode, Construction, Policy};

fn reference(rows: &[[u64; 3]]) -> (u64, u64, u64) {
    let mut bonds = vec![];
    for (i, x) in rows.iter().enumerate() {
        for (j, y) in rows.iter().enumerate() {
            for axis in 0..3 {
                let matches = |z: &[u64; 3]| (0..3).all(|k| k == axis || x[k] == z[k]);
                if x[axis] < y[axis]
                    && matches(y)
                    && !rows
                        .iter()
                        .any(|z| matches(z) && x[axis] < z[axis] && z[axis] < y[axis])
                {
                    bonds.push((i, j, axis));
                }
            }
        }
    }
    let mut best = [0; 4];
    'mask: for keep in 0..1u32 << bonds.len() {
        let mut used = 0u8;
        let mut roles = [None; 9];
        let mut price = 0;
        for (i, &(x, y, axis)) in bonds.iter().enumerate() {
            if keep & (1 << i) == 0 {
                continue;
            }
            used |= 1 << axis;
            price += [3, 5, 3][axis];
            for p in [x, y] {
                if roles[p].replace(axis).is_some_and(|a| a != axis) {
                    continue 'mask;
                }
            }
        }
        for v in &mut best[used.count_ones() as usize..] {
            *v = price.max(*v);
        }
    }
    (best[1], best[2], best[3])
}

#[test]
fn byte_optimum_for_pairs_and_guarantee_for_three_axes() {
    for [a, b, c] in [[2, 2, 2], [3, 3, 1]] {
        let cells: Vec<_> = (0..a * b * c)
            .map(|i| [31 * (i % a), 7 * (i / a % b), 101 * (i / a / b)])
            .collect();
        for mask in 1..1u32 << cells.len() {
            let rows: Vec<_> = cells
                .iter()
                .enumerate()
                .filter_map(|(i, &r)| (mask & (1 << i) != 0).then_some(r))
                .collect();
            let (one, two, opt) = reference(&rows);
            let mut sorted: Vec<_> = rows.into_iter().map(pack).collect();
            sorted.sort_unstable();
            for policy in [Policy::Universal, Policy::Scheduled] {
                let mut trace = Construction::default();
                let mut image = Vec::new();
                encode(&sorted, policy, &mut image, &mut trace);
                let [single, pair, achieved] = trace.savings;
                assert_eq!((single, pair), (one, two));
                assert!(one <= achieved && achieved <= opt);
                if policy == Policy::Scheduled {
                    assert!(achieved >= two && 3 * achieved >= 2 * opt);
                }
            }
        }
    }
}
