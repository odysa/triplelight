//! Reuse negative information from the monotone PSO scan.
//!
//! A rank with an outgoing edge from only one arm may omit the other
//! arm at every successor lookup. Unknown is always safe. This summary
//! must never decide membership, edge order or the output order.
use super::BLOCK;

const LOW: u32 = 7;
const SUFFIX: u64 = 1 << 56;
const RESIDUES: u64 = SUFFIX | (1 << 55);
const GROUPS: u64 = RESIDUES | (1 << 54);
const INTERLEAVE: u64 = 1 << 52;
const SINGLE_BITS: u64 = 0x5555_5555_5555_5555;
const POWERS: [u64; 36] = {
    let mut p = [1; 36];
    let mut i = 1;
    while i < 36 {
        p[i] = 3 * p[i - 1];
        i += 1;
    }
    p
};

const _: () = assert!(BLOCK == 129 && 6 * POWERS[32] < (1 << 54) && POWERS[35] < (1 << 57));

/// A singleton is a proof that the other arm is absent. A hit
/// alone is insufficient: both predicates may be present.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(in super::super) enum Route {
    #[default]
    Either = 0,
    Left = 1,
    Right = 2,
}

impl Route {
    fn from_digit(digit: u64) -> Self {
        match digit {
            1 => Self::Left,
            2 => Self::Right,
            _ => Self::Either,
        }
    }

    fn possibilities(self) -> u64 {
        match self {
            Self::Left => 1,
            Self::Right => 2,
            Self::Either => 3,
        }
    }
}

/// The seven-bit width and its proof share a single directory word.
/// Non-routed scans never inspect the upper bits.
#[derive(Clone, Copy)]
pub(super) struct Header(u64);

impl Header {
    pub(super) fn width(self) -> usize {
        (self.0 & ((1 << LOW) - 1)) as usize
    }

    pub(super) fn route(self, lane: usize, n: usize) -> Route {
        debug_assert!(lane < n && n <= BLOCK);
        let code = self.0 >> LOW;
        if n <= 35 {
            return Route::from_digit(code / POWERS[lane] % 3);
        }
        // A leading 0 or 10 stores an exact binary prefix or suffix.
        if code < SUFFIX {
            return sign(code, lane, 56);
        }
        if code < RESIDUES {
            return sign(code, n - 1 - lane, 55);
        }
        if code < GROUPS {
            // The four residue classes have lengths 33,32,32,32.
            // Class zero uses three selectors for its last trit.
            let value = code - RESIDUES;
            let id = value / POWERS[32];
            let class = id.saturating_sub(2) as usize;
            if lane % 4 != class {
                return Route::Either;
            }
            return Route::from_digit(value / POWERS[lane / 4] % 3);
        }
        let index = if code & INTERLEAVE == 0 {
            lane / 5
        } else {
            lane % 26
        };
        Route::from_digit(code >> (2 * index) & 3)
    }
}

fn sign(code: u64, pos: usize, width: usize) -> Route {
    if pos >= width {
        Route::Either
    } else if code & (1 << pos) == 0 {
        Route::Left
    } else {
        Route::Right
    }
}

/// One transient accumulator, with no new heap allocation per block
/// or per rank. Compare the number of *positions* with a certificate.
/// A probe that already stops at the first arm may save no physical work.
#[derive(Default)]
pub(super) struct Builder {
    short: u64,
    prefix: u64,
    suffix: u64,
    first_unknown: Option<usize>,
    run: usize,
    classes: [u64; 4],
    hits: [u8; 4],
    consecutive: u64,
    striped: u64,
}

impl Builder {
    pub(super) fn push(&mut self, lane: usize, route: Route) {
        let digit = route as u64;
        let class = lane % 4;
        if lane < 35 {
            self.short += digit * POWERS[lane];
        }
        if route == Route::Either {
            self.first_unknown.get_or_insert(lane);
            self.run = 0;
        } else {
            self.run += 1;
            self.hits[class] += 1;
        }
        let right = u64::from(route == Route::Right);
        if lane < 56 {
            self.prefix |= right << lane;
        }
        self.suffix = (self.suffix << 1) | right;
        self.classes[class] += digit * POWERS[lane / 4];
        self.consecutive |= route.possibilities() << (2 * (lane / 5));
        self.striped |= route.possibilities() << (2 * (lane % 26));
    }

    pub(super) fn finish(self, width: usize, n: usize) -> Header {
        debug_assert!(width <= 64 && (1..=BLOCK).contains(&n));
        Header((self.encode(n) << LOW) | width as u64)
    }

