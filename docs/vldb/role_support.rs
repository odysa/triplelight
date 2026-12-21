//! Independent positive product simulator for symbolic terminal support.
//! Input is one sorted SPO file. Read predicate, refinement and weighted
//! occurrence bags on stdin. A second pass over prior event prices checks
//! every total and peak without importing the compressed cursor.
use std::collections::{HashMap, HashSet, VecDeque};
use std::io::{self, Read};

mod role_support_charge;
use role_support_charge::{compare, Axis, Bill};

#[derive(Clone, Copy, Debug, PartialEq)]
enum Mode {
    Raw,
    Group,
    Coalesced,
    Cells,
    Marks,
}

#[derive(Clone, Copy, Debug, PartialEq)]
enum Policy {
    Forward,
    Reverse,
    Paired,
    Meeting,
    Early,
}

struct Graph {
    classes: [Vec<usize>; 2],
    lists: [Vec<Vec<usize>>; 2],
    minimum: Vec<bool>,
    ranks: HashMap<u64, usize>,
}

impl Graph {
    fn read(path: &str, p: u64, joint: bool) -> Self {
        let input = std::fs::read(path).unwrap();
        let (words, tail) = input.as_chunks::<24>();
        assert!(tail.is_empty());
        let triple = |w: &[u8; 24]| -> [u64; 3] {
            std::array::from_fn(|i| u64::from_le_bytes(w[i * 8..][..8].try_into().unwrap()))
        };
        let mut terms = Vec::with_capacity(2 * words.len());
        let mut last = None;
        for [s, property, t] in words.iter().map(triple) {
            assert!(last < Some([s, property, t]));
            last = Some([s, property, t]);
            terms.extend([s, t]);
        }
        terms.sort_unstable();
        terms.dedup();
        let n = terms.len();
        let ranks: HashMap<_, _> = terms.into_iter().enumerate().map(|(i, x)| (x, i)).collect();
        let mut lists = [vec![vec![]; n + 1], vec![vec![]; n + 1]];
        let mut classes = [vec![n; n + 1], vec![n; n + 1]];
        for d in 0..2 {
            // Within a fixed subject SPO preserves (p,o). Within a fixed
            // object it preserves (s,p). Either is an exact signature.
            let mut incident = vec![vec![]; n];
            for [s, property, t] in words.iter().map(triple) {
                let mut ends = [ranks[&s], ranks[&t]];
                if d == 1 {
                    ends.reverse();
                }
                incident[ends[0]].push((property, ends[1]));
                if property == p {
                    lists[d][ends[0]].push(ends[1]);
                }
            }
            let mut names = HashMap::new();
            for (i, neighbors) in incident.iter().enumerate() {
                if !neighbors.is_empty() {
                    classes[d][i] = *names.entry(neighbors).or_insert(i);
                }
            }
        }
        let mut cells = HashMap::new();
        let minimum = (0..n)
            .map(|x| {
                let first = *cells.entry((classes[0][x], classes[1][x])).or_insert(x);
                if joint {
                    for ids in &mut classes {
                        if ids[x] != n {
                            ids[x] = first;
                        }
                    }
                }
                x == first
            })
            .collect();
        Self {
            classes,
            lists,
            minimum,
            ranks,
        }
    }

    fn key(&self, mode: Mode, axis: usize, x: usize) -> usize {
        if mode == Mode::Raw {
            x
        } else {
            self.classes[axis][x]
        }
    }
}

struct Row {
    key: usize,
    index: usize,
    local: HashSet<usize>,
    last: HashMap<usize, [usize; 2]>,
    pending: [usize; 2],
    delay: [usize; 2],
}

fn eligible(g: &Graph, mode: Mode, d: usize, x: usize) -> [bool; 2] {
    let leader = g.classes[1 - d][x] == x;
    let live = g.classes[d][x] < g.minimum.len();
    let cell = leader || (g.minimum[x] && live);
    match mode {
        Mode::Raw | Mode::Group => [true; 2],
        Mode::Coalesced => [g.minimum[x]; 2],
        Mode::Cells => [cell; 2],
        Mode::Marks => [cell, true],
    }
}

impl Row {
    fn open(g: &Graph, mode: Mode, d: usize, key: usize) -> Self {
        let mut last = HashMap::new();
        for &x in &g.lists[d][key] {
            let owner = g.classes[1 - d][x];
            for (slot, allow) in eligible(g, mode, d, x).into_iter().enumerate() {
                if allow {
                    last.entry(owner).or_insert([0; 2])[slot] = x;
                }
            }
        }
        Self {
            key,
            index: 0,
            local: HashSet::new(),
            last,
            pending: [0; 2],
            delay: [0; 2],
        }
    }

