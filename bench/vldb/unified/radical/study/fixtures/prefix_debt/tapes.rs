//! Direct, ascending-ID positive BFS. A seed does not count as a
//! positive arrival, even on a request for itself.
pub mod shared;
use std::collections::VecDeque;

pub type Mask = u128;

pub fn bit(i: usize) -> Mask {
    1 << i
}

pub fn ids(mut word: Mask) -> impl Iterator<Item = usize> {
    std::iter::from_fn(move || {
        if word == 0 {
            return None;
        }
        let x = word.trailing_zeros() as usize;
        word &= word - 1;
        Some(x)
    })
}

pub fn transpose(out: &[Mask]) -> Vec<Mask> {
    let mut incoming = vec![0; out.len()];
    for (s, &neighbors) in out.iter().enumerate() {
        for t in ids(neighbors) {
            incoming[t] |= bit(s);
        }
    }
    incoming
}

pub fn closure(out: &[Mask]) -> Vec<Mask> {
    let mut positive = out.to_vec();
    for v in 0..out.len() {
        let tail = positive[v];
        for row in &mut positive {
            if *row & bit(v) != 0 {
                *row |= tail;
            }
        }
    }
    positive
}

pub fn first(out: &[Mask], incoming: &[Mask], prefix: bool) -> Mask {
    let mut needed = 0;
    for (s, &row) in out.iter().enumerate() {
        for (t, &back) in incoming.iter().enumerate() {
            if let Some(v) = ids(row & back).next() {
                if row & bit(t) == 0 || (prefix && v < s.min(t)) {
                    needed |= bit(v);
                }
            }
        }
    }
    needed
}

#[derive(Default)]
struct Tape {
    events: Vec<(usize, Option<usize>)>,
    arrivals: Vec<Mask>,
}

fn bfs(out: &[Mask], root: usize, keep: Mask, visible: Mask) -> Tape {
    let mut tape = Tape::default();
    let mut waiting = VecDeque::from([root]);
    let mut marked = bit(root);
    let mut positive = 0;
    tape.arrivals.push(0);
    while let Some(v) = waiting.pop_front() {
        for x in ids(out[v] & visible) {
            tape.events.push((v, Some(x)));
            positive |= bit(x);
            tape.arrivals.push(positive);
            if marked & bit(x) == 0 && keep & bit(x) != 0 {
                marked |= bit(x);
                waiting.push_back(x);
            }
        }
        tape.events.push((v, None));
        tape.arrivals.push(positive);
    }
    tape
}

pub type Pair = [usize; 2];

pub struct Tapes {
    sides: [Vec<Tape>; 2],
    meet: Mask,
}

pub fn make(out: &[Mask], incoming: &[Mask], keep: Mask, opposite: [Mask; 2]) -> Tapes {
    let sides = std::array::from_fn(|d| {
        let graph = if d == 0 { out } else { incoming };
        (0..graph.len())
            .map(|i| bfs(graph, i, keep, keep | opposite[d]))
            .collect()
    });
    Tapes { sides, meet: keep }
}

pub struct Lift {
    last: [Vec<Vec<usize>>; 2],
}

fn subsequence(original: &Tape, projected: &Tape) -> Vec<usize> {
    let mut last = Vec::new();
    let mut at = 0;
    for event in &projected.events {
        while original.events[at] != *event {
            at += 1;
        }
        last.push(at);
        at += 1;
    }
    last.push(original.events.len());
    last
}

pub fn lift(original: &Tapes, projected: &Tapes) -> Lift {
    Lift {
        last: std::array::from_fn(|d| {
            original.sides[d]
                .iter()
                .zip(&projected.sides[d])
                .map(|(a, b)| subsequence(a, b))
                .collect()
        }),
    }
}

fn positive(t: &Tapes, [s, u]: Pair, [x, y]: Pair) -> bool {
    let a = t.sides[0][s].arrivals[x];
    let b = t.sides[1][u].arrivals[y];
    (a & bit(u)) | (b & bit(s)) | (a & b & t.meet) != 0
}

fn lengths(t: &Tapes, ij: Pair) -> Pair {
    std::array::from_fn(|d| t.sides[d][ij[d]].events.len())
}

