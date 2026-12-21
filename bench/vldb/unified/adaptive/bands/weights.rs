//! A query interval has one nonnegative endpoint weight. Disjoint
//! intervals sharing a word can be scored with one row projection.
//! Store only the bit differences from the first interval's weight.
use crate::contract::Work;

#[derive(Default)]
pub(super) struct Weights {
    base: u64,
    changed: u64,
    planes: Vec<u64>,
}

impl Weights {
    pub(super) fn first(&mut self, value: u64) {
        debug_assert_eq!(self.changed, 0);
        self.base = value;
    }

    pub(super) fn mark(&mut self, bits: u64, value: u64, w: &mut Work) {
        let mut delta = self.base ^ value;
        let used = (64 - delta.leading_zeros()) as usize;
        if self.planes.len() < used {
            self.planes.resize(used, 0);
        }
        w.buffered += u64::from((delta & !self.changed).count_ones());
        self.changed |= delta;
        while delta != 0 {
            self.planes[delta.trailing_zeros() as usize] |= bits;
            delta &= delta - 1;
        }
    }

    pub(super) fn sum(&mut self, matched: u64) -> u128 {
        let mut count = u128::from(matched.count_ones()) * u128::from(self.base);
        while self.changed != 0 {
            let k = self.changed.trailing_zeros();
            let mask = std::mem::take(&mut self.planes[k as usize]);
            let delta = u128::from((matched & mask).count_ones()) << k;
            if self.base >> k & 1 == 0 {
                count += delta;
            } else {
                count -= delta;
            }
            self.changed &= self.changed - 1;
        }
        count
    }
}

#[test]
fn arbitrary_weights_do_not_leak_across_rounded_words() {
    let mut w = Work::default();
    let mut marks = Weights::default();
    let mut seed = 9713u64;
    let mut random = || {
        seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
        seed ^ (seed >> 29)
    };
    for n in 1..=64 {
        for _ in 0..128 {
            let mut expected = 0;
            let chosen = random() & (u64::MAX >> (64 - n));
            for i in 0..n {
                let value = match i % 4 {
                    0 => u64::MAX,
                    1 => 0,
                    _ => random(),
                };
                if i == 0 {
                    marks.first(value);
                } else {
                    marks.mark(1 << i, value, &mut w);
                }
                if chosen >> i & 1 != 0 {
                    expected += u128::from(value);
                }
            }
            assert_eq!(marks.sum(chosen), expected);
        }
    }
}