    fn step(&mut self, g: &Graph, mode: Mode, d: usize) -> Option<usize> {
        for j in 0..2 {
            self.pending[j] += self.delay[j];
        }
        self.delay = [0; 2];
        for &x in &g.lists[d][self.key][self.index..] {
            self.index += 1;
            let owner = g.classes[1 - d][x];
            let next = g.classes[d][x];
            let first = mode == Mode::Marks && next < g.minimum.len() && self.local.insert(next);
            let allow = eligible(g, mode, d, x);
            let emit = if mode == Mode::Marks {
                owner == x || first
            } else {
                allow[0]
            };
            for (j, retain) in allow.into_iter().enumerate() {
                if !retain {
                    assert!(!emit);
                    continue;
                }
                if owner != x {
                    self.pending[j] = self.pending[j].checked_sub(1).unwrap();
                }
                if x < self.last[&owner][j] {
                    if emit {
                        self.delay[j] = 1;
                    } else {
                        self.pending[j] += 1;
                    }
                }
            }
            if emit {
                return Some(x);
            }
        }
        assert_eq!(self.pending, [0, 0]);
        None
    }
}

struct Cursor {
    d: usize,
    mode: Mode,
    key: usize,
    active: bool,
    seen: HashSet<usize>,
    todo: VecDeque<usize>,
    row: Option<Row>,
    hits: HashSet<usize>,
    literals: HashSet<usize>,
    support: HashSet<usize>,
}

impl Cursor {
    fn new(d: usize, mode: Mode, key: usize) -> Self {
        Self {
            d,
            mode,
            key,
            active: false,
            seen: HashSet::new(),
            todo: VecDeque::new(),
            row: None,
            hits: HashSet::new(),
            literals: HashSet::new(),
            support: HashSet::new(),
        }
    }

    fn start(&mut self) {
        if !self.active {
            self.active = true;
            self.seen.insert(self.key);
            self.todo.push_back(self.key);
        }
    }

    fn exhausted(&self) -> bool {
        self.active && self.row.is_none() && self.todo.is_empty()
    }

    fn decide(&self, class: usize, position: usize) -> Option<bool> {
        let present = self.hits.contains(&class);
        assert_eq!(self.support.contains(&position), present);
        if present {
            Some(true)
        } else {
            self.exhausted().then_some(false)
        }
    }

    fn advance(&mut self, g: &Graph, axis: &Axis, at: usize, meet: bool) -> Option<usize> {
        if self.row.is_none() {
            let key = self.todo.pop_front().unwrap();
            self.row = Some(Row::open(g, self.mode, self.d, key));
        }
        let Some(x) = self.row.as_mut().unwrap().step(g, self.mode, self.d) else {
            self.row = None;
            return None;
        };
        let goal = g.key(self.mode, 1 - self.d, x);
        self.hits.insert(goal);
        if let Some(&rank) = axis.rank.get(&goal) {
            if rank >= at {
                self.support.insert(rank);
            }
        }
        if meet {
            self.literals.insert(x);
        }
        let next = g.key(self.mode, self.d, x);
        if (next < g.minimum.len() || !matches!(self.mode, Mode::Marks | Mode::Cells))
            && self.seen.insert(next)
        {
            self.todo.push_back(next);
        }
        Some(x)
    }

    fn records(&self, exposing: bool) -> Bill {
        let fixed =
            usize::from(self.active) + self.seen.len() + self.todo.len() + self.literals.len();
        std::array::from_fn(|i| {
            fixed
                + self.row.as_ref().map_or(0, |row| {
                    1 + row.local.len()
                        + row.pending[i % 2]
                        + if exposing { row.delay[i % 2] } else { 0 }
                })
                + if i < 2 {
                    self.hits.len()
                } else {
                    self.support.len()
                }
        })
    }
}

fn main() -> io::Result<()> {
    let mut text = String::new();
    io::stdin().read_to_string(&mut text)?;
    let mut args = text.split_whitespace().map(|s| s.parse::<u64>().unwrap());
    let p = args.next().unwrap();
    let joint = args.next().unwrap() == 1;
    let graph = Graph::read(&std::env::args().nth(1).unwrap(), p, joint);
    let mut bag = || {
        let size = args.next().unwrap();
        (0..size)
            .map(|_| (args.next().unwrap(), args.next().unwrap()))
            .collect::<Vec<_>>()
    };
    let bags = [bag(), bag()];
    assert_eq!(args.next(), None);
    for mode in [
        Mode::Raw,
        Mode::Group,
        Mode::Coalesced,
        Mode::Cells,
        Mode::Marks,
    ] {
        let axes: [Axis; 2] = std::array::from_fn(|d| Axis::new(&graph, mode, d, &bags[d]));
        for policy in [
            Policy::Forward,
            Policy::Reverse,
            Policy::Paired,
            Policy::Meeting,
            Policy::Early,
        ] {
            compare(&graph, mode, policy, &axes);
        }
    }
    Ok(())
}
