//! Observed cover pruning. A code may name one complete subtree of a
//! degree's nested occupancy trie. Reconstruct its minimum sound cover by
//! OR-ing the masks of that code's actual subjects, including on open.
use super::{candidates, coarsen, planner::max_level, Directory, Profile};
use std::collections::BTreeMap;
use std::ops::Range;

const BUDGET: usize = 256;
const INF: u128 = u128::MAX;

struct Class {
    value: Profile,
    frequency: usize,
}

struct Node {
    members: Range<usize>,
    label: Profile,
    children: Vec<Node>,
    cost: Vec<u128>,
}

/// Exact-cost convolution. During recovery retain just the number of codes
/// given to the last child of each prefix. First pass only needs two rows.
fn combine(nodes: &[Node], limit: usize, mut trace: Option<&mut Vec<Vec<u16>>>) -> Vec<u128> {
    let mut previous = vec![0u128];
    for node in nodes {
        let cap = limit.min(previous.len() + node.cost.len() - 2);
        let mut next = vec![INF; cap + 1];
        let mut pick = trace.as_ref().map(|_| vec![0; cap + 1]);
        for (a, &base) in previous.iter().enumerate().filter(|&(_, &v)| v != INF) {
            for (b, &cost) in node.cost.iter().enumerate().take(cap + 1 - a).skip(1) {
                let value = base.saturating_add(cost);
                if value < next[a + b] {
                    next[a + b] = value;
                    if let Some(slot) = &mut pick {
                        slot[a + b] = b as u16;
                    }
                }
            }
        }
        if let (Some(choices), Some(pick)) = (&mut trace, pick) {
            choices.push(pick);
        }
        previous = next;
    }
    previous
}

impl Node {
    fn construct(
        classes: &[Class],
        range: Range<usize>,
        k: usize,
        mut level: usize,
        budget: usize,
    ) -> Self {
        let group = &classes[range.clone()];
        let degree = group[0].value.degree;
        let mut cover = 0;
        let mut frequency = 0;
        for item in group {
            cover |= item.value.cover;
            frequency += item.frequency;
        }
        let width: usize = candidates(cover, k).map(|r| r.len()).sum();
        let price = width as u128 * frequency as u128;
        let mut node = Self {
            members: range.clone(),
            label: Profile { degree, cover },
            children: Vec::new(),
            cost: vec![INF, price],
        };
        if budget == 1 || group.len() == 1 {
            return node;
        }
        // Unary nodes have the same observed OR and no extra choices.
        while level < max_level(k) {
            level += 1;
            let parts: Vec<_> = group
                .chunk_by(|a, b| coarsen(a.value.cover, level) == coarsen(b.value.cover, level))
                .collect();
            if parts.len() == 1 {
                continue;
            }
            if parts.len() > budget {
                break;
            }
            let child_budget = budget + 1 - parts.len();
            let mut left = range.start;
            for part in parts {
                let end = left + part.len();
                node.children
                    .push(Self::construct(classes, left..end, k, level, child_budget));
                left = end;
            }
            node.cost = combine(&node.children, budget, None);
            node.cost[1] = price;
            break;
        }
        node
    }
}

fn split(nodes: &[Node], budget: usize) -> Vec<usize> {
    let mut trace = Vec::new();
    let cost = combine(nodes, budget, Some(&mut trace));
    assert_ne!(cost[budget], INF);
    let mut used = budget;
    let mut allocation = Vec::with_capacity(nodes.len());
    for choices in trace.into_iter().rev() {
        let step = choices[used] as usize;
        assert!(step > 0 && step <= used);
        allocation.push(step);
        used -= step;
    }
    allocation.reverse();
    allocation
}

fn assign(
    nodes: &[Node],
    budget: usize,
    classes: &[Class],
    index: &mut BTreeMap<Profile, u8>,
    table: &mut Vec<Profile>,
) {
    for (node, spent) in nodes.iter().zip(split(nodes, budget)) {
        if spent == 1 {
            let code = table.len() as u8;
            table.push(node.label);
            for c in &classes[node.members.clone()] {
                index.insert(c.value, code);
            }
        } else {
            assign(&node.children, spent, classes, index, table);
        }
    }
}

pub(super) fn build(profiles: Vec<Profile>, k: usize) -> Option<Directory> {
    fit(profiles, k, BUDGET)
}

