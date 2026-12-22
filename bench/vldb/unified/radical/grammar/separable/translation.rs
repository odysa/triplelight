//! Choose a nonwrapping additive base and a bit mask of projected deltas.
//! The optimizer sees one role and keeps at most 130 cost breakpoints.
use super::{prefix, Encoding};

pub(super) fn width(x: u64) -> u8 {
    (64 - x.leading_zeros()) as u8
}
pub(super) fn packed(bits: u8, runs: u32) -> usize {
    (bits as usize * runs as usize).div_ceil(8)
}

#[derive(Default)]
pub(super) struct Effort {
    roles: u64,
    runs: u64,
    anchors: u64,
    comparisons: u64,
    searches: u64,
    events: u64,
    high_water: usize,
    narrower: u64,
    chosen: u64,
    saved: usize,
    beyond_anchors: usize,
}

impl Effort {
    pub fn describe(&self) {
        if self.roles != 0 {
            println!("translation roles={} runs={} anchors={} comparisons={} searches={} events={} high_water={} narrower={} chosen={} saved={} beyond_anchors={}",
                self.roles,self.runs,self.anchors,self.comparisons,self.searches,self.events,self.high_water,
                self.narrower,self.chosen,self.saved,self.beyond_anchors);
        }
    }
}

fn used(xs: &[u64], base: u64) -> u64 {
    xs.iter().fold(0, |v, &x| v | (x - base))
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
struct Choice {
    bits: u8,
    shift: u64,
}
impl Choice {
    const FAIL: Self = Self { bits: 65, shift: 0 };
    const ZERO: Self = Self { bits: 0, shift: 0 };

    fn at(xs: &[u64], min: u64, base: u64) -> Self {
        Self {
            bits: used(xs, base).count_ones() as u8,
            shift: min - base,
        }
    }
    fn add(self, bit: u64, paid: bool) -> Self {
        if self == Self::FAIL {
            return self;
        }
        Self {
            bits: self.bits + u8::from(paid),
            shift: self.shift | bit,
        }
    }
}

#[derive(Clone, Copy)]
struct Event {
    at: u64,
    best: Choice,
}

struct Steps {
    points: [Event; 130],
    size: usize,
}

impl Steps {
    fn empty() -> Self {
        Self {
            points: [Event {
                at: 0,
                best: Choice::ZERO,
            }; 130],
            size: 0,
        }
    }
    fn append(&mut self, at: u64, best: Choice) {
        if self.size == 0 || self.points[self.size - 1].best != best {
            self.points[self.size] = Event { at, best };
            self.size += 1;
        }
    }
    fn value(&self, offset: u64, t: u64, pos: &mut usize, next: &mut u64) -> Choice {
        while *pos + 1 < self.size {
            let point = self.points[*pos + 1];
            if point.at > offset + t {
                *next = (*next).min(point.at - offset);
                break;
            }
            *pos += 1;
        }
        self.points[*pos].best
    }

    fn fold(&self, out: &mut Self, unit: u64, (lo, hi): (u64, u64), effort: &mut Effort) {
        let (mut off, mut on, mut t) = (0, 0, 0);
        out.size = 0;
        while t < unit {
            let mut next = unit;
            let zero = self
                .value(0, t, &mut off, &mut next)
                .add(0, t < lo || t >= hi);
            let one = self.value(unit, t, &mut on, &mut next).add(unit, true);
            out.append(t, zero.min(one));
            if lo > t {
                next = next.min(lo);
            }
            if hi > t {
                next = next.min(hi);
            }
            effort.events += 1;
            t = next;
        }
        debug_assert!(out.size <= self.size + 2);
        effort.high_water = effort.high_water.max(out.size);
    }
}

/// A clear minimum bit at level j also clears all other residuals at
/// that level precisely on the returned interval of lower shift digits.
fn interval(xs: &[u64], min: u64, unit: u64, effort: &mut Effort) -> (u64, u64) {
    let (mut lo, mut hi) = (0, unit);
    for x in xs {
        let d = x - min;
        let carry = unit - (d & (unit - 1));
        effort.comparisons += 1;
        if d & unit == 0 {
            hi = hi.min(carry);
        } else {
            lo = lo.max(carry);
        }
        if lo >= hi {
            return (0, 0);
        }
    }
    (lo, hi)
}

fn optimum(xs: &[u64], min: u64, effort: &mut Effort) -> Choice {
    let (mut a, mut b) = (Steps::empty(), Steps::empty());
    let (mut current, mut next) = (&mut a, &mut b);
    current.append(0, Choice::ZERO);
    if min < u64::MAX {
        current.append(min + 1, Choice::FAIL);
    }
    effort.searches += 1;
    for level in (0..64).rev() {
        let unit = 1 << level;
        let window = interval(xs, min, unit, effort);
        current.fold(next, unit, window, effort);
        std::mem::swap(&mut current, &mut next);
    }
    debug_assert_eq!(current.size, 1);
    current.points[0].best
}

#[derive(Clone, Copy)]
pub(super) struct Projection {
    base: u64,
    mask: u64,
    sparse: bool,
}
impl Projection {
    pub fn choose(xs: &[u64], runs: u32, mode: Encoding, effort: &mut Effort) -> Self {
        let min = *xs.iter().min().unwrap();
        let span = width(xs.iter().max().unwrap() - min);
        let plain = Self::dense(min, span);
        if mode == Encoding::Frame {
            return plain;
        }
        effort.roles += 1;
        effort.runs += runs as u64;
        let original = packed(span, runs);
        if original <= 8 + packed(1, runs) {
            return plain;
        }
        effort.anchors += 1;
        let shared = xs.iter().fold(u64::MAX, |x, &y| x & y);
        let cheap = Choice::at(xs, min, min).min(Choice::at(xs, min, shared));
        let best = if mode == Encoding::Optimal {
            optimum(xs, min, effort)
        } else {
            cheap
        };
        debug_assert!(best <= cheap);
        effort.narrower += u64::from(best.bits < cheap.bits);
        let proposed = 8 + packed(best.bits, runs);
        if proposed >= original {
            return plain;
        }
        effort.chosen += 1;
        effort.saved += original - proposed;
        effort.beyond_anchors += original.min(8 + packed(cheap.bits, runs)) - proposed;
        let base = min - best.shift;
        let mask = used(xs, base);
        debug_assert_eq!(mask.count_ones(), best.bits as u32);
        Self::sparse(base, mask)
    }
    pub fn dense(base: u64, bits: u8) -> Self {
        Self {
            base,
            mask: prefix(bits as usize),
            sparse: false,
        }
    }
    pub fn sparse(base: u64, mask: u64) -> Self {
        Self {
            base,
            mask,
            sparse: true,
        }
    }
    pub fn bits(self) -> u8 {
        self.mask.count_ones() as u8
    }
    pub fn field(self) -> u8 {
        self.bits() + 64 * u8::from(self.sparse)
    }
    pub fn base(self) -> u64 {
        self.base
    }
    pub fn mask(self) -> Option<u64> {
        self.sparse.then_some(self.mask)
    }
    pub fn upper(self) -> u64 {
        self.base.saturating_add(self.mask)
    }

    fn project(self, delta: u64) -> u64 {
        if !self.sparse {
            return delta;
        }
        let (mut left, mut answer, mut used) = (self.mask, 0, 0);
        while left != 0 {
            let offset = left.trailing_zeros();
            let run = (left >> offset).trailing_ones();
            let fragment = prefix(run as usize);
            answer |= ((delta >> offset) & fragment) << used;
            left &= !(fragment << offset);
            used += run;
        }
        answer
    }
    pub fn encode(self, value: u64) -> u64 {
        let delta = value - self.base;
        debug_assert_eq!(delta & !self.mask, 0);
        self.project(delta)
    }
    pub fn deposit(self, mut code: u64) -> u64 {
        if !self.sparse {
            return code;
        }
        let (mut left, mut value) = (self.mask, 0);
        while left != 0 {
            let offset = left.trailing_zeros();
            let run = (left >> offset).trailing_ones();
            let fragment = prefix(run as usize);
            value |= (code & fragment) << offset;
            left &= !(fragment << offset);
            code >>= run;
        }
        value
    }
    /// Return a dense upper cut plus equality flag. If the target
    /// crosses a missing position, every lower dense bit is free.
    pub fn predecessor(self, value: u64) -> (u64, bool) {
        let delta = value - self.base;
        let missing = delta & !self.mask;
        (
            self.project(delta | prefix(width(missing) as usize)),
            missing == 0,
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exhaustive_translation() {
        let mut effort = Effort::default();
        for set in 1u32..1 << 16 {
            let xs: Vec<u64> = (0..16).filter(|i| set & (1 << i) != 0).collect();
            let found = optimum(&xs, xs[0], &mut effort);
            let expected = (0..=xs[0])
                .map(|b| Choice::at(&xs, xs[0], b))
                .min()
                .unwrap();
            assert!(found == expected);
        }
        for gap in 3..=63 {
            let a = 1u64 << gap;
            let xs = [a, a + (a - 1)];
            let plan = optimum(&xs, a, &mut effort);
            assert_eq!((plan.bits, plan.shift), (2, 1));
        }
    }

    #[test]
    fn dense_thresholds() {
        for mask in 1u64..256 {
            let p = Projection::sparse(11, mask);
            let numbers: Vec<_> = (0..1 << p.bits())
                .map(|code| {
                    let n = p.base() + p.deposit(code);
                    assert_eq!(p.encode(n), code);
                    n
                })
                .collect();
            for t in 11..=266 {
                let (row, exact) = p.predecessor(t);
                assert_eq!(row + 1, numbers.partition_point(|&x| x <= t) as u64);
                assert_eq!(
                    row + u64::from(!exact),
                    numbers.partition_point(|&x| x < t) as u64
                );
            }
        }
    }
}
