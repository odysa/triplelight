//! Place a physical occurrence of each edge once, minimizing the number
//! of contiguous input ranges for whole scans and exact endpoint lookups.
//! Carrier ranks are strictly increasing inside each original peer.
use super::LIMIT;
use crate::adaptive::packed::Layout;

mod repeats;
pub(super) use repeats::{cheapest, choose, floor, maximum};
const SCALE: i64 = 257;
type Choice = (i64, usize);

#[derive(Clone, Copy, PartialEq)]
enum Pieces {
    Two,
    Three,
    Four,
}

struct Prices {
    native: i64,
    reverse: i64,
    carrier: i64,
    peer: i64,
}

impl Prices {
    fn new(major: usize, prices: [u16; 4]) -> Self {
        let [a, b, c, d] =
            [major, 1 - major, major + 2, 3 - major].map(|i| i64::from(prices[i]) * SCALE);
        Self {
            native: a + 1,
            reverse: b,
            carrier: d,
            peer: c,
        }
    }

    /// A chain using an interior four-piece split pays for two
    /// extra native breaks. At most floor((n-2)/2) boundaries can
    /// fund them. Ties retain the smaller native range count.
    fn allowed(&self, n: usize, cycles_only: bool) -> Pieces {
        let h = self.native + self.peer;
        if cycles_only || self.carrier <= self.native + h {
            return Pieces::Two;
        }
        let gain = self.carrier - self.native - h;
        let boundaries = (n.saturating_sub(2) / 2) as i64;
        if n < 6 || self.carrier <= 2 * h || self.reverse + boundaries * gain <= h {
            Pieces::Three
        } else {
            Pieces::Four
        }
    }

    /// Include a native continuity reward only if both selected
    /// endpoint positions are the original boundary positions.
    fn boundary(&self, x: u8, y: u8) -> i64 {
        self.native + self.reverse * i64::from(x <= y) + self.carrier * i64::from(x == y)
    }
}

struct Layer {
    cost: Vec<i64>,
    input: Vec<i64>,
    previous: Vec<u8>,
}

impl Layer {
    fn new(width: usize) -> Self {
        Self {
            cost: vec![0; width],
            input: vec![0; width],
            previous: vec![0; width],
        }
    }

    fn winner(&self, n: usize) -> Choice {
        self.cost[..n]
            .iter()
            .enumerate()
            .map(|(i, &x)| (x, i))
            .min()
            .unwrap()
    }

    /// Rewards for an ascending boundary and a repeated carrier
    /// require only a sorted prefix minimum and one equality test.
    fn connect(&mut self, old: &[u8], new: &[u8], rates: &Prices) {
        let fallback = self.winner(old.len());
        let mut prefix = fallback;
        let mut k = 0;
        let last = old.len() - 1;
        for (u, &x) in new.iter().enumerate() {
            while k < old.len() && old[k] <= x {
                prefix = prefix.min((self.cost[k] - rates.reverse, k));
                k += 1;
            }
            let mut best = prefix;
            if k > 0 && old[k - 1] == x {
                best = best.min((self.cost[k - 1] - rates.reverse - rates.carrier, k - 1));
            }
            if u == 0 {
                best = best.min((self.cost[last] - rates.boundary(old[last], x), last));
            }
            self.input[u] = best.0;
            self.previous[u] = best.1 as u8;
        }
    }

