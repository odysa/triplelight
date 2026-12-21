//! Dense ranks of legal (record count, lane-byte sum) pairs. Each
//! count has a contiguous block of possible sums. Invert the block
//! boundary with integer arithmetic, never floating-point estimates.
use super::super::ordinal_minimum;

pub(super) const LAST: u32 = 3_120_183_087;
const FALLBACK: u64 = states(LAST as u64) as u64;

// Number of distinct summaries of up to n records. The largest
// supported exact count fits five-byte positions, so only four cuts
// can contribute. Use the full formula for the boundary proof.
const fn states(n: u64) -> u128 {
    let n = n as u128;
    let mut total = 7 * n * (n + 1) / 2 + n + 1;
    let mut k = 1;
    while k < 8 {
        let d = n.saturating_sub(1u128 << (8 * k - 3));
        total -= d * (d + 1) / 2;
        k += 1;
    }
    total
}

const _: () = {
    let all = 1u128 << 64;
    let plain = 1u128 << 61;
    assert!(states(LAST as u64) + plain <= all);
    // Even if plain labels are needed only above the exact range,
    // one more exact count is impossible under the one-word contract.
    assert!(states(LAST as u64 + 1) + plain - (LAST as u128 + 1) > all);
};

fn start(n: u64) -> u64 {
    if n == 0 { 0 } else { states(n - 1) as u64 }
}

pub(super) fn plain(n: u64) -> u64 {
    debug_assert!((1..=1 << 61).contains(&n));
    FALLBACK + (n - 1)
}

pub(super) fn pack(n: u64, lanes: u64) -> u64 {
    debug_assert!(n <= LAST as u64);
    let min = ordinal_minimum(n, 0) as u64;
    if !(min..=8 * n).contains(&lanes) {
        return plain(n);
    }
    start(n) + (lanes - min)
}

// Each activated cut x subtracts (t-x)(t-x+1) from twice the
// cumulative count at t. The quadratic is increasing on its segment.
const CUTS: [(u128, u64); 4] = [
    (32, states(32) as u64),
    (8192, states(8192) as u64),
    (1 << 21, states(1 << 21) as u64),
    (1 << 29, states(1 << 29) as u64),
];

pub(super) fn count(word: u64) -> u64 {
    if word >= FALLBACK {
        return word - FALLBACK + 1;
    }
    if word == 0 {
        return 0;
    }
    // Solve a*t^2+b*t ≤ c for the last complete count block t.
    let (mut a, mut b, mut c) = (7u128, 9u128, 2 * word as u128 - 2);
    for (x, first) in CUTS {
        if word < first {
            break;
        }
        a -= 1;
        b += 2 * x - 1;
        c += x * (x - 1);
    }
    (((b * b + 4 * a * c).isqrt() - b) / (2 * a)) as u64 + 1
}

pub(super) fn lanes(word: u64, n: u64) -> Option<u64> {
    (word < FALLBACK).then(|| ordinal_minimum(n, 0) as u64 + (word - start(n)))
}
