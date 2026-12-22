//! Insert one distinct row at a time. If an alternating search fails,
//! its new columns are forced in every minimum cover of every extension.
//! No later search needs to traverse any of those columns.
use super::{FactorCost, Partition};

pub(super) struct Selection {
    pub(super) rows: Vec<bool>,
    pub(super) columns: u64,
}

struct Matching<'a> {
    graph: &'a [u64],
    owner: [usize; 64],
    steps: u64,
}

impl Matching<'_> {
    fn insert(&mut self, row: usize, seen: &mut u64) -> bool {
        let adjacent = self.graph[row];
        while adjacent & !*seen != 0 {
            let j = (adjacent & !*seen).trailing_zeros() as usize;
            *seen |= 1 << j;
            self.steps += 1;
            let peer = self.owner[j];
            if peer == usize::MAX || self.insert(peer, seen) {
                self.owner[j] = row;
                return true;
            }
        }
        false
    }
}

pub(super) fn select(graph: &[u64], policy: Partition, cost: &mut FactorCost) -> Selection {
    let mut rows = vec![policy == Partition::Classes; graph.len()];
    if policy != Partition::Cover {
        return Selection {
            rows,
            columns: if policy == Partition::Classes {
                0
            } else {
                graph.iter().fold(0, |a, b| a | b)
            },
        };
    }
    let mut witness = Matching {
        graph,
        owner: [usize::MAX; 64],
        steps: 0,
    };
    let mut columns = 0;
    let mut size = 0;
    for i in 0..graph.len() {
        let mut visited = columns;
        if witness.insert(i, &mut visited) {
            rows[i] = true;
            size += 1;
        } else {
            let mut forced = visited & !columns;
            while forced != 0 {
                let index = forced.trailing_zeros() as usize;
                rows[witness.owner[index]] = false;
                forced &= forced - 1;
            }
            columns = visited;
        }
    }
    cost.arcs += witness.steps;
    cost.frozen += u64::from(columns.count_ones());
    debug_assert_eq!(
        size,
        rows.iter().filter(|&&b| b).count() + columns.count_ones() as usize
    );
    debug_assert!(graph
        .iter()
        .zip(&rows)
        .all(|(&bits, &chosen)| chosen || bits & !columns == 0));
    Selection { rows, columns }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn minimum(graph: &[u64]) -> (usize, u64) {
        let mut size = usize::MAX;
        let mut common = u64::MAX;
        for selected in 0..1usize << graph.len() {
            let columns = graph
                .iter()
                .enumerate()
                .filter(|(i, _)| selected >> i & 1 == 0)
                .fold(0, |a, (_, b)| a | b);
            let n = (selected.count_ones() + columns.count_ones()) as usize;
            if n < size {
                size = n;
                common = columns;
            } else if n == size {
                common &= columns;
            }
        }
        (size, common)
    }

    #[test]
    fn every_ordered_four_by_four_prefix_preserves_the_forced_side() {
        for bits in 0..=u16::MAX {
            let graph: [u64; 4] = std::array::from_fn(|i| u64::from((bits >> (4 * i)) & 15));
            let mut forced = 0;
            for n in 0..=4 {
                let (minimum, intersection) = minimum(&graph[..n]);
                let result = select(&graph[..n], Partition::Cover, &mut FactorCost::default());
                assert_eq!(result.columns, intersection);
                assert_eq!(forced & !intersection, 0);
                forced = intersection;
                let total =
                    result.rows.iter().filter(|&&x| x).count() + intersection.count_ones() as usize;
                assert_eq!(total, minimum);
                for (&mask, &chosen) in graph[..n].iter().zip(&result.rows) {
                    assert_eq!(chosen, mask & !intersection != 0)
                }
            }
        }
    }

    #[test]
    fn full_word_both_sides_and_a_strict_hybrid() {
        let mut cost = FactorCost::default();
        let mut wide = vec![u64::MAX; 64];
        let perfect = select(&wide, Partition::Cover, &mut cost);
        assert!(perfect.rows.iter().all(|&x| x));
        wide.push(1 << 63);
        let extra = select(&wide, Partition::Cover, &mut cost);
        assert_eq!(extra.columns, u64::MAX);
        assert!(extra.rows.iter().all(|&x| !x));
        let both = select(&[1, 2, 3, 20, 24], Partition::Cover, &mut cost);
        assert_eq!(both.columns, 3);
        assert_eq!(both.rows, [false, false, false, true, true]);
    }
}
