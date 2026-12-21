//! Select all contraction depths with one histogram of adjacent code changes.
//! A record of D bits has an outgoing arc to every feasible suffix width.
//! The exact word-rounded arc cost includes both rank samples and boundaries.
use super::{Bits, Code, Excess};

const MAX_SCATTER_BITS: usize = 20;
pub(super) const EXTRA_BYTES: u128 = 16;

pub(super) fn sizes<C: Code>(input: &[C], starts: &Bits, width: usize) -> Vec<usize> {
    let mut changed = vec![0; width + 1];
    for (i, pair) in input.windows(2).enumerate() {
        if !starts.test(i + 1, &mut Default::default()) {
            let delta = pair[0].value() ^ pair[1].value();
            debug_assert!(delta != 0);
            changed[(usize::BITS - delta.leading_zeros()) as usize] += 1;
        }
    }
    let mut m = input.len();
    for n in &mut changed {
        m -= *n;
        *n = m;
    }
    changed
}

fn bytes(n: usize, width: usize) -> u128 {
    Bits::stream_bytes(n) * (width as u128 + 1)
}

pub(super) fn valid(mut width: usize, mut cuts: u64) -> bool {
    if cuts & 1 != 0 || width >= 64 {
        return false;
    }
    while cuts != 0 {
        let low = (63 - cuts.leading_zeros()) as usize;
        if low >= width || width - low > MAX_SCATTER_BITS {
            return false;
        }
        cuts ^= 1 << low;
        width = low;
    }
    true
}

pub(super) fn quote(sizes: &[usize], single: bool) -> (u128, u64) {
    let width = sizes.len() - 1;
    if width == 0 {
        return (bytes(sizes[0], 0), 0);
    }
    let mut plans = vec![(0u128, 0u64); width + 1];
    for hi in 1..=width {
        let flat = bytes(sizes[0], hi);
        let mut best = (flat, 0u64);
        for lo in hi.saturating_sub(MAX_SCATTER_BITS).max(1)..hi {
            let (rest, cuts) = if single {
                (bytes(sizes[0], lo), 0)
            } else {
                plans[lo]
            };
            let policy = cuts | (1u64 << lo);
            let extra = if hi == width {
                Excess::bytes(sizes[width], sizes[0] - sizes[lo])
            } else {
                0
            };
            let price = bytes(sizes[lo], hi - lo) + rest + extra;
            if (price, policy.count_ones()) < (best.0, best.1.count_ones()) {
                best = (price, policy);
            }
        }
        plans[hi] = best;
    }
    let (cost, cuts) = plans[width];
    if cost + EXTRA_BYTES < bytes(sizes[0], width) {
        (cost + EXTRA_BYTES, cuts)
    } else {
        (bytes(sizes[0], width), 0)
    }
}

pub(super) fn choose<C: Code>(input: &[C], starts: &Bits, width: usize, policy: &str) -> u64 {
    if !(2..64).contains(&width) {
        return 0;
    }
    match policy {
        "one" | "optimal" => quote(&sizes(input, starts, width), policy == "one").1,
        _ => {
            let mut cuts = 0u64;
            for item in policy.split(',') {
                let Some(l) = item.parse::<usize>().ok().filter(|&l| l > 0 && l < width) else {
                    return 0;
                };
                cuts |= 1 << l;
            }
            if valid(width, cuts) {
                cuts
            } else {
                0
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn shortest_path_matches_every_split_and_histogram_matches_actual_prefixes() {
        for width in 2..=12 {
            let rows = 189usize;
            let mut source = Vec::new();
            let mut cuts = Vec::new();
            let mut count = vec![0usize; width + 1];
            for r in 0..rows {
                cuts.push(source.len());
                let row = (0..(1 << width))
                    .filter(|&i| i == 0 || ((i + r) * 13 % 17) <= r % 14)
                    .collect::<Vec<usize>>();
                for (l, c) in count.iter_mut().enumerate() {
                    *c += 1 + row.windows(2).filter(|p| p[0] >> l != p[1] >> l).count();
                }
                source.extend(row);
            }
            let starts = Bits::starts(source.len(), cuts.into_iter());
            assert_eq!(sizes(&source, &starts, width), count);
            let cost = |mask: u64| {
                let (mut total, mut high) = (0, width);
                for j in (0..width).rev().filter(|&j| j == 0 || (1 << j) & mask != 0) {
                    total += bytes(count[j], high - j);
                    high = j;
                }
                if mask == 0 {
                    total
                } else {
                    let top = (63 - mask.leading_zeros()) as usize;
                    total + EXTRA_BYTES + Excess::bytes(rows, count[0] - count[top])
                }
            };
            for single in [true, false] {
                let (price, answer) = quote(&count, single);
                assert_eq!(price, cost(answer));
                assert!(valid(width, answer));
                let expected = (0..1u64 << (width - 1))
                    .map(|m| m << 1)
                    .filter(|m| !single || m.count_ones() <= 1)
                    .map(cost)
                    .min();
                assert_eq!(Some(cost(answer)), expected);
            }
        }
        assert!(!valid(14, 1));
        assert!(!valid(14, 1 << 14));
        assert!(!valid(28, 1 << 7));
        assert!(valid(28, (1 << 8) | (1 << 4)));
    }
}
