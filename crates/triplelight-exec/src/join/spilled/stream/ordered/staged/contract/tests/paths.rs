//! Explicit graph search, independent of the monotone transition bound.
use super::{LastPair, MemoryBudget, SpillGrowth, apply, contents, enumerate};
use std::{cell::RefCell, cmp::Reverse};

fn key(path: &[usize]) -> (usize, usize, &[usize]) {
    (path.len(), path.iter().sum(), path)
}

// Traverse every outgoing edge of each reachable state. Keep an
// arbitrary number of layers unless testing the direct-only arm.
fn oracle(
    width: usize,
    total: usize,
    net: usize,
    m: usize,
    a: usize,
    pairs: usize,
    policy: SpillGrowth,
) -> Vec<usize> {
    let (via, credit) = policy.repack().unwrap();
    let d = width * 8;
    let goal = m + pairs;
    let max = (2 * a).min(goal).min(net / (48 + d));
    let score: Vec<_> = (0..=max.max(a))
        .map(|c| goal.min(enumerate(width, net as u128, c as u128) as usize))
        .collect();
    let mut paths = vec![None; score.len()];
    paths[a] = Some(Vec::<usize>::new());
    for step in 0..if via { score.len() } else { 1 } {
        let mut changed = false;
        for x in m..score.len() {
            let Some(prefix) = paths[x].as_ref().filter(|p| p.len() == step).cloned() else {
                continue;
            };
            for y in m..=max {
                if score[y] < score[a] || paths[y].as_ref().is_some_and(|p| p.len() <= step) {
                    continue;
                }
                let overlap = d * (if credit { m } else { x }) + 48 * (x + y);
                if overlap > total || (48 + d) * y > total {
                    continue;
                }
                let mut path = prefix.clone();
                path.push(y);
                if paths[y].as_ref().is_none_or(|old| key(&path) < key(old)) {
                    paths[y] = Some(path);
                    changed = true;
                }
            }
        }
        if !changed {
            break;
        }
    }
    let mut best = a;
    for (y, path) in paths.iter().enumerate() {
        if let Some(path) = path
            && (Reverse(score[y]), key(path))
                < (Reverse(score[best]), key(paths[best].as_ref().unwrap()))
        {
            best = y;
        }
    }
    if best == a
        && let Some(wanted) = (m..=max).min_by_key(|&c| Reverse(score[c]))
        && score[wanted] > score[a]
    {
        // Log the desired but unaffordable move.
        return vec![wanted];
    }
    paths[best].take().unwrap()
}

fn check(width: usize, total: usize, n: usize, m: usize, a: usize, pairs: usize) -> usize {
    let index = 8 * n.next_power_of_two() + n * (16 + 8 * width);
    let Some(pair) = LastPair::new(total as u128, width, (n as u64, None)) else {
        return 0;
    };
    for two_moves in [false, true] {
        for credit in [false, true] {
            let policy = SpillGrowth::Repack { two_moves, credit };
            let available = total - (48 + width * 8) * a;
            let chosen: Vec<_> = pair
                .path(
                    policy,
                    m as u128,
                    a as u128,
                    available as u128,
                    pairs as u128,
                )
                .into_iter()
                .flatten()
                .map(|c| c as usize)
                .collect();
            let best = oracle(width, total, total - index, m, a, pairs, policy);
            assert_eq!(
                chosen, best,
                "{width} {total} {n} {m} {a} {pairs} {policy:?}"
            );
        }
    }
    4
}

#[test]
fn equality_to_unrestricted_walks_and_to_direct_only_at_four_price_settings() {
    let mut checks = 0;
    for width in [1usize, 3, 7, 128, 512, 4096] {
        for a in [2usize, 9, 23, 61] {
            for m in [1, a.div_ceil(2), a - 1, a] {
                for free in [48 * m - 1, 48 * a, 48 * a + 4096, (96 + 16 * width) * a] {
                    for n in [1, a / 2 + 1] {
                        for pairs in [a / 4, 2 * a] {
                            checks += check(width, (48 + 8 * width) * a + free, n, m, a, pairs);
                        }
                    }
                }
            }
        }
    }
    for (n, m, a) in [
        (185, 399, 514),
        (256, 513, 528),
        (64, 510, 551),
        (412, 258, 528),
    ] {
        checks += check(3, 64049, n, m, a, n * n);
    }
    assert!(checks > 1000);
    eprintln!("repack-grid {checks}");
}

