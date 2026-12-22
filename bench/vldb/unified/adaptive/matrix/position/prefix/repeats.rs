//! One stored displacement per run of equal carrier labels. The number
//! of skipped slots also determines the short-read prefix cost. Keep
//! only its residue modulo the word period for a byte price or modulo
//! the number of counts fitting the smallest body for a size floor.
use super::{arrange, literal, Choice, Layer, Layout, Pieces, Prices, SCALE};

const INFINITY: i64 = 1 << 55;

impl Prices {
    /// Work in bits to recover the exact word charge at termination.
    /// The low digit still counts unweighted native intervals.
    fn bits(major: usize, prices: [u16; 4]) -> Self {
        let rates = Self::new(major, prices);
        Self {
            native: 8 * (rates.native - 1) + 1,
            reverse: 8 * rates.reverse,
            peer: 8 * rates.peer,
            carrier: 8 * rates.carrier,
        }
    }
}

impl Layer {
    /// Seed only residue zero for the first peer. Thereafter every
    /// layer receives strict boundary transitions from itself and
    /// equal boundary transitions from its predecessor.
    fn connect_period(layers: &mut [Self], old: &[u8], new: &[u8], rates: &Prices, period: usize) {
        if old.is_empty() {
            for layer in &mut layers[1..] {
                layer.input.fill(INFINITY);
            }
            return;
        }
        for layer in layers.iter_mut() {
            layer.unequal(old, new, rates);
        }
        for (k, u) in matches(old, new) {
            let bonus = rates.reverse
                + rates.carrier
                + rates.native * i64::from(k + 1 == old.len() && u == 0);
            for r in 0..layers.len() {
                let choice = (layers[r].cost[k] - bonus, k);
                if let Some(target) = layers.get_mut((r + 1) % period) {
                    target.enter(u, choice);
                }
            }
        }
    }

    fn enter(&mut self, u: usize, choice: Choice) {
        if choice < (self.input[u], usize::from(self.previous[u])) {
            self.input[u] = choice.0;
            self.previous[u] = choice.1 as u8;
        }
    }

    /// Strict in both directions. Including equality here as well as
    /// in the advancing transition would invent a second physical size.
    fn unequal(&mut self, old: &[u8], new: &[u8], rates: &Prices) {
        let mut best = (INFINITY, 0);
        let mut k = old.len();
        for (u, &x) in new.iter().enumerate().rev() {
            while k > 0 && old[k - 1] > x {
                k -= 1;
                best = best.min((self.cost[k], k));
            }
            self.input[u] = best.0;
            self.previous[u] = best.1 as u8;
        }
        best = (INFINITY, 0);
        k = 0;
        for (u, &x) in new.iter().enumerate() {
            while k < old.len() && old[k] < x {
                best = best.min((self.cost[k] - rates.reverse, k));
                k += 1;
            }
            self.enter(u, best);
        }
        let last = old.len() - 1;
        if old[last] != new[0] {
            self.enter(
                0,
                (self.cost[last] - rates.boundary(old[last], new[0]), last),
            );
        }
    }
}

fn matches<'a>(old: &'a [u8], new: &'a [u8]) -> impl Iterator<Item = (usize, usize)> + 'a {
    let mut k = 0;
    new.iter().enumerate().filter_map(move |(u, &x)| {
        while k < old.len() && old[k] < x {
            k += 1;
        }
        (old.get(k) == Some(&x)).then_some((k, u))
    })
}

/// A pair of adjacent lists with empty intersection can never
/// coalesce. Every distinct carrier must still have one literal.
fn upper_bound(xs: &[u8], ends: &[usize]) -> usize {
    let mut seen = [0u64; 4];
    for &x in xs {
        seen[usize::from(x / 64)] |= 1u64 << (x % 64);
    }
    let distinct = seen
        .into_iter()
        .map(|word| word.count_ones() as usize)
        .sum::<usize>();
    let adjacent = ends
        .windows(3)
        .filter(|w| matches(&xs[w[0]..w[1]], &xs[w[1]..w[2]]).next().is_some())
        .count();
    adjacent.min(xs.len() - distinct)
}

/// Solve over all admissible orders and both storage forms. Ownership
/// and the physical displacement width have already been selected.
pub(in crate::adaptive::matrix::position) fn choose(
    xs: &mut [u8],
    ends: &[usize],
    major: usize,
    prices: [u16; 4],
    fee: u16,
    width: usize,
) -> (Layout, bool) {
    let mut rates = Prices::bits(major, prices);
    let n = xs.len();
    let words = |k: usize| 8 * (k * width).div_ceil(64);
    let mask = (n - 1).div_ceil(8);
    let bound = upper_bound(xs, ends);
    if fee == 0 || mask + words(n - bound) >= words(n) {
        return (literal(xs, ends, &rates, false).0, false);
    }
    let bit = i64::from(fee) * SCALE;
    let mut copy = xs.to_vec();
    let (plain, base) = literal(&mut copy, ends, &rates, false);
    let ordinary = base + bit * (8 * words(n)) as i64;
    rates.carrier += bit * width as i64;

    let period = 64usize >> width.trailing_zeros();
    // The reward already includes the omitted displacements. At the
    // end restore the original n widths and the exact final padding.
    let score = |cost, r| {
        let pad = (64 - (n - r) * width % 64) % 64;
        cost + bit * (n * width + 8 * mask + pad) as i64
    };
    if let Some(layout) = order(xs, ends, &rates, period, bound, score, ordinary) {
        (layout, true)
    } else {
        xs.copy_from_slice(&copy);
        (plain, false)
    }
}

