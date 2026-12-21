//! Enumerate horizontal partitions only where the adjacent-cell width
//! fits the caller's transition allowance. A repeated interval continues
//! vertically at no additional seam or opening cost.
use super::super::geometry::Tile;
use super::Cell;

#[derive(Default)]
pub(super) struct Estimate {
    pub work: u128,
    pub transitions: u128,
    pub width: usize,
}

fn lines(input: &[Cell]) -> impl DoubleEndedIterator<Item = &[Cell]> {
    input.chunk_by(|a, b| a.point[0] == b.point[0])
}

fn width(line: &[Cell]) -> usize {
    line.iter().filter(|c| c.price[0].is_some()).count()
}

pub(super) fn estimate(input: &[Cell]) -> Estimate {
    let mut costs = Estimate::default();
    let (mut old, mut length) = (1u128, 0);
    for line in lines(input) {
        let bits = width(line);
        costs.width = costs.width.max(bits);
        let states = if bits < 128 { 1u128 << bits } else { u128::MAX };
        let tests = old.saturating_mul(states);
        costs.transitions = costs.transitions.saturating_add(tests);
        let work = tests.saturating_mul((length + line.len()) as u128);
        costs.work = costs.work.saturating_add(work);
        old = states;
        length = line.len();
    }
    costs
}

#[derive(Default)]
struct State {
    // Each item keeps an interval and its charge if newly opened.
    parts: Vec<(usize, usize, u128)>,
    cost: u128,
}

impl State {
    fn divide(line: &[Cell], mut mask: usize, alpha: u128) -> Self {
        let mut state = Self::default();
        for cell in line {
            let x = cell.point[1];
            let top = cell.price[1].unwrap_or(0);
            if let Some(cut) = cell.price[0] {
                let join = mask & 1 == 0;
                mask >>= 1;
                if join {
                    let last = state.parts.last_mut().unwrap();
                    last.1 = x + 1;
                    last.2 += top;
                    continue;
                }
                state.cost += cut;
            }
            state.parts.push((x, x + 1, alpha + top));
        }
        state
    }

    fn via(&self, prev: &Self) -> u128 {
        let mut total = self.cost + prev.cost;
        let mut prior = prev.parts.iter().peekable();
        for &(a, b, fee) in &self.parts {
            while prior.peek().is_some_and(|entry| entry.0 < a) {
                prior.next();
            }
            if !prior
                .peek()
                .is_some_and(|entry| (entry.0, entry.1) == (a, b))
            {
                total += fee;
            }
        }
        total
    }
}

pub(super) fn tile(input: &[Cell], alpha: u128, exact: bool) -> (Vec<Tile>, u128) {
    let mut states = vec![State::default()];
    let mut paths = Vec::new();
    for line in lines(input) {
        let n = if exact { 1usize << width(line) } else { 1 };
        let mut layer = Vec::with_capacity(n);
        let mut links = Vec::with_capacity(n);
        for mask in 0..n {
            let mut candidate = State::divide(line, mask, alpha);
            let (cost, parent) = states
                .iter()
                .enumerate()
                .map(|(i, prev)| (candidate.via(prev), i))
                .min()
                .unwrap();
            links.push(parent);
            candidate.cost = cost;
            layer.push(candidate);
        }
        paths.push(links);
        states = layer;
    }
    let (minimum, mut mask) = states
        .iter()
        .enumerate()
        .map(|(i, s)| (s.cost, i))
        .min()
        .unwrap();
    drop(states);
    let mut pieces = Vec::new();
    for (line, links) in lines(input).rev().zip(paths.into_iter().rev()) {
        let y = line[0].point[0];
        pieces.extend(
            State::divide(line, mask, alpha)
                .parts
                .into_iter()
                .map(|(a, b, _)| (a, b, y)),
        );
        mask = links[mask];
    }
    pieces.sort_unstable();
    let mut tiles: Vec<Tile> = Vec::new();
    for (a, b, y) in pieces {
        if let Some([rows, cols]) = tiles.last_mut() {
            if rows.end == y && cols.start == a && cols.end == b {
                rows.end += 1;
                continue;
            }
        }
        tiles.push([y..y + 1, a..b]);
    }
    (tiles, minimum)
}

pub(super) fn transpose(input: &mut [Cell]) {
    for cell in input.iter_mut() {
        cell.point.swap(0, 1);
        cell.price.swap(0, 1);
    }
    input.sort_unstable_by_key(|cell| cell.point);
}