fn fit(mut profiles: Vec<Profile>, k: usize, budget: usize) -> Option<Directory> {
    let level = max_level(k);
    let mut hist = BTreeMap::new();
    for p in &mut profiles {
        p.cover = coarsen(p.cover, level);
        *hist.entry(*p).or_insert(0usize) += 1;
    }
    let mut classes: Vec<_> = hist
        .into_iter()
        .map(|(value, frequency)| Class { value, frequency })
        .collect();
    // A lexical order of successively refined masks, not numeric mask order,
    // guarantees every trie node occupies one contiguous subrange.
    classes.sort_unstable_by_key(|c| {
        let x = c.value.cover;
        [
            c.value.degree,
            coarsen(x, 1),
            coarsen(x, 2),
            coarsen(x, 3),
            x,
        ]
    });
    let groups: Vec<_> = classes
        .chunk_by(|a, b| a.value.degree == b.value.degree)
        .collect();
    if groups.is_empty() || groups.len() > budget {
        return None;
    }
    let allowance = budget + 1 - groups.len();
    let mut roots = Vec::with_capacity(groups.len());
    let mut offset = 0;
    for group in groups {
        let range = offset..offset + group.len();
        offset = range.end;
        roots.push(Node::construct(&classes, range, k, 0, allowance));
    }
    let cost = combine(&roots, budget, None);
    let used = (1..cost.len()).min_by_key(|&i| cost[i])?;
    let mut index = BTreeMap::new();
    let mut table = Vec::with_capacity(used);
    assign(&roots, used, &classes, &mut index, &mut table);
    debug_assert_eq!(table.len(), used);
    let mut codes = vec![0u64; profiles.len().div_ceil(8)];
    for (s, p) in profiles.into_iter().enumerate() {
        codes[s / 8] |= u64::from(index[&p]) << (8 * (s % 8));
    }
    Some(Directory {
        classes: Vec::new(),
        table: table.into_boxed_slice(),
        codes,
        envelopes: None,
    })
}

#[cfg(test)]
mod tests {
    use super::super::{Census, Policy};
    use super::*;

    fn price(directory: &Directory, n: usize, k: usize) -> usize {
        (0..n)
            .map(|s| {
                let mask = directory.table[directory.code(s)].cover;
                candidates(mask, k).map(|r| r.len()).sum::<usize>()
            })
            .sum()
    }

    /// Enumerate every cut independently without a budget table.
    fn cuts(set: &[Profile], depth: usize) -> Vec<(usize, usize)> {
        let union = set.iter().fold(0u16, |mask, x| mask | x.cover);
        let own = (1, union.count_ones() as usize * 4 * set.len());
        if depth == 4 || set.len() == 1 {
            return vec![own];
        }
        let mut children: BTreeMap<u16, Vec<_>> = BTreeMap::new();
        for &p in set {
            children
                .entry(coarsen(p.cover, depth + 1))
                .or_default()
                .push(p);
        }
        let mut paths = vec![(0, 0)];
        for part in children.values() {
            let options = cuts(part, depth + 1);
            paths = paths
                .into_iter()
                .flat_map(|(n, c)| options.iter().map(move |(m, v)| (n + m, c + v)))
                .collect();
        }
        paths.push(own);
        paths.sort_unstable();
        paths.dedup();
        paths
    }

    #[test]
    fn every_tiny_degree_pure_pruning() {
        let mut set = Vec::new();
        let mut options = vec![(0, 0)];
        for d in 1..=3 {
            let group: Vec<_> = (0..8)
                .map(|i| {
                    let mut p = Profile::default();
                    for j in 0..d {
                        p.add((i * 7 + j * 17) % 64, 64);
                    }
                    p
                })
                .collect();
            let part = cuts(&group, 0);
            options = options
                .into_iter()
                .flat_map(|(n, c)| part.iter().map(move |(m, v)| (n + m, c + v)))
                .collect();
            set.extend(group);
        }
        for budget in 1..=25 {
            let expected = options
                .iter()
                .filter(|(n, _)| *n <= budget)
                .map(|(_, c)| *c)
                .min();
            let result = fit(set.clone(), 64, budget);
            assert_eq!(result.as_ref().map(|d| price(d, set.len(), 64)), expected);
        }
    }

    #[test]
    fn observed_prefix_bound_dominates_per_degree_plan() {
        for k in [17, 35, 64, 231, 1024] {
            let profiles: Vec<_> = (0..4097)
                .map(|i| {
                    let mut p = Profile::default();
                    for j in 0..1 + i % 17 {
                        p.add((i * 19 + j) % k, k);
                    }
                    p
                })
                .collect();
            let control = Census {
                policy: Policy::Adaptive,
                profiles: profiles.clone(),
                rows: k,
            }
            .finish()
            .unwrap();
            let pruned = build(profiles.clone(), k).unwrap();
            assert!(pruned.table.len() <= 256);
            assert!(price(&pruned, profiles.len(), k) <= price(&control, profiles.len(), k));
            for (s, p) in profiles.iter().enumerate() {
                let stored = pruned.table[pruned.code(s)];
                assert_eq!(stored.degree, p.degree);
                assert_eq!(stored.cover & p.cover, p.cover);
            }
        }
    }
}
