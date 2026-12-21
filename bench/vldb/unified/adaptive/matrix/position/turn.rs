//! Store selected peer lists under a cyclic cut. The packed shape,
//! owner partition and displacement width do not change. The next
//! physical descent in a turned list marks its first logical value.
use super::LIMIT;

#[derive(Default, Clone, Copy, Debug)]
struct Choice {
    saved: u8,
    extra: u8,
    take: bool,
}

impl Choice {
    fn value(self, price: u16) -> (i32, std::cmp::Reverse<u8>) {
        (
            i32::from(price) * i32::from(self.saved) - i32::from(self.extra),
            std::cmp::Reverse(self.extra),
        )
    }
}

/// Maximize saved reverse runs at a given price per run, less one
/// unit per additional contiguous native segment. Among equal values
/// prefer fewer native segments and then the latest possible starts.
pub(super) fn orient(ranks: &mut [u8], ends: &[usize], price: u16) -> bool {
    if price <= 3 || ranks.len() < 4 || ends.len() <= 3 {
        return false;
    }
    debug_assert!(ranks.len() <= LIMIT);
    // First closure at each threshold in the previous peer. A zero
    // byte cannot be a valid right-hand endpoint of a repair.
    let mut close = vec![0u8; ranks.len()];
    let m = ends.len() - 1;
    let mut best = vec![Choice::default(); m];
    let mut next_bad = false;
    for i in (0..m - 1).rev() {
        let (a, b, c) = (ends[i], ends[i + 1], ends[i + 2]);
        best[i] = Choice {
            take: false,
            ..best[i + 1]
        };
        if ranks[b - 1] <= ranks[b] {
            next_bad = false;
            continue;
        }
        let mut right = b;
        for x in a..b {
            while right < c && ranks[right] < ranks[x] {
                right += 1;
            }
            if right == b {
                close[x] = (i + 1) as u8;
            } else if right < c && next_bad {
                close[x] = close[right - 1];
            }
        }
        next_bad = true;
        let j = usize::from(close[b - 1]);
        if j != 0 {
            // A profitable repair with L boundaries contains at least
            // 2L slots. Its 2L-1 new native breaks fit in one byte.
            let choice = Choice {
                saved: best[j].saved + 1,
                extra: best[j].extra + (2 * (j - i) - 1) as u8,
                take: true,
            };
            if choice.value(price) > best[i].value(price) {
                best[i] = choice;
            }
        }
    }
    if best[0].saved == 0 {
        return false;
    }
    let mut i = 0;
    while i + 1 < m {
        if !best[i].take {
            i += 1;
            continue;
        }
        let last = ends[i + 1] - 1;
        let j = usize::from(close[last]);
        let mut threshold = ranks[last];
        // Interior peers are disjoint between chosen repairs. Their
        // pivots are cheap to recover directly from unencoded ranks.
        for group in i + 1..j {
            let list = &mut ranks[ends[group]..ends[group + 1]];
            let k = list
                .iter()
                .position(|&x| x >= threshold)
                .expect("reachable predecessor");
            threshold = list[k - 1];
            list.rotate_left(k);
        }
        i = j;
    }
    true
}

#[cfg(test)]
mod tests {
    use super::orient;

    fn score(xs: &[u8], cuts: &[usize]) -> (usize, usize) {
        let reverse = 1 + xs.windows(2).filter(|a| a[0] > a[1]).count();
        let mut order = Vec::new();
        for c in cuts.windows(2) {
            let row = &xs[c[0]..c[1]];
            let mut copy = row.to_vec();
            copy.sort_unstable();
            order.extend(row.iter().map(|x| c[0] + copy.binary_search(x).unwrap()));
        }
        let native = 1 + order.windows(2).filter(|w| w[0] + 1 != w[1]).count();
        (reverse, native)
    }

    fn brute(xs: &mut [u8], cuts: &[usize], i: usize, out: &mut Vec<(usize, usize)>) {
        if i == xs.len() {
            out.push(score(xs, cuts));
            return;
        }
        let end = cuts.iter().copied().find(|&c| c > i).unwrap();
        for j in i..end {
            xs.swap(i, j);
            brute(xs, cuts, i + 1, out);
            xs.swap(i, j);
        }
    }

    #[test]
    fn all_arrangements_including_noncyclic_alternatives() {
        let mut cases = 0;
        for peers in 1..=4 {
            for mut pattern in 0..7usize.pow(peers) {
                let mut cuts = vec![0];
                let mut xs = Vec::new();
                for _ in 0..peers {
                    let mask = pattern % 7 + 1;
                    pattern /= 7;
                    xs.extend((0..3).filter(|x| mask & (1 << x) != 0));
                    cuts.push(xs.len());
                }
                let mut scores = vec![];
                brute(&mut xs, &cuts, 0, &mut scores);
                for price in [0, 3, 4, 5, 6, 7, 8, 256, u16::MAX] {
                    let mut copy = xs.clone();
                    let turned = orient(&mut copy, &cuts, price);
                    assert_eq!(turned, copy != xs);
                    let expected = scores
                        .iter()
                        .min_by_key(|&&(r, h)| (usize::from(price) * r + h, h))
                        .unwrap();
                    assert_eq!(score(&copy, &cuts), *expected, "{xs:?} {cuts:?} {price}");
                }
                cases += 1;
            }
        }
        assert_eq!(cases, 2800);
    }

    #[test]
    fn marginal_price_can_reach_255() {
        for levels in 1..=127u8 {
            let mut xs = vec![levels];
            let mut cuts = vec![0, 1];
            for i in (1..=levels).rev() {
                xs.extend([i - 1, i]);
                cuts.push(xs.len());
            }
            xs.push(0);
            cuts.push(xs.len());
            let penalty = 2 * u16::from(levels) + 1;
            assert!(!orient(&mut xs, &cuts, penalty));
            assert!(orient(&mut xs, &cuts, penalty + 1));
            assert_eq!(score(&xs, &cuts), (usize::from(levels) + 1, xs.len()));
        }
        let mut xs: Vec<_> = (0..=255).rev().collect();
        assert!(!orient(&mut xs, &(0..=256).collect::<Vec<_>>(), 256));
    }
}
