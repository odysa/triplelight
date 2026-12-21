//! An edge allows either endpoint to pay for the same predicate support.
//! Strictly smaller residuals and at most one outgoing edge per vertex
//! give a forest. A virtual, permanently selected, empty vertex joins
//! roots. Every subtree table stores the least incidences per atom count.
use super::cost;

#[derive(Default)]
struct State {
    incidences: Vec<usize>,
    // Each merge records the right subtree's atom count and root state.
    choices: Vec<Vec<u16>>,
}

impl State {
    fn singleton(weight: usize, selected: bool) -> Self {
        let mut incidences = vec![usize::MAX; usize::from(selected && weight != 0)];
        incidences.push(if selected { weight } else { 0 });
        Self {
            incidences,
            choices: Vec::new(),
        }
    }

    fn attach(&mut self, selected: bool, branch: &[Self; 2]) {
        let capacity = branch[0].incidences.len().max(branch[1].incidences.len());
        let mut merged = vec![usize::MAX; self.incidences.len() + capacity - 1];
        let mut decisions = vec![0; merged.len()];
        for (child, table) in branch.iter().enumerate().skip(usize::from(!selected)) {
            for (j, &r) in table.incidences.iter().enumerate() {
                for (i, &left) in self.incidences.iter().enumerate() {
                    let sum = left.saturating_add(r);
                    if sum < merged[i + j] {
                        merged[i + j] = sum;
                        decisions[i + j] = u16::try_from(2 * j + child).unwrap();
                    }
                }
            }
        }
        self.incidences = merged;
        self.choices.push(decisions);
    }
}

/// Minimize (serialized bytes, incidences, number of atoms) lexicographically.
/// Each nonempty feasible vertex costs one symbol, even for equal weights.
pub(super) fn solve(weights: &[usize], parent: &[usize], subjects: usize) -> Vec<bool> {
    assert_eq!(weights[0], 0);
    assert!(weights.len() <= u16::MAX as usize / 2);
    let mut children = vec![Vec::new(); weights.len()];
    let mut postorder = Vec::new();
    for id in 1..weights.len() {
        assert!(weights[parent[id]] < weights[id]);
        children[parent[id]].push(id);
        postorder.push(id);
    }
    postorder.sort_unstable_by_key(|&id| std::cmp::Reverse(weights[id]));
    let mut tables: Vec<[State; 2]> = (0..weights.len()).map(|_| Default::default()).collect();
    for id in postorder.into_iter().chain([0]) {
        for chosen in usize::from(id == 0)..2 {
            let mut table = State::singleton(weights[id], chosen != 0);
            for &child in &children[id] {
                table.attach(chosen != 0, &tables[child]);
            }
            tables[id][chosen] = table;
        }
    }
    let (_, _, count) = tables[0][1]
        .incidences
        .iter()
        .enumerate()
        .filter(|&(_, &r)| r != usize::MAX)
        .map(|(k, &r)| (cost(subjects, k, r), r, k))
        .min()
        .unwrap();
    let mut stack = vec![(0, 1, count)];
    let mut keep = vec![false; weights.len()];
    while let Some((id, chosen, mut remaining)) = stack.pop() {
        keep[id] = chosen != 0;
        let table = &tables[id][chosen];
        for (&child, choices) in children[id].iter().zip(&table.choices).rev() {
            let choice = choices[remaining] as usize;
            stack.push((child, choice & 1, choice / 2));
            remaining -= choice / 2;
        }
        debug_assert_eq!(remaining, usize::from(id != 0 && chosen != 0));
    }
    keep
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn optimum_matches_every_assignment_on_small_forests() {
        // All parent arrays on 1..7 vertices whose identifiers increase
        // strictly away from the root. Include word and sample boundaries.
        let mut count = 0;
        for weights in [
            [0, 1, 2, 3, 4, 5, 6, 7],
            [0, 62, 63, 64, 65, 66, 67, 68],
            [0, 254, 255, 256, 257, 510, 511, 512],
        ] {
            for n in 1..weights.len() {
                for mut seed in 0..=(1..=n).product::<usize>() - 1 {
                    let mut parent = vec![0; n + 1];
                    for (j, p) in parent.iter_mut().enumerate().skip(1) {
                        *p = seed % j;
                        seed /= j;
                    }
                    let kept = solve(&weights[..=n], &parent, 513);
                    let evaluate = |mask: usize| {
                        let selected = |i: usize| mask >> i & 1 != 0;
                        if (1..=n).any(|i| !selected(i) && !selected(parent[i])) {
                            return (u128::MAX, 0, 0);
                        }
                        let k = mask.count_ones() as usize - 1;
                        let r = (1..=n).filter(|&i| selected(i)).map(|i| weights[i]).sum();
                        (cost(513, k, r), r, k)
                    };
                    let actual = kept
                        .iter()
                        .enumerate()
                        .fold(0, |m, (i, b)| m | ((*b as usize) << i));
                    let expected = (1..1 << (n + 1)).step_by(2).map(evaluate).min().unwrap();
                    assert_eq!(evaluate(actual), expected, "{parent:?}");
                    count += 1;
                }
            }
        }
        assert_eq!(count, 17739);
    }

    #[test]
    fn paying_for_a_larger_atom_can_remove_repeated_residuals() {
        // Selecting the residual of the larger support also covers the
        // smaller support directly. Local stripping would buy two atoms.
        assert_eq!(
            solve(&[0, 30, 40, 60], &[0, 0, 1, 2], 100),
            [true, false, true, false]
        );
    }
}
