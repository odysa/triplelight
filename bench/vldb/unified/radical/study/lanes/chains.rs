//! Invariant adjacent intervals, discovered in increasing order of
//! cycle minimum. Eligible successive cycles are translates by one.
use super::{invalid, marks};
use std::io;

#[derive(Clone, Copy)]
pub(super) struct Chain {
    pub origin: usize,
    pub period: usize,
    pub width: usize,
}

pub(super) struct Census {
    count: usize,
    period_sum: usize,
    lanes: usize,
    marked: usize,
    divisor: usize,
    reads: u64,
}

fn gcd(mut a: usize, mut b: usize) -> usize {
    while b != 0 {
        (a, b) = (b, a % b);
    }
    a
}

impl Census {
    pub fn discover(p: &[u32]) -> io::Result<(Self, Vec<Chain>)> {
        let n = p.len();
        let mut seen = vec![0u64; n.div_ceil(64)];
        let mut groups: Vec<Chain> = Vec::new();
        let (mut lanes, mut period_sum, mut marked, mut reads) = (0, 0, 0, 0);
        let mut follows = false;
        for x in 0..n {
            let mut at = x;
            let mut period = 0;
            let mut adjacent = true;
            loop {
                if at >= n {
                    return Err(invalid("permutation target outside domain"));
                }
                let bit = 1u64 << (at % 64);
                if seen[at / 64] & bit != 0 {
                    if at != x {
                        return Err(invalid("permutation collision"));
                    }
                    break;
                }
                seen[at / 64] |= bit;
                period += 1;
                let next = p[at] as usize;
                reads += 4;
                if adjacent {
                    if at + 1 == n {
                        adjacent = false;
                    } else {
                        reads += 4;
                        adjacent = p[at + 1] as usize == next + 1;
                    }
                }
                at = next;
            }
            if period == 0 {
                continue;
            }
            lanes += 1;
            marked += marks(period);
            if follows {
                let family = groups.last_mut().unwrap();
                assert_eq!(x, family.origin + family.width);
                assert_eq!(period, family.period);
                family.width += 1;
            } else {
                groups.push(Chain {
                    origin: x,
                    period,
                    width: 1,
                });
                period_sum += period;
            }
            follows = adjacent;
        }
        let divisor = groups.iter().fold(0, |d, c| gcd(d, c.width)).max(1);
        Ok((
            Self {
                count: groups.len(),
                period_sum,
                lanes,
                marked,
                divisor,
                reads,
            },
            groups,
        ))
    }
    pub fn width(&self) -> usize {
        self.divisor
    }
    pub fn marked(&self) -> bool {
        self.marked != 0
    }
    pub fn report(&self) -> [u64; 5] {
        [
            self.lanes as u64,
            self.count as u64,
            self.period_sum as u64,
            self.marked as u64,
            self.reads,
        ]
    }
}
