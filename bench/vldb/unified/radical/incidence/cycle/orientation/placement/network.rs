//! Positive groups imply dirty lines. Contract a group whose gain
//! exceeds the cost of all its own lines. The residual network solves
//! joint decisions exactly and emits the least optimal assignment.
use super::table::Table;
use super::LINE_PRICE;

const INF: usize = usize::MAX;
const SOURCE: usize = 0;
const SINK: usize = 1;
const GROUP: usize = 2;

#[derive(Clone, Copy)]
struct Edge {
    to: usize,
    next: usize,
    capacity: u64,
}

pub(super) struct Residual {
    head: Table<usize>,
    path: Table<usize>,
    queue: Table<usize>,
    arcs: Table<Edge>,
    searches: u64,
    visits: u128,
}
impl Residual {
    pub fn bound(nodes: usize, arcs: usize) -> usize {
        3 * nodes * size_of::<usize>() + 2 * arcs * size_of::<Edge>()
    }
    fn new(slots: usize, lines: usize, links: usize) -> Self {
        Self::allocate(GROUP + slots + lines, slots + lines + links)
    }
    pub fn allocate(nodes: usize, arcs: usize) -> Self {
        Self {
            head: Table::filled(nodes, INF),
            path: Table::filled(nodes, INF),
            queue: Table::allocate(nodes),
            arcs: Table::allocate(2 * arcs),
            searches: 0,
            visits: 0,
        }
    }
    pub fn arc(&mut self, a: usize, b: usize, price: u64) {
        let i = self.arcs.push(Edge {
            to: b,
            next: self.head.get(a),
            capacity: price,
        });
        self.head.set(a, i);
        let j = self.arcs.push(Edge {
            to: a,
            next: self.head.get(b),
            capacity: 0,
        });
        self.head.set(b, j);
    }
    pub fn reached(&self, v: usize) -> bool {
        self.path.get(v) != INF
    }
    fn search(&mut self) -> bool {
        self.searches += 1;
        for i in 0..self.queue.len() {
            self.path.set(self.queue.get(i), INF);
        }
        self.queue.clear();
        self.path.set(SOURCE, 0);
        self.queue.push(SOURCE);
        let mut first = 0;
        while first < self.queue.len() {
            let v = self.queue.get(first);
            first += 1;
            let mut j = self.head.get(v);
            while j != INF {
                let e = self.arcs.get(j);
                self.visits += 1;
                if e.capacity != 0 && !self.reached(e.to) {
                    self.path.set(e.to, j);
                    self.queue.push(e.to);
                    if e.to == SINK {
                        return true;
                    }
                }
                j = e.next;
            }
        }
        false
    }
    pub fn max_flow(&mut self) -> u64 {
        let mut value = 0;
        while self.search() {
            let mut change = u64::MAX;
            let mut i = SINK;
            while i != SOURCE {
                let j = self.path.get(i);
                change = change.min(self.arcs.get(j).capacity);
                i = self.arcs.get(j ^ 1).to;
            }
            i = SINK;
            while i != SOURCE {
                let j = self.path.get(i);
                let mut a = self.arcs.get(j);
                let mut b = self.arcs.get(j ^ 1);
                a.capacity -= change;
                b.capacity += change;
                self.arcs.set(j, a);
                self.arcs.set(j ^ 1, b);
                i = b.to;
            }
            value += change;
        }
        value
    }
    pub fn report(&self) -> (usize, u128, usize, u64, u128) {
        let size = self.head.bytes() + self.path.bytes() + self.queue.bytes() + self.arcs.bytes();
        let traffic =
            self.head.traffic() + self.path.traffic() + self.queue.traffic() + self.arcs.traffic();
        (
            size,
            traffic,
            self.arcs.len() / 2,
            self.searches,
            self.visits,
        )
    }
}

pub(super) struct Closure {
    net: Residual,
    n: usize,
    chosen: Table<u64>,
    paid: Table<bool>,
    ambiguous: u64,
    forced_gain: u64,
    positive: usize,
    forced: usize,
}

pub(super) struct Result {
    pub tags: Vec<u64>,
    pub gain: u64,
    pub separate: u64,
    pub positive: usize,
    pub forced: usize,
    pub chosen: usize,
    pub capacity: usize,
    pub traffic: u128,
    pub arcs: usize,
    pub searches: u64,
    pub visits: u128,
}

impl Closure {
    pub fn ceiling(n: usize, lines: usize) -> usize {
        Self::bound(n, lines, 2 * n)
    }
    pub fn bound(n: usize, lines: usize, links: usize) -> usize {
        let nodes = GROUP + n + lines;
        Residual::bound(nodes, n + lines + links) + 8 * n.div_ceil(64) + lines * size_of::<bool>()
    }
    pub fn new(n: usize, lines: usize) -> Self {
        Self::bounded(n, lines, 2 * n)
    }
    pub fn bounded(n: usize, lines: usize, links: usize) -> Self {
        Self {
            net: Residual::new(n, lines, links),
            n,
            chosen: Table::filled(n.div_ceil(64), 0),
            paid: Table::filled(lines, false),
            ambiguous: 0,
            forced_gain: 0,
            positive: 0,
            forced: 0,
        }
    }
    fn choose(&mut self, a: usize) {
        let old = self.chosen.get(a / 64);
        self.chosen.set(a / 64, old | (1 << (a % 64)));
    }
    pub fn offer(&mut self, a: usize, gain: u64, lines: &[usize]) {
        if gain == 0 {
            return;
        }
        self.positive += 1;
        if gain > LINE_PRICE * lines.len() as u64 {
            self.choose(a);
            self.forced += 1;
            self.forced_gain += gain;
            for &line in lines {
                if !self.paid.get(line) {
                    self.paid.set(line, true);
                    self.forced_gain -= LINE_PRICE;
                }
            }
        } else {
            self.net.arc(SOURCE, GROUP + a, gain);
            self.ambiguous += gain;
            for &line in lines {
                self.net.arc(GROUP + a, GROUP + self.n + line, u64::MAX);
            }
        }
    }
    pub fn solve(mut self, independent: bool) -> Result {
        let mut count = self.forced;
        let mut value = self.forced_gain;
        if self.ambiguous != 0 {
            for line in 0..self.paid.len() {
                if !self.paid.get(line) {
                    self.net.arc(GROUP + self.n + line, SINK, LINE_PRICE);
                }
            }
            let flow = self.net.max_flow();
            value += self.ambiguous - flow;
            for a in 0..self.n {
                if self.net.reached(GROUP + a) {
                    if !independent {
                        self.choose(a);
                    }
                    count += 1;
                }
            }
        }
        let (bytes, traffic, arcs, searches, visits) = self.net.report();
        Result {
            gain: value,
            separate: self.forced_gain,
            positive: self.positive,
            forced: self.forced,
            chosen: count,
            arcs,
            searches,
            visits,
            capacity: bytes + self.chosen.bytes() + self.paid.bytes(),
            traffic: traffic + self.chosen.traffic() + self.paid.traffic(),
            tags: self.chosen.take(),
        }
    }
}

#[cfg(test)]
mod tests;