    /// Hold the best path for every possible last position v.
    /// Tie-breaking by first position is stable and reproducible.
    fn solve(&mut self, plan: &mut [[u8; 2]], rates: &Prices, pieces: Pieces) {
        let d = plan.len();
        let h = rates.native + rates.peer;
        let r = rates.reverse;
        let mut suffix: Option<Choice> = None;
        for v in (0..d).rev() {
            let mut best = if v + 1 == d {
                (self.input[0], 0)
            } else {
                (self.input[v + 1] + h + r, v + 1)
            };
            if pieces != Pieces::Two {
                if let Some((x, u)) = suffix {
                    best = best.min((x + 2 * (h + r), u));
                }
                if v + 1 < d {
                    let old = (self.input[v + 1], v + 1);
                    suffix = Some(suffix.map_or(old, |s| s.min(old)));
                }
            }
            self.cost[v] = best.0;
            plan[v] = [best.1 as u8, self.previous[best.1]];
        }
        if pieces == Pieces::Two {
            return;
        }
        let mut prefix: Option<Choice> = None;
        for (v, record) in plan.iter_mut().enumerate().skip(1) {
            let mut best = (self.cost[v], usize::from(record[0]));
            if v + 1 < d {
                best = best.min((self.input[0] + 2 * h + r, 0));
            }
            if let Some((x, u)) = prefix.filter(|_| v + 1 == d || pieces == Pieces::Four) {
                best = best.min((x + (2 + i64::from(v + 1 < d)) * h + r, u));
            }
            self.cost[v] = best.0;
            *record = [best.1 as u8, self.previous[best.1]];
            let old = (self.input[v], v);
            prefix = Some(prefix.map_or(old, |s| s.min(old)));
        }
    }
}

/// Canonical order for the selected first and last ranks. A sorted
/// peer and a nontrivial rotation retain their existing encodings.
fn arrange(xs: &mut [u8], u: usize, v: usize) -> Layout {
    let n = xs.len();
    if u == 0 && v + 1 == n {
        return Layout::Ascending;
    }
    if u > v {
        xs.rotate_left(u);
        if u == v + 1 {
            return Layout::Cyclic;
        }
        xs[n - u..].rotate_left(v + 1);
    } else {
        debug_assert!(u < v);
        if v + 1 < n {
            xs[u + 1..].rotate_right(n - v - 1);
        }
        if u > 0 {
            xs[..n - v + u].rotate_left(u);
        }
    }
    Layout::Expanded
}

/// Three rolling arrays of maximum degree and exactly two witness
/// bytes per slot. Scores carry one tie-break digit for full native
/// cost. The complete digit is at most 256 and prices fit in u16.
pub(super) fn optimize(
    xs: &mut [u8],
    ends: &[usize],
    major: usize,
    prices: [u16; 4],
    cyclic_only: bool,
) -> Layout {
    literal(xs, ends, &Prices::new(major, prices), cyclic_only).0
}

