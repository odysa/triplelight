//! Exact work on the guarded and immediate schedules. The driver appends
//! the frozen graph reader from role_support.rs. No worker code is used.
use std::collections::{HashMap, HashSet, VecDeque};
use std::io::{self, Read};

#[derive(Clone, Copy, Debug, PartialEq)]
enum Mode {
    Raw,
    Group,
    Coalesced,
    Cells,
    Marks,
    First,
    Cover,
}

#[derive(Clone, Copy, Debug, PartialEq)]
enum Policy {
    Forward,
    Reverse,
    Paired,
    Meeting,
}

#[derive(Clone, Copy)]
struct Endpoint {
    term: usize,
    class: usize,
}

#[derive(Default)]
struct Group {
    mass: u128,
    ids: Vec<usize>,
    selected: usize,
}

#[derive(Default)]
struct Axis {
    nodes: Vec<Endpoint>,
    mass: HashMap<usize, u128>,
    groups: HashMap<usize, Group>,
}

impl Axis {
    fn new(g: &Graph, mode: Mode, d: usize, bag: &[(u64, u64)]) -> Self {
        let mut axis = Self::default();
        for &(id, weight) in bag {
            if weight == 0 {
                continue;
            }
            let term = g.ranks[&id];
            let class = g.key(mode, d, term);
            let w = u128::from(weight);
            let total = axis.mass.entry(term).or_default();
            let group = axis.groups.entry(class).or_default();
            if *total == 0 {
                axis.nodes.push(Endpoint { term, class });
                if group.ids.len() < 2 {
                    group.ids.push(term);
                }
            }
            group.selected = 1;
            group.mass += w;
            *total += w;
        }
        axis
    }

    fn endpoints(&self, guard: bool) -> Vec<Endpoint> {
        self.nodes
            .iter()
            .copied()
            .filter(|p| {
                let unit = &self.groups[&p.class];
                unit.ids[0] == p.term || (guard && unit.selected == 2 && unit.ids[1] == p.term)
            })
            .collect()
    }
}

struct Demand {
    left: Axis,
    right: Axis,
    diagonal: HashMap<(usize, usize), u128>,
    collisions: usize,
    star: bool,
}

impl Demand {
    fn new(g: &Graph, mode: Mode, bags: &[Vec<(u64, u64)>; 2], star: bool) -> Self {
        let mut left = Axis::new(g, mode, 0, &bags[0]);
        let mut right = Axis::new(g, mode, 1, &bags[1]);
        let mut diagonal = HashMap::new();
        let mut collisions = 0;
        if star {
            for p in &left.nodes {
                if let Some(&w) = right.mass.get(&p.term) {
                    let key = (p.class, g.key(mode, 1, p.term));
                    *diagonal.entry(key).or_insert(0u128) += w * left.mass[&p.term];
                }
            }
            for (&(s, t), &w) in &diagonal {
                let a = left.groups.get_mut(&s).unwrap();
                let b = right.groups.get_mut(&t).unwrap();
                if a.ids[0] == b.ids[0] && a.mass * b.mass > w {
                    collisions += 1;
                    if b.ids.len() == 2 {
                        b.selected = 2;
                    } else {
                        assert_eq!(a.ids.len(), 2);
                        a.selected = 2;
                    }
                }
            }
        }
        Self {
            left,
            right,
            diagonal,
            collisions,
            star,
        }
    }

    fn amount(&self, p: Endpoint, q: Endpoint, guard: bool) -> Option<u128> {
        let (s, t) = (p.class, q.class);
        let (a, b) = (&self.left.groups[&s], &self.right.groups[&t]);
        let due = a.mass * b.mass - self.diagonal.get(&(s, t)).copied().unwrap_or(0);
        if !guard {
            return (due > 0).then_some(due);
        }
        if self.star && p.term == q.term {
            return None;
        }
        for &x in &a.ids[..a.selected] {
            for &y in &b.ids[..b.selected] {
                if !self.star || x != y {
                    return Some(if (x, y) == (p.term, q.term) { due } else { 0 });
                }
            }
        }
        unreachable!()
    }
}

#[derive(Default)]
struct Counters {
    events: [usize; 2],
    ends: usize,
    starts: [usize; 2],
    meetings: usize,
    pairs: usize,
    cells: usize,
    reuse: usize,
    mass: u128,
}

#[derive(Default)]
struct Cursor {
    pending: VecDeque<usize>,
    seen: HashSet<usize>,
    first: HashMap<usize, usize>,
    labels: HashSet<usize>,
    index: usize,
    emitted: HashSet<usize>,
    minima: HashMap<usize, usize>,
    future: HashMap<usize, usize>,
    promised: HashSet<usize>,
    initialized: bool,
    last: Option<usize>,
}

impl Cursor {
    fn acquire(&mut self, root: Endpoint, d: usize, count: &mut Counters) {
        if self.seen.is_empty() {
            self.pending.push_back(root.class);
            self.seen.insert(root.class);
            count.starts[d] += 1;
        }
    }

    fn direct(&self, target: Endpoint, guard: bool) -> bool {
        self.first.get(&target.class).is_some_and(|origin| {
            !guard || Some(origin) != self.pending.front() || self.last.unwrap() >= target.term
        })
    }

    fn exhausted(&self) -> bool {
        self.pending.is_empty()
    }

