//! A prefix is paid by its lexicographically least (frequency, -code)
//! descendant. In sorted code order only the nearest smaller scores on
//! each side can constrain the depths at which a leaf owns that prefix.
use super::{prepay, Code, Costs, Plan, NONE};
use std::cmp::Reverse;

struct Pending {
    id: usize,
    begin: usize,
}

#[inline]
fn split(depth: usize, x: usize, y: usize) -> usize {
    depth - (x ^ y).ilog2() as usize
}

impl Costs {
    pub(super) fn owner_histogram<C: Code>(
        &mut self,
        values: &[C],
        positions: &[usize],
        slot: &[usize],
    ) {
        let mut stack = Vec::<Pending>::new();
        self.counts[0] = positions.len();
        let d = self.depth;
        for (i, &start) in positions.iter().enumerate() {
            let end = positions.get(i + 1).copied().unwrap_or(values.len());
            let mut barrier = None;
            let mut previous = None;
            for label in &values[start..end] {
                let x = label.value();
                let id = slot[x];
                if let Some(last) = previous {
                    self.counts[split(d, last, x)] += 1;
                }
                previous = Some(x);
                // An excluded leaf outranks every payable owner. No
                // prefix crossing this barrier can be released.
                while let Some(top) = stack.last() {
                    if id != NONE
                        && (self.columns[top.id].count, Reverse(top.id))
                            < (self.columns[id].count, Reverse(id))
                    {
                        break;
                    }
                    let top = stack.pop().unwrap();
                    let col = &mut self.columns[top.id];
                    let begin = top.begin.max(split(d, x, col.code));
                    if begin < d {
                        col.single[begin] += 1;
                    }
                }
                if id == NONE {
                    barrier = Some(x);
                } else {
                    let left = stack.last().map(|t| self.columns[t.id].code).or(barrier);
                    let begin = left.map_or(0, |y| split(d, x, y));
                    stack.push(Pending { id, begin });
                }
            }
            for top in stack.drain(..) {
                if top.begin < d {
                    self.columns[top.id].single[top.begin] += 1;
                }
            }
        }
        for j in 1..=d {
            self.counts[j] += self.counts[j - 1];
        }
        debug_assert_eq!(self.counts[d], values.len());
    }
}

/// Restrict the graph-free surrogate to the certified evaluation.
/// Reuse the inventory for the general graph when certification fails.
pub(super) fn prepare<C: Code>(
    values: &[C],
    positions: &[usize],
    alphabet: usize,
    toll: u32,
) -> (Costs, Option<(Plan, usize)>) {
    let (mut costs, slot) = Costs::inventory(values, positions, alphabet, toll);
    if costs.columns.is_empty() {
        return (costs, None);
    }
    costs.owner_histogram(values, positions, &slot);
    if let Some(proof) = prepay::certify(&costs) {
        return (costs, Some(proof));
    }
    costs.counts.fill(0);
    for entry in &mut costs.columns {
        entry.single.fill(0);
    }
    costs.populate(values, positions, &slot, true);
    (costs, None)
}

#[cfg(test)]
mod tests {
    use super::super::{Column, LEVELS};
    use super::*;

    #[test]
    fn stack_histograms_match_explicit_trie_owners_with_barriers_and_ties() {
        let codes = [0usize, 3, 4, 15, 31];
        let mut permutations = vec![vec![7; 5]];
        fn generate(order: &mut Vec<usize>, out: &mut Vec<Vec<usize>>) {
            if order.len() == 5 {
                out.push(order.clone());
                return;
            }
            for j in 1..=5 {
                if !order.contains(&j) {
                    order.push(j);
                    generate(order, out);
                    order.pop();
                }
            }
        }
        generate(&mut vec![], &mut permutations);
        let starts: Vec<Vec<usize>> = (1..32)
            .map(|mask| {
                codes
                    .iter()
                    .copied()
                    .enumerate()
                    .filter_map(|(i, x)| (mask & (1 << i) != 0).then_some(x))
                    .collect()
            })
            .collect();
        for perm in permutations {
            for mask in 0..32 {
                let mut columns = vec![];
                let mut slot = [NONE; 32];
                for (i, &code) in codes.iter().enumerate() {
                    if mask & (1 << i) != 0 {
                        slot[code] = columns.len();
                        columns.push(Column {
                            code,
                            count: perm[i],
                            charge: 0,
                            single: [0; LEVELS],
                        });
                    }
                }
                for row in &starts {
                    let mut c = Costs {
                        depth: 5,
                        counts: vec![0; 6],
                        columns,
                        grants: vec![],
                    };
                    c.owner_histogram(row, &[0], &slot);
                    let mut sums = vec![0u32; c.columns.len()];
                    for h in 0..=5 {
                        let mut expected = vec![0u32; c.columns.len()];
                        let mut total = 0;
                        for block in row.chunk_by(|x, y| (x >> (5 - h)) == (y >> (5 - h))) {
                            total += 1;
                            if block.iter().any(|&x| slot[x] == NONE) {
                                continue;
                            }
                            let owner = block
                                .iter()
                                .map(|&x| slot[x])
                                .min_by_key(|&i| (c.columns[i].count, Reverse(i)))
                                .unwrap();
                            expected[owner] += 1;
                        }
                        assert_eq!(c.counts[h], total);
                        if h < 5 {
                            for (sum, col) in sums.iter_mut().zip(&c.columns) {
                                *sum += col.single[h];
                            }
                            assert_eq!(sums, expected, "{row:?} {mask} {perm:?} {h}");
                        }
                    }
                    columns = c.columns;
                    for col in &mut columns {
                        col.single.fill(0);
                    }
                }
            }
        }
    }
}