/// Exclude the common m*(A+B+D)+n*C from the score. There are
/// m owner lists and n slots before applying any boundary rewards.
fn literal(xs: &mut [u8], ends: &[usize], rates: &Prices, cyclic_only: bool) -> (Layout, i64) {
    if ends.len() < 3 || rates.reverse + 2 * rates.carrier <= 3 * rates.native + rates.peer {
        let reward = ends
            .iter()
            .copied()
            .skip(1)
            .take_while(|&i| i < xs.len())
            .map(|i| rates.boundary(xs[i - 1], xs[i]))
            .sum::<i64>();
        return (Layout::Ascending, -reward);
    }
    debug_assert!(xs.len() <= LIMIT);
    let pieces = rates.allowed(xs.len(), cyclic_only);
    let mut plan = vec![[0u8; 2]; xs.len()];
    let width = ends.windows(2).map(|w| w[1] - w[0]).max().unwrap();
    let mut dp = Layer::new(width);
    let mut start = 0;
    for w in ends.windows(2) {
        if w[0] > 0 {
            dp.connect(&xs[start..w[0]], &xs[w[0]..w[1]], rates);
        }
        dp.solve(&mut plan[w[0]..w[1]], rates, pieces);
        start = w[0];
    }
    let mut result = Layout::Ascending;
    let (score, mut last) = dp.winner(xs.len() - start);
    for w in ends.windows(2).rev() {
        let [u, previous] = plan[w[0] + last].map(usize::from);
        result = result.max(arrange(&mut xs[w[0]..w[1]], u, last));
        last = previous;
    }
    (result, score)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn transpose_points(prices: [u16; 4]) -> [u16; 4] {
        [prices[1], prices[0], prices[3], prices[2]]
    }

    fn assemble(groups: &[&[u8]]) -> (Vec<u8>, Vec<usize>) {
        let mut xs = Vec::new();
        let mut ends = vec![0];
        for group in groups {
            xs.extend_from_slice(group);
            ends.push(xs.len());
        }
        (xs, ends)
    }

    fn score(xs: &[u8], ends: &[usize]) -> [usize; 4] {
        let mut e = 0;
        let mut complete = Vec::new();
        for w in ends.windows(2) {
            let slice = &xs[w[0]..w[1]];
            let mut seq: Vec<_> = (0..slice.len()).collect();
            seq.sort_unstable_by_key(|&i| slice[i]);
            e += 1 + seq.windows(2).filter(|v| v[0] + 1 != v[1]).count();
            complete.extend(seq.into_iter().map(|i| i + w[0]));
        }
        let h = 1 + complete.windows(2).filter(|v| v[0] + 1 != v[1]).count();
        let reverse = 1 + xs.windows(2).filter(|w| w[0] > w[1]).count();
        let equal = 1 + xs.windows(2).filter(|w| w[0] != w[1]).count();
        [h, reverse, e, equal]
    }

    fn cost(counts: [usize; 4], prices: [u16; 4]) -> (usize, usize) {
        let mut total = 0;
        for j in 0..4 {
            total += counts[j] * usize::from(prices[j]);
        }
        (total, counts[0])
    }

    fn options(xs: &mut [u8], ends: &[usize], index: usize, out: &mut Vec<[usize; 4]>) {
        if index == xs.len() {
            out.push(score(xs, ends));
            return;
        }
        let through = ends.iter().copied().find(|&x| x > index).unwrap();
        for j in index..through {
            xs.swap(index, j);
            options(xs, ends, index + 1, out);
            xs.swap(index, j);
        }
    }

    #[test]
    fn all_physical_orders_and_weighted_exact_prefixes() {
        let mut n = 0;
        for m in 1..=4 {
            for mut key in 0..7usize.pow(m) {
                let mut xs = vec![];
                let mut ends = vec![0];
                for _ in 0..m {
                    let mask = key % 7 + 1;
                    key /= 7;
                    xs.extend((0..3).filter(|x| mask & (1 << x) != 0));
                    ends.push(xs.len());
                }
                let mut all = Vec::new();
                options(&mut xs, &ends, 0, &mut all);
                for prices in [
                    [0, 0, 0, 0],
                    [0, 0, 0, 1],
                    [0, 0, 1, 0],
                    [0, 1, 0, 0],
                    [1, 1, 1, 1],
                    [1, 1, 4, 4],
                    [1, 3, 2, 2],
                    [1, 2, 1, 3],
                    [1, 0, 0, 3],
                    [4, 3, 7, 11],
                    [1, 2, 0, 65535],
                    [65535, 65535, 65535, 65535],
                ] {
                    let best = all.iter().map(|&c| cost(c, prices)).min().unwrap();
                    let mut physical = xs.clone();
                    let layout = optimize(&mut physical, &ends, 0, prices, false);
                    assert_eq!(cost(score(&physical, &ends), prices), best);
                    assert_eq!(layout == Layout::Ascending, physical == xs);
                    let mut flipped = xs.clone();
                    assert_eq!(
                        layout,
                        optimize(&mut flipped, &ends, 1, transpose_points(prices), false)
                    );
                    assert_eq!(physical, flipped);
                }
                n += 1;
            }
        }
        assert_eq!(n, 2800);
    }

    #[test]
    fn sharp_boundary_prices_and_four_pieces() {
        let (two, two_ends) = assemble(&[&[1], &[0, 1], &[0]]);
        let (three, three_ends) = assemble(&[&[2], &[0, 1, 2], &[0]]);
        let (four, four_ends) = assemble(&[&[1], &[0, 1, 2, 3], &[2]]);
        for a in 0..=3 {
            for b in 0..=3 {
                for d in 0..=3 {
                    for c in 0..=12 {
                        let price = [a, b, d, c];
                        let mut data = two.clone();
                        assert_eq!(
                            optimize(&mut data, &two_ends, 0, price, false) == Layout::Cyclic,
                            b + 2 * c > 3 * a + d
                        );
                        let mut data = three.clone();
                        assert_eq!(
                            optimize(&mut data, &three_ends, 0, price, false) == Layout::Expanded,
                            c > 2 * a + d
                        );
                        if b >= a && c > 2 * (a + d) {
                            let mut restricted = four.clone();
                            assert_ne!(
                                optimize(&mut restricted, &four_ends, 0, price, true),
                                Layout::Expanded
                            );
                            let mut data = four.clone();
                            assert_eq!(
                                optimize(&mut data, &four_ends, 0, price, false),
                                Layout::Expanded
                            );
                            assert_eq!(data, [1, 1, 3, 0, 2, 2]);
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn cap_can_decide_the_last_required_piece() {
        let price = [126, 0, 0, 253];
        let rates = Prices::new(0, price);
        for n in 6..256 {
            assert!(rates.allowed(n, false) == Pieces::Three);
        }
        assert!(rates.allowed(256, false) == Pieces::Four);
        for t in [124u8, 125] {
            let mut groups = vec![vec![t + 1]];
            groups.extend((1..=t).rev().map(|i| vec![i, i + 1]));
            groups.push(vec![0, 1, t + 2, t + 3]);
            groups.push(vec![t + 2]);
            let borrowed: Vec<_> = groups.iter().map(Vec::as_slice).collect();
            let (mut xs, ends) = assemble(&borrowed);
            let before = cost(score(&xs, &ends), price);
            let layout = optimize(&mut xs, &ends, 0, price, false);
            let after = cost(score(&xs, &ends), price);
            if t == 124 {
                assert_eq!(before, after);
                assert_eq!(layout, Layout::Ascending);
            } else {
                assert_eq!(before, (64894, 1));
                assert_eq!(after, (64893, 256));
                assert_eq!(layout, Layout::Expanded);
                assert_eq!(xs[251..255], [1, 128, 0, 127]);
            }
        }
    }

    #[test]
    fn every_slot_can_name_the_last_rank() {
        let mut xs: Vec<_> = (0..=255).collect();
        for (u, v) in [
            (255, 0),
            (254, 1),
            (1, 254),
            (0, 252),
            (73, 255),
            (128, 127),
        ] {
            xs.sort_unstable();
            arrange(&mut xs, u, v);
            assert_eq!([xs[0], xs[255]], [u as u8, v as u8]);
            xs.sort_unstable();
            assert!(xs.iter().copied().eq(0..=255));
        }
    }
    fn rounded(
        counts: [usize; 4],
        prices: [u16; 4],
        fee: u16,
        n: usize,
        width: usize,
        coalesced: bool,
    ) -> (usize, usize, bool) {
        let (work, h) = cost(counts, prices);
        let bytes = if coalesced {
            (n - 1).div_ceil(8) + 8 * (counts[3] * width).div_ceil(64)
        } else {
            8 * (n * width).div_ceil(64)
        };
        (work + bytes * usize::from(fee), h, coalesced)
    }

    #[test]
    fn rounded_words_agree_with_every_order_and_both_forms() {
        let mut checked = 0;
        for m in 1..=4 {
            for mut key in 0..7usize.pow(m) {
                let mut xs = vec![];
                let mut ends = vec![0];
                for _ in 0..m {
                    let mask = key % 7 + 1;
                    key /= 7;
                    xs.extend((0..3).filter(|x| mask & (1 << x) != 0));
                    ends.push(xs.len());
                }
                let mut all = vec![];
                options(&mut xs, &ends, 0, &mut all);
                for (width, prices, fee) in [
                    (1, [0; 4], 0),
                    (7, [1, 1, 1, 5], 1),
                    (8, [1, 0, 0, 0], 1),
                    (13, [3, 11, 2, 0], 2),
                    (21, [4, 1, 3, 10], 1),
                    (32, [0; 4], 1),
                    (37, [0, 0, 0, 5], 1),
                    (48, [1, 5, 3, 1], 3),
                    (63, [5, 0, 1, 6], 1),
                    (64, [0, 0, 1, 0], 1),
                    (64, [65535; 4], 65535),
                ] {
                    let measure =
                        |stats, linked| rounded(stats, prices, fee, xs.len(), width, linked);
                    let best = all
                        .iter()
                        .flat_map(|&stats| [measure(stats, false), measure(stats, true)])
                        .min()
                        .unwrap();
                    let mut body = xs.clone();
                    let (layout, linked) = choose(&mut body, &ends, 0, prices, fee, width);
                    assert_eq!(measure(score(&body, &ends), linked), best);
                    assert_eq!(layout == Layout::Ascending, body == xs);
                    let mut transpose = xs.clone();
                    assert_eq!(
                        choose(
                            &mut transpose,
                            &ends,
                            1,
                            transpose_points(prices),
                            fee,
                            width
                        ),
                        (layout, linked)
                    );
                    assert_eq!(body, transpose);
                    checked += 1;
                }
            }
        }
        assert_eq!(checked, 30800);
    }

    #[test]
    fn rounding_selects_a_point_missed_by_all_linear_repeat_prices() {
        let (mut xs, mut ends) = assemble(&[&[2], &[0, 1, 2], &[0]]);
        for i in 0u16..25 {
            xs.push(3 + (7 * i % 25) as u8);
            ends.push(xs.len());
        }
        let mut all = vec![];
        options(&mut xs, &ends, 0, &mut all);
        let mut frontier = [usize::MAX; 3];
        for values in all {
            let e = 30 - values[3];
            frontier[e] = frontier[e].min(values[0]);
        }
        assert_eq!(frontier, [1, 4, 5]);
        let prices = [1, 0, 0, 0];
        let (layout, linked) = choose(&mut xs, &ends, 0, prices, 1, 13);
        assert_eq!((layout, linked), (Layout::Cyclic, true));
        assert_eq!(score(&xs, &ends)[3], 29);
        assert_eq!(
            rounded(score(&xs, &ends), prices, 1, 30, 13, linked),
            (56, 4, true)
        );
    }

    #[test]
    fn period_can_wrap_repeatedly_and_reconstruction_keeps_maximum_rank() {
        // Adjacent singleton lists have a unique feasible predecessor.
        // The long equal stretch tests many complete residue cycles.
        let mut xs: Vec<_> = (0..256)
            .map(|i| if i == 0 || i == 255 { 255 } else { 0 })
            .collect();
        let mut ends: Vec<_> = (0..=256).collect();
        for width in 2..=64 {
            let (layout, linked) = choose(&mut xs, &ends, 0, [65535; 4], 65535, width);
            assert_eq!((layout, linked), (Layout::Ascending, true));
            assert_eq!(score(&xs, &ends), [1, 2, 256, 3]);
        }
        let mut xs: Vec<_> = (0..=255).collect();
        ends.truncate(1);
        ends.push(256);
        assert_eq!(
            choose(&mut xs, &ends, 0, [0; 4], 65535, 64),
            (Layout::Ascending, false)
        );
    }

    #[test]
    fn floor_matches_every_physical_order_and_both_directions() {
        let mut checked = 0;
        for m in 1..=4 {
            for mut key in 0..7usize.pow(m) {
                let mut xs = vec![];
                let mut ends = vec![0];
                for _ in 0..m {
                    let mask = key % 7 + 1;
                    key /= 7;
                    xs.extend((0..3).filter(|x| mask & (1 << x) != 0));
                    ends.push(xs.len());
                }
                let mut all = vec![];
                options(&mut xs, &ends, 0, &mut all);
                let n = xs.len();
                let bound = maximum(&xs, &ends);
                assert_eq!(
                    usize::from(bound),
                    all.iter().map(|c| n - c[3]).max().unwrap()
                );
                for (width, prices) in [
                    (2, [1, 0, 0, 0]),
                    (7, [0; 4]),
                    (13, [1, 3, 5, 7]),
                    (17, [0, 0, 0, 65535]),
                    (32, [65535, 0, 19, 1]),
                    (63, [0, 65535, 3, 0]),
                    (64, [65535; 4]),
                ] {
                    for maximize in [false, true] {
                        let value = |counts: [usize; 4], linked| {
                            let bytes = rounded(counts, [0; 4], 1, n, width, linked).0;
                            let literals = if linked && maximize { counts[3] } else { 0 };
                            (bytes, linked, literals, cost(counts, prices))
                        };
                        let expected = all
                            .iter()
                            .map(|&c| value(c, false).min(value(c, true)))
                            .min()
                            .unwrap();
                        assert_eq!(floor(n, width, bound).0, expected.0);
                        let mut body = xs.clone();
                        let chosen = cheapest(&mut body, &ends, 0, prices, width, bound, maximize);
                        assert_eq!(value(score(&body, &ends), chosen.1), expected);
                        let mut other = xs.clone();
                        assert_eq!(
                            cheapest(
                                &mut other,
                                &ends,
                                1,
                                transpose_points(prices),
                                width,
                                bound,
                                maximize
                            ),
                            chosen
                        );
                        assert_eq!(body, other);
                        checked += 1;
                    }
                }
            }
        }
        assert_eq!(checked, 39200);
    }

    #[test]
    fn a_first_and_last_collision_can_require_all_residues() {
        for slack in 0..32 {
            let r = slack + 1;
            let tail = (123 - 3 * slack) % 32;
            let t = 249 - 3 * r - 4 - tail;
            let mut rows = vec![vec![3]; t];
            for j in 0..=r {
                let x = 3 - (j % 2) as u8;
                rows.push(vec![x]);
                rows.push(vec![(j % 2) as u8, x]);
            }
            rows.push(vec![3 - (r % 2) as u8]);
            rows.extend((0..tail).map(|j| vec![(j % 2) as u8]));
            let borrowed: Vec<_> = rows.iter().map(Vec::as_slice).collect();
            let (mut xs, ends) = assemble(&borrowed);
            assert_eq!(xs.len(), 249);
            let bound = maximum(&xs, &ends);
            assert_eq!(usize::from(bound), t + slack + 2);
            assert_eq!(floor(249, 2, bound).1, Some(slack));
            let mut exact = xs.clone();
            let prices = [1, 0, 0, 0];
            for (ids, full, expected, copies) in [
                (&mut exact, true, 1 + 3 * r, t + r + 1),
                (&mut xs, false, 4, t + 2),
            ] {
                assert_eq!(
                    cheapest(ids, &ends, 0, prices, 2, bound, full),
                    (Layout::Cyclic, true)
                );
                let actual = score(ids, &ends);
                assert_eq!((actual[0], 249 - actual[3]), (expected, copies));
            }
        }
    }

    #[test]
    fn all_255_repeat_boundaries_fit_and_extreme_prices_keep_their_digits() {
        let mut xs = vec![255; 256];
        let ends: Vec<_> = (0..=256).collect();
        assert_eq!(maximum(&xs, &ends), 255);
        for width in 1..=64 {
            let linked = width > 1;
            assert_eq!(
                cheapest(&mut xs, &ends, 0, [65535; 4], width, 255, false),
                (Layout::Ascending, linked)
            );
            assert_eq!(score(&xs, &ends), [1, 1, 256, 1]);
        }
    }
}
