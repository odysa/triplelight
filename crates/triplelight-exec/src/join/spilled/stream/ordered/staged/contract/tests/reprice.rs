//! Enumerate all affordable one- and two-step alternatives that
//! leave the same result bound after each successful installation.
//! Try every retained prefix against both actual header overlaps.
use super::{LastPair, SpillGrowth, enumerate};
use std::cmp::Reverse;

fn compare(width: usize, total: u128, n: u64, a: usize, m: usize, pairs: u128) -> (usize, usize) {
    let policy = SpillGrowth::Priced {
        weight: 0,
        extra: u16::MAX,
    };
    let h = 48;
    let d = 8 * width as u128;
    let Some(pair) = LastPair::new(total, width, (n, None)) else {
        return (0, 0);
    };
    let (start, rows) = (a as u128, m as u128);
    let goal = rows + pairs;
    if pair.reach(start) == 0 {
        return (0, 0);
    }
    let available = total - start * (d + h);
    let original = pair.path(policy, rows, start, available, pairs);
    let Some(first) = original[0] else {
        return (0, 0);
    };
    if h * (start + first) + d * rows > total {
        return (0, 0);
    }
    let price = |path: [Option<u128>; 2]| h * path.into_iter().flatten().sum::<u128>();
    let net = total - 8 * n.next_power_of_two() as u128 - (16 + d) * n as u128;
    let scores: Vec<_> = (0..=2 * a)
        .map(|c| goal.min(enumerate(width, net, c as u128)))
        .collect();
    let score = |c: u128| scores[c as usize];
    let bound = goal.min(2 * start);
    let target = score(original[1].unwrap_or(first));
    let mut feasible = Vec::new();
    let mut visit = |path: [Option<u128>; 2]| {
        let fits = |r: u128| {
            let mut from = start;
            for to in path.into_iter().flatten() {
                if to < r || (d + h) * to > total || (from + to) * h + d * r > total {
                    return false;
                }
                from = to;
            }
            true
        };
        if fits(rows) {
            let best = (rows..=start).rfind(|&r| fits(r)).unwrap();
            feasible.push((best, Reverse(price(path)), path));
        }
    };
    for y in rows..=bound {
        if score(y) < target {
            continue;
        }
        if original[1].is_some() {
            for z in rows..=bound {
                if score(z) >= score(first) {
                    visit([Some(z), Some(y)]);
                }
            }
        } else {
            visit([Some(y), None]);
        }
    }
    assert!(!feasible.is_empty());
    let mut extra = vec![0, 1, 47, 48, 49, 255, u16::MAX];
    for &(_, Reverse(cost), _) in &feasible {
        let more = cost.checked_sub(price(original)).unwrap();
        if let Ok(value) = u16::try_from(more) {
            extra.extend([value.saturating_sub(1), value]);
        }
    }
    extra.sort_unstable();
    extra.dedup();
    // A prefix is affordable when any path supporting at least that
    // prefix fits. Compute all minimum prices from right to left.
    let mut quotes = vec![u128::MAX; a + 1];
    for &(through, Reverse(cost), _) in &feasible {
        quotes[through as usize] = quotes[through as usize].min(cost);
    }
    for i in (m..a).rev() {
        quotes[i] = quotes[i].min(quotes[i + 1]);
    }
    let mut improved = 0;
    for &allow in &extra {
        let cap = price(original) + allow as u128;
        let &(best, Reverse(cost), expected) = feasible
            .iter()
            .filter(|(_, v, _)| v.0 <= cap)
            .max()
            .unwrap();
        let prices = pair.prices(total, m, a, goal, original, allow, true);
        let keep = prices.maximum();
        for (covered, &quote) in quotes[m..=keep].iter().enumerate() {
            assert_eq!(prices.bill(covered), quote as i128);
        }
        let actual = pair.path(policy, keep as u128, start, available, goal - keep as u128);
        assert_eq!(
            (keep as u128, price(actual), actual),
            (best, cost, expected),
            "width {width} budget {total} n {n} a {a} m {m} goal {goal} allow {allow} path {original:?}"
        );
        if allow == 0 {
            assert_eq!(actual, original);
            assert_eq!(keep, pair.retained(total, a, original));
        }
        improved += usize::from(cost > price(original));
    }
    (extra.len(), improved)
}

#[test]
fn reprice_search_reproduces_the_cheapest_witness_after_keeping_the_prefix() {
    let (mut checks, mut improved) = (0, 0);
    let mut test = |w, total, n, a, m, pairs| {
        let (count, more) = compare(w, total, n, a, m, pairs);
        checks += count;
        improved += more;
    };
    for width in [0usize, 1, 3, 7, 31, 127] {
        let d = 8 * width as u128;
        let slot = 48 + d;
        for a in [2usize, 7, 23, 47, 61, 88] {
            let slots = a as u128;
            let minimum = 4096 + 56 + 3 * d;
            for free in [
                minimum,
                minimum + slot,
                minimum + slots * slot / 2,
                minimum + slots * slot - 1,
                32767,
                32768,
                32769,
                524287,
                524288,
                524289,
            ] {
                let total = slots * slot + 24 + d + free;
                for m in [1, a.div_ceil(2), a - 1] {
                    for pairs in [slots / 2 + 1, 2 * slots, 4 * slots + 1] {
                        test(width, total, 1, a, m, pairs);
                    }
                }
            }
        }
    }
    for (n, a, m, pairs) in [
        (185, 514, 399, 34225),
        (412, 528, 258, 169744),
        (185, 514, 258, 34225),
        (48, 759, 258, 2304),
        (2, 415, 198, 632),
    ] {
        test(3, 64049, n, a, m, pairs);
    }
    eprintln!("reprice-grid {checks} {improved}");
    assert!(checks > 100 && improved > 10);
}

#[test]
fn reprice_respects_large_allowances_without_borrowing_a_byte_of_live_quota() {
    let total = 64049;
    let pair = LastPair::new(total, 3, (412, None)).unwrap();
    let initial = [Some(258), None];
    for (extra, expected) in [
        (0, 258),
        (47, 258),
        (48, 259),
        (671, 271),
        (672, 272),
        (13775, 272),
        (13776, 522),
        (u16::MAX, 522),
    ] {
        assert_eq!(
            pair.prices(total, 258, 528, 258 + 412 * 412, initial, extra, true)
                .maximum(),
            expected
        );
    }
    let pair = LastPair::new(total, 3, (185, None)).unwrap();
    for (protect, expected) in [(true, 399), (false, 423)] {
        assert_eq!(
            pair.prices(
                total,
                399,
                514,
                399 + 185 * 185,
                [Some(399), Some(699)],
                u16::MAX,
                protect
            )
            .maximum(),
            expected
        );
    }
    assert_eq!(pair.reach(399), 650);
    assert!(pair.reach(423) < 648 && pair.reach(423) >= pair.reach(514));
}