fn verdict(t: &Tapes, ij: Pair, xy: Pair) -> Option<bool> {
    if positive(t, ij, xy) {
        return Some(true);
    }
    let [n, m] = lengths(t, ij);
    if xy[0] == n || xy[1] == m {
        Some(false)
    } else {
        None
    }
}

#[derive(Default, Debug)]
pub struct Cases {
    pub projections: u64,
    pub raw_prefixes: u64,
    pub lifted_prefixes: u64,
    pub tied_contacts: u64,
    pub schedules: u64,
    pub requests: u64,
    pub late: u64,
    pub free: u64,
    pub negative: u64,
    pub raw_cost: u64,
    pub kept_cost: u64,
}

pub fn check_cell(old: &Tapes, new: &Tapes, map: &Lift, ij: Pair, answer: bool, c: &mut Cases) {
    let fx = &map.last[0][ij[0]];
    let ry = &map.last[1][ij[1]];
    let [n, m] = lengths(old, ij);
    assert_eq!([n, m], [*fx.last().unwrap(), *ry.last().unwrap()]);
    for i in 0..=n {
        for j in 0..=m {
            let u = fx.partition_point(|&x| x < i);
            let v = ry.partition_point(|&y| y < j);
            assert_eq!(positive(old, ij, [i, j]), positive(new, ij, [u, v]));
            if let Some(actual) = verdict(old, ij, [i, j]) {
                assert_eq!(actual, answer);
            }
            c.raw_prefixes += 1;
            if i > 0
                && j > 0
                && !positive(old, ij, [i - 1, j])
                && !positive(old, ij, [i, j - 1])
                && positive(old, ij, [i, j])
            {
                c.tied_contacts += 1;
            }
        }
    }
    for (u, &i) in fx.iter().enumerate() {
        for (v, &j) in ry.iter().enumerate() {
            assert_eq!(verdict(new, ij, [u, v]), verdict(old, ij, [i, j]));
            c.lifted_prefixes += 1;
        }
    }
}

type State = [Vec<usize>; 2];

fn start(t: &Tapes) -> State {
    std::array::from_fn(|d| vec![0; t.sides[d].len()])
}

fn settle(t: &Tapes, current: &mut State, ij: Pair) -> (usize, bool) {
    advance(t, current, ij, ij)
}

fn advance(t: &Tapes, current: &mut State, ij: Pair, clocks: Pair) -> (usize, bool) {
    let before = current[0][clocks[0]];
    loop {
        let xy = std::array::from_fn(|d| current[d][clocks[d]]);
        if let Some(value) = verdict(t, ij, xy) {
            return (xy[0] - before, value);
        }
        current[0][clocks[0]] += 1;
        current[1][clocks[1]] += 1;
    }
}

fn debt(x: &State, y: &State, map: &Lift) -> usize {
    let mut sum = 0;
    for d in 0..2 {
        for (i, &old) in x[d].iter().enumerate() {
            sum += old.saturating_sub(map.last[d][i][y[d][i]]);
        }
    }
    sum
}

pub fn compare(old: &Tapes, new: &Tapes, map: &Lift, order: &[Pair], counts: &mut Cases) {
    let (mut x, mut y) = (start(old), start(new));
    let (mut a, mut b, mut prior) = (0, 0, 0);
    for &ij in order {
        let (d, p) = settle(old, &mut x, ij);
        let (k, q) = settle(new, &mut y, ij);
        assert_eq!(p, q);
        let after = debt(&x, &y, map);
        assert!(k + after <= d + prior);
        a += d;
        b += k;
        assert!(b + after <= a);
        prior = after;
        counts.requests += 1;
        counts.late += u64::from(k > d);
        counts.negative += u64::from(!p);
        counts.free += u64::from(k == 0);
    }
    counts.raw_cost += a as u64;
    counts.kept_cost += b as u64;
    counts.schedules += 1;
}

pub fn profile(t: &Tapes, order: &[Pair]) -> Vec<(usize, bool)> {
    let mut current = start(t);
    order
        .iter()
        .map(|&ij| settle(t, &mut current, ij))
        .collect()
}
