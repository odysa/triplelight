//! Multiple-choice knapsack. Each degree must fit one complete codebook,
//! including every possible mask for that degree, in the shared byte.
use super::{candidates, coarsen, Policy, Profile};

pub(super) fn max_level(k: usize) -> usize {
    // No finer than one bucket per four rows, at most sixteen buckets.
    (k / 4).clamp(1, 16).ilog2() as usize
}

pub(super) fn states(degree: usize, level: usize) -> usize {
    let t = 1 << level;
    let (mut choose, mut sum) = (1, 0);
    for j in 1..=degree.min(t) {
        choose = choose * (t + 1 - j) / j;
        sum += choose;
    }
    sum
}

pub(super) fn decide(
    profiles: &[Profile],
    k: usize,
    policy: Policy,
) -> Option<Vec<(usize, usize)>> {
    let top = max_level(k);
    let mut score = vec![[0u128; 5]; k + 1];
    for p in profiles {
        for (level, total) in score[p.degree as usize][..=top].iter_mut().enumerate() {
            *total += candidates(coarsen(p.cover, level), k)
                .map(|r| r.len() as u128)
                .sum::<u128>();
        }
    }
    let degrees: Vec<_> = (1..=k).filter(|&d| score[d][0] != 0).collect();
    if degrees.is_empty() || degrees.len() > 256 {
        return None;
    }
    let fixed = match policy {
        Policy::Degree => Some(0),
        Policy::Uniform => (0..=top)
            .rev()
            .find(|&l| degrees.iter().map(|&d| states(d, l)).sum::<usize>() <= 256),
        Policy::Adaptive => None,
        Policy::Pruned => unreachable!("handled by observed prefix pruning"),
    };
    if let Some(level) = fixed {
        return Some(degrees.into_iter().map(|d| (d, level)).collect());
    }

    let mut plan = Vec::with_capacity(degrees.len());
    let mut previous = [u128::MAX; 257];
    previous[0] = 0;
    for &d in &degrees {
        let mut next = [u128::MAX; 257];
        let mut pick = [0u8; 257];
        for (level, &value_for_degree) in score[d][..=top].iter().enumerate() {
            let width = states(d, level);
            if width > 256 {
                break;
            }
            for (spent, &base) in previous[..=256 - width].iter().enumerate() {
                let price = spent + width;
                let value = base.saturating_add(value_for_degree);
                if value < next[price] {
                    next[price] = value;
                    pick[price] = level as u8;
                }
            }
        }
        previous = next;
        plan.push(pick);
    }
    let mut spent = (1..=256).min_by_key(|&b| previous[b])?;
    let mut result = Vec::with_capacity(degrees.len());
    for (&d, pick) in degrees.iter().zip(plan).rev() {
        let level = pick[spent] as usize;
        spent -= states(d, level);
        result.push((d, level));
    }
    debug_assert_eq!(spent, 0);
    result.reverse();
    Some(result)
}
