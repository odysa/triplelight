//! Independent interval oracle over the two comparison paths.
//! Count gaps explicitly. No dyadic or tree-construction routine is used.

use std::io::{self, Write};

fn price(n: usize, x: usize) -> i16 {
    // Equal queries are odd, gap queries even.
    if x <= 1 {
        return 1;
    }
    if x >= 2 * n - 1 {
        return 2;
    }
    let (mut left, mut right, mut comparisons) = (1, n - 1, 2);
    while left < right {
        let pivot = left + (right - left) / 2;
        comparisons += 1;
        match x.cmp(&(2 * pivot + 1)) {
            std::cmp::Ordering::Less => right = pivot,
            std::cmp::Ordering::Greater => left = pivot + 1,
            std::cmp::Ordering::Equal => break,
        }
    }
    comparisons
}

fn feasible(n: usize, m: usize, anchored: bool, a: i16, b: i16) -> bool {
    let charge = if anchored { 2 } else { 0 };
    let answer = |x| (price(n, x + 2 * (n - m)) + a).min(price(m, x) + b) - charge;
    let lo = usize::from(anchored);
    let hi = m - lo;
    let mut deadline = [0i16; 128];
    let mut slack = [[0i16; 129]; 129];
    // Maximum remaining slack against all required costs on [i,j).
    for i in (lo..=hi).rev() {
        slack[i][i] = answer(2 * i);
        if i < hi {
            deadline[i] = answer(2 * i + 1);
        }
        for j in i + 1..=hi {
            let mut maximum = i16::MIN;
            for pivot in i..j {
                let gain = deadline[pivot]
                    .min(slack[i][pivot])
                    .min(slack[pivot + 1][j]);
                maximum = maximum.max(gain - 1);
            }
            slack[i][j] = maximum;
        }
    }
    slack[lo][hi] >= 0
}

fn main() {
    let mut out = Vec::new();
    for n in 3..=128 {
        for m in 3..=n {
            for protected in [false, true] {
                for anchored in [false, true] {
                    let answer = (0..=8)
                        .find(|&cost| {
                            feasible(n, m, anchored, if protected { 0 } else { cost }, cost)
                        })
                        .expect("midpoint upper bound");
                    out.push(answer as u8);
                }
            }
        }
    }
    io::stdout().write_all(&out).unwrap();
}