#[test]
fn new_reservation_during_the_second_step_keeps_the_first_complete_prefix() {
    let budget = MemoryBudget::new(64049)
        .with_accounting()
        .with_repacking_spill_growth(true, true);
    let mut held = budget.try_charge(72 * 514).unwrap();
    let (mut rows, mut tags) = contents(399, 514);
    let prior: Vec<_> = rows.iter().map(Vec::as_ptr).collect();
    let conflict = RefCell::new(None);
    let cap = apply(
        &budget,
        &mut held,
        (&mut rows, &mut tags),
        514,
        3,
        (185, 185, None),
        0,
        &|| {
            if budget.report().unwrap().spill_replacement_committed_bytes != 0
                && conflict.borrow().is_none()
            {
                // Exactly one byte short of the second header request.
                *conflict.borrow_mut() = Some(budget.try_charge(1770).unwrap());
            }
        },
    );
    assert_eq!(cap, 399);
    assert_eq!(held.bytes(), 72 * 399);
    assert_eq!(budget.used(), 72 * 399 + 1770);
    assert!(rows.iter().map(Vec::as_ptr).eq(prior));
    assert_eq!((rows, tags), contents(399, 399));
    let r = budget.report().unwrap();
    assert_eq!(r.refusals, 1);
    assert_eq!(r.refused_bytes, 48 * 699);
    assert_eq!(r.spill_replacement_requested_bytes, 48 * (399 + 699));
    assert_eq!(r.spill_replacement_committed_bytes, 48 * 399);
    assert_eq!(r.spill_replacement_denied_bytes, 48 * 699);
    drop((held, conflict));
    assert_eq!(budget.used(), 0);
}

#[test]
fn rollback_credits_cannot_hide_a_real_shortage() {
    let budget = MemoryBudget::new(64049)
        .with_accounting()
        .with_repacking_spill_growth(true, true);
    let mut held = budget.try_charge(72 * 551).unwrap();
    let (mut rows, mut tags) = contents(510, 551);
    let before = (rows.as_ptr(), tags.as_ptr());
    let conflict = RefCell::new(None);
    let cap = apply(
        &budget,
        &mut held,
        (&mut rows, &mut tags),
        551,
        3,
        (64, 64, None),
        0,
        &|| {
            if conflict.borrow().is_none() {
                *conflict.borrow_mut() = Some(budget.try_charge(882).unwrap());
            }
        },
    );
    assert_eq!(cap, 551);
    assert_eq!((rows.as_ptr(), tags.as_ptr()), before);
    assert_eq!(held.bytes(), 72 * 551);
    let r = budget.report().unwrap();
    assert_eq!(r.refusals, 1);
    assert_eq!(r.refused_bytes, 48 * 510 - 24 * 41);
    assert_eq!(r.spill_replacement_denied_bytes, 48 * 510);
    drop((rows, tags, conflict, held));
    assert_eq!(budget.used(), 0);
}

#[test]
fn bound_speculation_even_when_a_huge_later_product_is_possible() {
    let pair = LastPair::new(64049, 3, (185, None)).unwrap();
    let choose = |policy, matches| pair.path(policy, 2, 2, 64049 - 144, matches);
    let policy = SpillGrowth::Repack {
        two_moves: true,
        credit: true,
    };
    let huge = (u64::MAX as u128).pow(2);
    assert_eq!(choose(policy, huge), [None, None]);
    assert_eq!(choose(SpillGrowth::Uncapped, huge), [Some(298), None]);
    assert_eq!(choose(SpillGrowth::Uncapped, 1), [None, None]);
    let tiny = LastPair::new(u64::MAX as u128, 3, (1, None)).unwrap();
    assert_eq!(
        tiny.path(policy, 1, 1, u64::MAX as u128 - 72, huge),
        [None, None]
    );
}