    fn step(
        &mut self,
        g: &Graph,
        d: usize,
        mode: Mode,
        meet: bool,
        count: &mut Counters,
    ) -> Option<usize> {
        let origin = self.pending[0];
        if mode == Mode::Cover && !self.initialized {
            self.initialized = true;
            self.promised.extend(&g.lists[d][origin]);
        }
        count.events[d] += 1;
        while let Some(&x) = g.lists[d][origin].get(self.index) {
            self.index += 1;
            let next = g.key(mode, d, x);
            let owner = g.key(mode, 1 - d, x);
            let live = next < g.minimum.len();
            let first = mode == Mode::Marks && live && self.emitted.insert(next);
            let mut enqueue = live || matches!(mode, Mode::Raw | Mode::Group | Mode::Coalesced);
            let keep = match mode {
                Mode::Raw | Mode::Group => true,
                Mode::Coalesced => g.minimum[x],
                Mode::Cells => x == owner || (live && g.minimum[x]),
                Mode::Marks => x == owner || first,
                Mode::First => {
                    let smaller = live && self.minima.get(&next).is_none_or(|&least| x < least);
                    if smaller {
                        self.minima.insert(next, x);
                    }
                    smaller || !self.first.contains_key(&owner)
                }
                Mode::Cover => {
                    let mut improves = false;
                    enqueue = false;
                    // Scan original rows. Never use the worker's compressed
                    // cut, lookup tables, or frozen directory of aliases.
                    for &v in &g.lists[d][x] {
                        if self.future.get(&v).is_none_or(|&old| x < old) {
                            self.future.insert(v, x);
                            improves = true;
                        }
                        enqueue |= self.promised.insert(v);
                    }
                    assert!(!enqueue || improves);
                    improves || !self.first.contains_key(&owner)
                }
            };
            if !keep {
                continue;
            }
            self.last = Some(x);
            self.first.entry(owner).or_insert(origin);
            if meet {
                self.labels.insert(x);
            }
            if enqueue && self.seen.insert(next) {
                self.pending.push_back(next);
            }
            return Some(x);
        }
        self.emitted.clear();
        self.index = 0;
        self.last = None;
        self.pending.pop_front();
        count.ends += 1;
        None
    }
}

struct Run<'a> {
    g: &'a Graph,
    mode: Mode,
    policy: Policy,
    guard: bool,
    log: Counters,
}

impl Run<'_> {
    fn decide(&mut self, axes: &mut [HashMap<usize, Cursor>; 2], a: Endpoint, b: Endpoint) -> bool {
        let [left, right] = axes;
        if self.policy == Policy::Reverse {
            let r = right.entry(b.class).or_default();
            r.acquire(b, 1, &mut self.log);
            while !r.direct(a, self.guard) && !r.exhausted() {
                r.step(self.g, 1, self.mode, false, &mut self.log);
            }
            return r.direct(a, self.guard);
        }
        let f = left.entry(a.class).or_default();
        f.acquire(a, 0, &mut self.log);
        if self.policy == Policy::Forward {
            while !f.direct(b, self.guard) && !f.exhausted() {
                f.step(self.g, 0, self.mode, false, &mut self.log);
            }
            return f.direct(b, self.guard);
        }
        if f.direct(b, self.guard) || f.exhausted() {
            return f.direct(b, self.guard);
        }
        let r = right.entry(b.class).or_default();
        r.acquire(b, 1, &mut self.log);
        if r.direct(a, self.guard) || r.exhausted() {
            return r.direct(a, self.guard);
        }
        let meet = self.policy == Policy::Meeting;
        if meet && !f.labels.is_disjoint(&r.labels) {
            self.log.meetings += 1;
            return true;
        }
        loop {
            let x = f.step(self.g, 0, self.mode, meet, &mut self.log);
            let y = r.step(self.g, 1, self.mode, meet, &mut self.log);
            if f.direct(b, self.guard) || r.direct(a, self.guard) {
                return true;
            }
            if f.exhausted() || r.exhausted() {
                return false;
            }
            if meet
                && (x.is_some_and(|v| r.labels.contains(&v))
                    || y.is_some_and(|v| f.labels.contains(&v)))
            {
                self.log.meetings += 1;
                return true;
            }
        }
    }

    fn emit(mut self, demand: &Demand) {
        let mut state = [HashMap::new(), HashMap::new()];
        let left = demand.left.endpoints(self.guard);
        let right = demand.right.endpoints(self.guard);
        let diagonal: u128 = demand.diagonal.values().sum();
        self.log.mass = diagonal;
        for &s in &left {
            for &t in &right {
                if let Some(due) = demand.amount(s, t, self.guard) {
                    let old = self.log.events;
                    self.log.pairs += 1;
                    self.log.cells += usize::from(due > 0);
                    if self.decide(&mut state, s, t) {
                        self.log.mass += due;
                    }
                    self.log.reuse += usize::from(old == self.log.events);
                }
            }
        }
        let c = self.log;
        println!(
            "{:?} {:?} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {}",
            self.mode,
            self.policy,
            u8::from(demand.star),
            u8::from(self.guard),
            c.mass,
            diagonal,
            c.cells,
            c.pairs,
            c.events[0],
            c.events[1],
            c.starts[0],
            c.starts[1],
            c.ends,
            c.meetings,
            c.reuse,
            demand.collisions,
            left.len(),
            right.len()
        );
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
        Mode::First,
        Mode::Cover,
    ] {
        if matches!(mode, Mode::Cells | Mode::Group | Mode::Coalesced) {
            continue;
        }
        for star in [false] {
            let demand = Demand::new(&graph, mode, &bags, star);
            for policy in [
                Policy::Forward,
                Policy::Reverse,
                Policy::Paired,
                Policy::Meeting,
            ] {
                if policy != Policy::Meeting {
                    continue;
                }
                for guard in [mode != Mode::Raw] {
                    Run {
                        g: &graph,
                        mode,
                        policy,
                        guard,
                        log: Counters::default(),
                    }
                    .emit(&demand);
                }
            }
        }
    }
    Ok(())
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
