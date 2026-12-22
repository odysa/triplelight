//! Reverse lexicographic distance inside one directory box. All keys
//! use query order. Distances decrease strictly, so dropping the count
//! of required later keys leaves a nonnegative nonincreasing sequence.
use super::{Meter, Retain, Triple};

#[derive(Clone, Copy)]
struct BoxCode {
    high: Triple,
    steps: [u64; 2],
    plan: Retain,
}

impl BoxCode {
    fn new(plan: Retain, low: Triple, high: Triple) -> Self {
        // Store the last digit rather than the size, which may be 2^64.
        let mut steps = [high[1] - low[1], high[2] - low[2]];
        if plan == Retain::Shift {
            steps = steps.map(|v| u64::from(u64::BITS - v.leading_zeros()));
        }
        Self { high, steps, plan }
    }

    fn adjusted(self) -> bool {
        matches!(self.plan, Retain::Slack | Retain::Shift)
    }

    fn digits(self, key: Triple) -> [u128; 3] {
        std::array::from_fn(|i| u128::from(self.high[i] - key[i]))
    }

    fn bound(self, key: Triple) -> Option<u128> {
        let [mut d, b, c] = self.digits(key);
        for (step, digit) in self.steps.into_iter().zip([b, c]) {
            let base = if self.plan == Retain::Shift {
                1u128 << step
            } else {
                u128::from(step) + 1
            };
            d = d.checked_mul(base)?.checked_add(digit)?;
        }
        Some(d)
    }

    fn distance(self, key: Triple) -> u128 {
        let [a, b, c] = self.digits(key);
        let [s, t] = self.steps;
        if self.plan == Retain::Shift {
            (((a << s) | b) << t) | c
        } else {
            (a * (u128::from(s) + 1) + b) * (u128::from(t) + 1) + c
        }
    }

    fn key(self, mut d: u128) -> Triple {
        let mut key = self.high;
        for i in [2, 1] {
            let step = self.steps[i - 1];
            if self.plan == Retain::Shift {
                key[i] -= (d & ((1u128 << step) - 1)) as u64;
                d >>= step;
            } else {
                let base = u128::from(step) + 1;
                key[i] -= (d % base) as u64;
                d /= base;
            }
        }
        key[0] -= d as u64;
        key
    }
}

pub(super) struct Run {
    code: BoxCode,
    width: usize,
    remaining: usize,
    data: Vec<u8>,
}

impl Run {
    pub(super) fn start(
        plan: Retain,
        low: Triple,
        high: Triple,
        first: Triple,
        followers: usize,
        meter: &mut Meter,
    ) -> Option<Self> {
        let code = BoxCode::new(plan, low, high);
        let top = if plan == Retain::Rectangle {
            low
        } else {
            first
        };
        let width = if followers == 0 {
            0
        } else if plan == Retain::Indexed {
            size_of::<Triple>()
        } else if let Some(mut bound) = code.bound(top) {
            if code.adjusted() {
                bound = bound.checked_sub(followers as u128)?;
            }
            (u128::BITS - bound.leading_zeros()).div_ceil(8) as usize
        } else {
            // The domain can be 192 bits. Keep the same one-pass
            // schedule and charge every byte of a raw follower.
            meter.overflow += 1;
            size_of::<Triple>()
        };
        let mut data = Vec::new();
        data.try_reserve_exact(width.checked_mul(followers)?).ok()?;
        meter.waits += 1;
        meter.widths[width] += followers as u64;
        Some(Self {
            code,
            width,
            remaining: followers + 1,
            data,
        })
    }

    pub(super) fn append(&mut self, key: Triple, later: usize, meter: &mut Meter) -> bool {
        if self.width == size_of::<Triple>() {
            for word in key {
                self.data.extend_from_slice(&word.to_le_bytes());
            }
        } else {
            // The caller verifies strict order and membership. Hence
            // this distance fits whenever the selected bound fits.
            let mut d = self.code.distance(key);
            if self.code.adjusted() {
                let Some(slack) = d.checked_sub(later as u128) else {
                    return false;
                };
                d = slack;
            }
            self.data.extend_from_slice(&d.to_le_bytes()[..self.width]);
        }
        meter.writes += self.width as u64;
        true
    }

    pub(super) fn advance(&mut self, meter: &mut Meter) -> Option<Triple> {
        self.remaining -= 1;
        if self.remaining == 0 {
            return None;
        }
        let at = self.data.len() - self.remaining * self.width;
        let bytes = &self.data[at..at + self.width];
        meter.reads += self.width as u64;
        Some(if self.width == size_of::<Triple>() {
            std::array::from_fn(|i| u64::from_le_bytes(bytes[8 * i..8 * i + 8].try_into().unwrap()))
        } else {
            let mut digits = [0; 16];
            digits[..self.width].copy_from_slice(bytes);
            let mut d = u128::from_le_bytes(digits);
            if self.code.adjusted() {
                d += (self.remaining - 1) as u128;
            }
            self.code.key(d)
        })
    }

    pub(super) fn charge(&self) -> (usize, usize) {
        debug_assert!(self.data.len() >= self.width * (self.remaining - 1));
        (self.remaining, self.data.capacity())
    }
}
