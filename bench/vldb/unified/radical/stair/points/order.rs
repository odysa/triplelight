//! A direct permutation scan checks both projected orders. Neighbor
//! slots in one row must occur in increasing order. Neighbor postings
//! in one label must increase strictly in local slot and change row.
use super::invalid;
use std::io;

#[derive(Default, Debug, PartialEq, Eq)]
pub struct Breaks {
    /// Mandatory splits at inverse descents, excluding slot zero.
    pub row: usize,
    /// Mandatory splits at direct descents, excluding posting zero.
    pub label: usize,
    /// Disjoint pairs of cuts with at least one required.
    pub bonds: usize,
}

pub(super) fn inspect(
    n: usize,
    mut next: impl FnMut(usize) -> (usize, bool, bool),
) -> io::Result<Breaks> {
    let mut seen = vec![0u64; n.div_ceil(64)];
    let mut previous = 0;
    let mut report = Breaks::default();
    for j in 0..n {
        let (i, row, label) = next(j);
        if i >= n || seen[i / 64] & (1 << (i % 64)) != 0 {
            return Err(invalid());
        }
        let descent = i > 0 && seen[(i - 1) / 64] & (1 << ((i - 1) % 64)) == 0;
        let drop = j > 0 && previous > i;
        let bond = j > 0 && previous + 1 == i;
        if !row && (i == 0 || descent) || !label && (j == 0 || drop || bond && !row) {
            return Err(invalid());
        }
        report.row += usize::from(descent);
        report.label += usize::from(drop);
        report.bonds += usize::from(bond);
        seen[i / 64] |= 1 << (i % 64);
        previous = i;
    }
    Ok(report)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn permutations(p: &mut [usize], prefix: usize, f: &mut impl FnMut(&[usize])) {
        if prefix == p.len() {
            f(p);
            return;
        }
        for j in prefix..p.len() {
            p.swap(prefix, j);
            permutations(p, prefix + 1, f);
            p.swap(prefix, j);
        }
    }

    fn grouped(bits: usize, j: usize) -> usize {
        (bits & ((1 << j) - 1)).count_ones() as usize
    }
    fn cut(bits: usize, j: usize) -> bool {
        j == 0 || bits & (1 << (j - 1)) != 0
    }
    // Build the row and label of every point. Compare both projections
    // against direct, strict inequalities. No descent tests used here.
    fn oracle(p: &[usize], rows: usize, labels: usize) -> bool {
        let mut values = [0; 6];
        for (j, &i) in p.iter().enumerate() {
            values[i] = grouped(labels, j);
            if j > 0 && !cut(labels, j) && grouped(rows, p[j - 1]) >= grouped(rows, i) {
                return false;
            }
        }
        (1..p.len()).all(|i| cut(rows, i) || values[i - 1] < values[i])
    }
    fn choices(n: usize, required: Breaks) -> usize {
        let free = 2 * n - 2 - required.row - required.label - 2 * required.bonds;
        (1 << free) * 3usize.pow(required.bonds as u32)
    }
    #[test]
    fn every_permutation_and_both_boundary_sets_through_six() {
        let (mut total, mut accepted) = (0, 0);
        for n in 1..=6 {
            let all = 1 << (n - 1);
            permutations(&mut (0..n).collect::<Vec<_>>(), 0, &mut |p| {
                let mut matching = 0;
                for x in 0..all {
                    for y in 0..all {
                        let group = |j: usize| (p[j], cut(x, p[j]), cut(y, j));
                        let actual = inspect(n, group);
                        assert_eq!(actual.is_ok(), oracle(p, x, y));
                        total += 1;
                        matching += usize::from(actual.is_ok());
                    }
                }
                let mandatory = inspect(n, |j| (p[j], true, true)).unwrap();
                assert_eq!(matching, choices(n, mandatory));
                accepted += matching;
            });
        }
        println!("cut choices={total} valid={accepted}");
        assert_eq!(total, 769641);
        assert_eq!(accepted, 27217);
    }
    #[test]
    fn even_odd_four_blocks_recognize_subset_on_permutations() {
        for m in 1..=8 {
            for a in 0..1usize << m {
                for b in 0..1usize << m {
                    let mut p = Vec::new();
                    for (mask, parity, inside) in
                        [(a, 0, true), (b, 1, true), (a, 0, false), (b, 1, false)]
                    {
                        p.extend(
                            (0..m)
                                .filter(|&j| (mask & (1 << j) != 0) == inside)
                                .map(|j| 2 * j + parity),
                        );
                    }
                    let accepted = inspect(2 * m, |j| (p[j], p[j] % 2 == 0, true)).is_ok();
                    assert_eq!(accepted, b & !a == 0);
                }
            }
        }
    }

    #[test]
    fn order_checks_slots_and_the_single_bond() {
        assert!(inspect(2, |_| (1, true, true)).is_err());
        assert!(inspect(2, |i| (2 - i, true, true)).is_err());
        assert!(inspect(2, |i| (i, i == 0, i == 0)).is_err());
        assert_eq!(inspect(2, |i| (i, true, i == 0)).unwrap().bonds, 1);
    }
}