    fn encode(self, n: usize) -> u64 {
        if n <= 35 {
            return self.short;
        }
        // An empty builder represents an untracked block.
        if self.consecutive == 0 {
            return GROUPS;
        }
        let mut best = grouped(self.consecutive, n);
        let other = interleaved(self.striped, n);
        if other.0 > best.0 {
            best = other;
        }
        if best.0 == n {
            return best.1;
        }
        if self.first_unknown.is_none_or(|i| i >= 56) && n.min(56) > best.0 {
            best = (n.min(56), self.prefix);
        }
        if self.run >= 55 && best.0 < 55 {
            best = (55, SUFFIX | (self.suffix & ((1 << 55) - 1)));
        }
        for (class, count) in self.hits.iter().copied().enumerate() {
            let score = usize::from(count);
            if score > best.0 {
                let tag = if class == 0 { 0 } else { class as u64 + 2 };
                best = (score, RESIDUES + tag * POWERS[32] + self.classes[class]);
            }
        }
        best.1
    }
}

// OR preserves an absent-arm certificate only when the whole group
// agrees. One bit per agreeing group weights both full and partial groups.
fn singletons(bits: u64) -> u64 {
    (bits ^ (bits >> 1)) & SINGLE_BITS
}

fn grouped(bits: u64, n: usize) -> (usize, u64) {
    let ones = singletons(bits);
    let mut score = ones.count_ones() as usize * 5;
    if !n.is_multiple_of(5) && ones >> (2 * (n / 5)) != 0 {
        score -= 5 - n % 5;
    }
    (score, GROUPS | bits)
}

fn interleaved(bits: u64, n: usize) -> (usize, u64) {
    let ones = singletons(bits);
    let extra = (1 << (2 * (n % 26))) - 1;
    let score = ones.count_ones() as usize * (n / 26) + (ones & extra).count_ones() as usize;
    (score, GROUPS | INTERLEAVE | bits)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn check(routes: &[Route], width: usize) -> usize {
        let n = routes.len();
        let mut builder = Builder::default();
        for (i, &r) in routes.iter().enumerate() {
            builder.push(i, r);
        }
        let h = builder.finish(width, n);
        assert_eq!(width, h.width());
        let mut known = 0usize;
        let mut retained = 0usize;
        for (i, &r) in routes.iter().enumerate() {
            let got = h.route(i, n);
            assert!(
                got == Route::Either || got == r,
                "{i}/{n}: {got:?} for {r:?}"
            );
            retained += usize::from(got != Route::Either);
            known += usize::from(r != Route::Either);
        }
        assert!(retained >= known.div_ceil(4));
        if n <= 35 {
            assert_eq!(retained, known);
        }
        if n == BLOCK && n - known <= 1 {
            assert!(retained >= 56 - (n - known));
        }
        retained
    }

    #[test]
    fn ternary_tails_and_every_partial_block_preserve_the_width() {
        assert_eq!(size_of::<Header>(), size_of::<u64>());
        let mut choices = [Route::Either; BLOCK];
        for n in 1..=9 {
            for mut value in 0..POWERS[n] {
                for r in &mut choices[..n] {
                    *r = Route::from_digit(value % 3);
                    value /= 3;
                }
                check(&choices[..n], n);
            }
        }
        let mut seed = 37u64;
        for n in 1..=BLOCK {
            for width in 0..=64 {
                for r in &mut choices[..n] {
                    seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
                    *r = Route::from_digit((seed >> 23) % 3);
                }
                check(&choices[..n], width);
                let empty = Builder::default().finish(width, n);
                assert!((0..n).all(|i| empty.route(i, n) == Route::Either));
            }
        }
    }

    #[test]
    fn decisive_prefix_suffix_and_mixed_arms() {
        // The 3-period word defeats both groups of five and stride 26.
        let mut routes: [Route; BLOCK] = std::array::from_fn(|i| {
            if i % 3 == 0 {
                Route::Left
            } else {
                Route::Right
            }
        });
        assert_eq!(check(&routes, 64), 56);
        for i in 0..BLOCK {
            let saved = routes[i];
            routes[i] = Route::Either;
            assert_eq!(check(&routes, 7), if i < 56 { 55 } else { 56 });
            routes[i] = saved;
        }
        for class in 0..4 {
            for (i, r) in routes.iter_mut().enumerate() {
                *r = if i % 4 != class {
                    Route::Either
                } else if i % 8 < 4 {
                    Route::Right
                } else {
                    Route::Left
                };
            }
            assert_eq!(check(&routes, 0), if class == 0 { 33 } else { 32 });
        }
        // A pure alternating block preserves every decision under stride 26.
        for (i, r) in routes.iter_mut().enumerate() {
            *r = if i.is_multiple_of(2) {
                Route::Left
            } else {
                Route::Right
            };
        }
        assert_eq!(check(&routes, 1), BLOCK);
        routes.fill(Route::Either);
        assert_eq!(check(&routes, 2), 0);
    }
}