#[test]
fn minimum_headers_for_each_matched_total_agree_with_the_unrestricted_graph() {
    let pair = LastPair::new(64049, 3, (185, None)).unwrap();
    let policy = SpillGrowth::Repack {
        two_moves: true,
        credit: true,
    };
    for (additional, cost) in [(0, 0), (249, 19152), (252, 50400), (300, 52704)] {
        let chosen: Vec<_> = pair
            .path(policy, 399, 514, 64049 - 72 * 514, additional)
            .into_iter()
            .flatten()
            .map(|c| c as usize)
            .collect();
        let oracle = oracle(3, 64049, 54601, 399, 514, additional as usize, policy);
        assert_eq!(chosen, oracle);
        assert_eq!(chosen.iter().sum::<usize>() * 48, cost);
        let destination = chosen.last().copied().unwrap_or(514);
        let reach = enumerate(3, 54601, destination as u128);
        assert!(reach >= 399 + additional);
        eprintln!(
            "repack-curve {} {} {destination} {reach} {cost}",
            399 + additional,
            chosen.len()
        );
    }
}

#[test]
fn checkpoint_retention_intersects_every_overlap_and_is_individually_maximal() {
    let policy = SpillGrowth::Checkpoint {
        weight: 0,
        retain: true,
    };
    let mut checks = 0;
    for width in [0, 1, 3, 7, 127] {
        let d = 8 * width as u128;
        for total in [8192u128, 12000, 19311, 32000, 64049, 82040, 600100] {
            for n in [1, 2, 17, 120, 185, 256, 412] {
                let Some(pair) = LastPair::new(total, width, (n, None)) else {
                    continue;
                };
                for a in [2usize, 9, 61, 128, 256, 415, 514, 551] {
                    if pair.reach(a as u128) == 0 {
                        continue;
                    }
                    let free = total - (48 + d) * a as u128;
                    for m in [(a / 4).max(1), a.div_ceil(2), a - 1] {
                        let available = n as u128 * 1000;
                        let path = pair.path(policy, m as u128, a as u128, free, available);
                        if path[0].is_none() {
                            continue;
                        }
                        let feasible = |r: usize| {
                            let mut x = a as u128;
                            for y in path.into_iter().flatten() {
                                if y < r as u128 || (x + y) * 48 + d * r as u128 > total {
                                    return false;
                                }
                                x = y;
                            }
                            true
                        };
                        if !feasible(m) {
                            continue;
                        }
                        let expected = (m..=a).rfind(|&r| feasible(r)).unwrap();
                        let actual = pair.retained(total, a, path);
                        assert_eq!(actual, expected);
                        // Repricing with covered demand must reproduce
                        // the unique cheapest route to the old target.
                        assert_eq!(
                            pair.path(
                                policy,
                                actual as u128,
                                a as u128,
                                free,
                                available - (actual - m) as u128
                            ),
                            path
                        );
                        checks += 1;
                    }
                }
            }
        }
    }
    assert!(checks > 200);
}

#[test]
fn checkpoint_credit_increases_both_reservation_increments_by_the_full_payload() {
    let policy = SpillGrowth::Checkpoint {
        weight: 0,
        retain: true,
    };
    let total = 64049;
    let pair = LastPair::new(total, 3, (2, None)).unwrap();
    let path = pair.path(policy, 198, 415, total - 415 * 72, 632);
    assert_eq!(path, [Some(397), Some(829)]);
    assert_eq!(pair.retained(total, 415, path), 216);
    let peaks = |r| {
        [
            pair.charges(policy, r, 415, 397).1,
            pair.charges(policy, r, 397, 829).1,
        ]
    };
    let mut receipt = Vec::new();
    for m in [198, 216, 217] {
        let [first, second] = peaks(m);
        eprintln!("checkpoint-credit {m} {first} {second}");
        receipt.push([first, second]);
    }
    assert_eq!(receipt, [[43728, 63600], [44160, 64032], [44184, 64056]]);
    assert_eq!(
        peaks(216).iter().sum::<u64>() - peaks(198).iter().sum::<u64>(),
        2 * 24 * 18
    );
}
