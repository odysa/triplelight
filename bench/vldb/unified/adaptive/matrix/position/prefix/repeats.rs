//! One stored displacement per run of equal carrier labels. The number
//! of skipped slots also determines the short-read prefix cost. Keep
//! only its residue modulo the word-alignment period.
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
            &rates,
            period,
        );
        for (layer, plan) in layers.iter_mut().zip(witness.chunks_exact_mut(n)) {
            layer.solve(&mut plan[w[0]..w[1]], &rates, Pieces::Four);
        }
        start = w[0];
    }
    // The linear adjustment contains the negative rewards for e equal
    // pairs. Add the original n widths and the exact final word padding.
    let (score, mut v, mut r) = layers
        .iter()
        .enumerate()
        .map(|(r, layer)| {
            let (cost, v) = layer.winner(n - start);
            let pad = (64 - (n - r) * width % 64) % 64;
            (cost + bit * (n * width + 8 * mask + pad) as i64, v, r)
        })
        .min()
        .unwrap();
    if score >= ordinary {
        xs.copy_from_slice(&copy);
        return (plain, false);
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
    (layout, true)
}