/// All optimal prefixes can end on any letter of the last list
/// except at most one. Retain only that exclusion and the count.
pub(in crate::adaptive::matrix::position) fn maximum(xs: &[u8], ends: &[usize]) -> u8 {
    let mut count = 0;
    let mut excluded = None;
    for w in ends.windows(3) {
        let old = &xs[w[0]..w[1]];
        let new = &xs[w[1]..w[2]];
        let mut joins = matches(old, new).filter(|&(k, _)| Some(k) != excluded);
        let first = joins.next();
        count += u8::from(first.is_some());
        excluded = if new.len() > 1 && joins.next().is_none() {
            first.map(|(_, pos)| pos)
        } else {
            None
        };
    }
    count
}

/// Size of the best body, and the tolerance in number of copies
/// while keeping its last word. Prefer the ordinary form on ties.
pub(in crate::adaptive::matrix::position) fn floor(
    n: usize,
    width: usize,
    bound: u8,
) -> (usize, Option<usize>) {
    let literals = n - usize::from(bound);
    let bits = 64 * (literals * width).div_ceil(64);
    let plain = 8 * (n * width).div_ceil(64);
    let short = (n - 1).div_ceil(8) + bits / 8;
    if short < plain {
        (short, Some(bits / width - literals))
    } else {
        (plain, None)
    }
}

/// Minimize navigation at the cheapest byte count. A count deficit
/// above the tolerance can never help, even if it shares a residue
/// with a useful count, because the deficit is the high digit.
pub(in crate::adaptive::matrix::position) fn cheapest(
    xs: &mut [u8],
    ends: &[usize],
    major: usize,
    prices: [u16; 4],
    width: usize,
    bound: u8,
    maximize: bool,
) -> (Layout, bool) {
    let mut rates = Prices::new(major, prices);
    let n = xs.len();
    let Some(tolerance) = floor(n, width, bound).1 else {
        return (literal(xs, ends, &rates, false).0, false);
    };
    let period = if maximize { 1 } else { tolerance + 1 };
    let peers = (ends.len() - 1) as i64;
    let common = rates.native + rates.reverse + rates.peer;
    let origin = peers * common + n as i64 * rates.carrier;
    let radix = 1 + n as i64 * (common + rates.carrier);
    rates.carrier += radix;
    let score = |cost: i64, _| {
        let total = cost + origin + i64::from(bound) * radix;
        debug_assert!(total >= 0);
        if total < period as i64 * radix {
            total % radix
        } else {
            INFINITY
        }
    };
    let layout = order(
        xs,
        ends,
        &rates,
        period,
        usize::from(bound),
        score,
        INFINITY,
    )
    .expect("maximum repeat count has a witness");
    (layout, true)
}

/// The caller supplies the period and converts the final high-digit
/// costs into comparable scores. Each selected path needs only its
/// endpoints to restore the previous residue during backtracking.
fn order(
    xs: &mut [u8],
    ends: &[usize],
    rates: &Prices,
    period: usize,
    bound: usize,
    score: impl Fn(i64, usize) -> i64,
    limit: i64,
) -> Option<Layout> {
    let n = xs.len();
    let states = (bound + 1).min(period);
    let d = ends.windows(2).map(|w| w[1] - w[0]).max().unwrap();
    let mut layers: Vec<_> = (0..states).map(|_| Layer::new(d)).collect();
    let mut witness = vec![[0u8; 2]; n * states];
    let mut start = 0;
    for w in ends.windows(2) {
        Layer::connect_period(
            &mut layers,
            &xs[start..w[0]],
            &xs[w[0]..w[1]],
            rates,
            period,
        );
        for (layer, plan) in layers.iter_mut().zip(witness.chunks_exact_mut(n)) {
            layer.solve(&mut plan[w[0]..w[1]], rates, Pieces::Four);
        }
        start = w[0];
    }
    let (best, mut v, mut r) = layers
        .iter()
        .enumerate()
        .map(|(r, layer)| {
            let (cost, v) = layer.winner(n - start);
            (score(cost, r), v, r)
        })
        .min()
        .unwrap();
    if best >= limit {
        return None;
    }
    let mut layout = Layout::Ascending;
    for j in (0..ends.len() - 1).rev() {
        let at = ends[j];
        let [u, previous] = witness[r * n + at + v].map(usize::from);
        // Neither peer has been permuted yet, so equality reconstructs
        // the predecessor residue without a third byte in the witness.
        if j != 0 && xs[ends[j - 1] + previous] == xs[at + u] {
            r = (r + period - 1) % period;
        }
        layout = layout.max(arrange(&mut xs[at..ends[j + 1]], u, v));
        v = previous;
    }
    debug_assert_eq!(r, 0);
    Some(layout)
}
