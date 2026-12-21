//! Deterministic first-overflow branching. A DFS record consists of edge+1
//! (zero for root) on entry and 0xff00 plus the stopping reason on exit.
use super::{Graph, Starts, UNIT, dual::Bound};
use std::{cmp::Reverse, fmt::Write};

const NODES: usize = 32_768;
const EVENTS: usize = 12_000_000;
const OPTIONS: usize = 1_000_000;
const DEPTH: usize = 64;

#[derive(Clone, Copy, Debug)]
pub(super) enum Mode {
    Capacity,
    Future,
    Ordered,
}

impl Mode {
    pub(super) const ALL: [Self; 3] = [Self::Capacity, Self::Future, Self::Ordered];
}

#[derive(Clone, Copy)]
struct State {
    time: usize,
    used: usize,
    starts: Starts,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[repr(u16)]
enum Stop {
    Complete,
    Matched,
    Cardinality,
    Capacity,
    Price,
    Improved,
    Nodes,
    Events,
    Options,
    Depth,
}

pub(super) struct Result {
    pub(super) best: usize,
    pub(super) cuts: Vec<usize>,
    log: Vec<u16>,
    nodes: usize,
    events: usize,
    options: usize,
    pressure: usize,
    stop: Stop,
}

impl Result {
    pub(super) fn report(self, mode: Mode) {
        let mut text = String::new();
        for x in self.log {
            write!(text, "{x:04x}").unwrap();
        }
        println!(
            "run {mode:?} {:?} {} {} {} {} {}",
            self.stop, self.best, self.nodes, self.events, self.options, self.pressure
        );
        print!("cuts");
        for i in self.cuts {
            print!(" {i}");
        }
        println!("\ntrace {text}");
    }
}

struct Tree<'a> {
    graph: &'a Graph,
    bound: &'a Bound,
    mode: Mode,
    lower: usize,
    path: Vec<usize>,
    result: Result,
}

impl Tree<'_> {
    fn enter(&mut self, state: State) -> Stop {
        if self.result.nodes == NODES {
            return Stop::Nodes;
        }
        self.result.nodes += 1;
        self.result
            .log
            .push(self.path.last().map_or(0, |&d| d as u16 + 1));
        let stop = self.visit(state);
        self.result.log.push(0xff00 + stop as u16);
        stop
    }

    fn visit(&mut self, mut state: State) -> Stop {
        let g = self.graph;
        let depth = self.path.len();
        if self.result.best == self.lower {
            return Stop::Matched;
        }
        if g.ends.len() + depth >= self.result.best {
            return Stop::Cardinality;
        }
        while state.time < g.n() {
            if self.result.events == EVENTS {
                return Stop::Events;
            }
            self.result.events += 1;
            let i = g.order[state.time];
            let c = g.chain[i];
            let s = state.starts[c] as usize;
            let remaining = state.used - g.bytes(s, i);
            let issued = g.issue(s, i);
            if remaining + issued > g.budget {
                self.result.pressure += 1;
                return self.fork(state);
            }
            state.used = remaining + if i + 1 == g.ends[c] { 0 } else { issued };
            state.time += 1;
        }
        assert_eq!(state.used, 0);
        self.result.best = g.ends.len() + depth;
        assert!(self.lower <= self.result.best);
        self.result.cuts.clone_from(&self.path);
        Stop::Improved
    }

    fn fork(&mut self, state: State) -> Stop {
        let g = self.graph;
        let depth = self.path.len();
        let (cap, price) = self.bound.evaluate(g, &state.starts, state.time, depth);
        if cap >= self.result.best {
            return Stop::Capacity;
        }
        if !matches!(self.mode, Mode::Capacity) && price > (self.result.best - 1) as i128 * UNIT {
            return Stop::Price;
        }
        if depth == DEPTH {
            return Stop::Depth;
        }
        let incoming = g.chain[g.order[state.time]];
        let mut children = Vec::new();
        for c in 0..g.ends.len() {
            let k = g.clock[state.time][c] as usize;
            let s = state.starts[c] as usize;
            if k == g.ends[c] {
                continue;
            }
            let mut child = state;
            let (edge, relief) = if c != incoming {
                if s == k {
                    continue;
                }
                // Stop this waiting run after its most recent rank.
                (k - 1, g.bytes(s, k))
            } else {
                let charged = g.issue(s, k);
                if charged == 0 {
                    continue;
                }
                if g.staged && s < k {
                    // Closing at k could still require the whole append.
                    // Detach the incoming body, then retry its event.
                    (k - 1, charged - g.issue(k, k))
                } else {
                    // Direct completion or a staged singleton bypass.
                    child.time += 1;
                    (k, charged)
                }
            };
            if self.result.options == OPTIONS {
                return Stop::Options;
            }
            self.result.options += 1;
            assert!(edge + 1 < g.ends[c]);
            child.starts[c] = (edge + 1) as u16;
            child.used -= g.bytes(s, k);
            let score = if matches!(self.mode, Mode::Ordered) {
                self.bound
                    .evaluate(g, &child.starts, child.time, depth + 1)
                    .1
            } else {
                0
            };
            children.push((
                (score, Reverse(relief), Reverse(g.at[edge + 1]), edge),
                child,
            ));
        }
        assert!(!children.is_empty());
        children.sort_unstable_by_key(|entry| entry.0);
        for ((_, _, _, edge), child) in children {
            self.path.push(edge);
            let why = self.enter(child);
            self.path.pop();
            if matches!(
                why,
                Stop::Nodes | Stop::Events | Stop::Options | Stop::Depth
            ) {
                return why;
            }
            if self.result.best == self.lower {
                return Stop::Matched;
            }
        }
        Stop::Complete
    }
}

pub(super) fn solve(g: &Graph, bound: &Bound, mode: Mode, best: usize, lower: usize) -> Result {
    let mut tree = Tree {
        graph: g,
        bound,
        mode,
        lower,
        path: Vec::with_capacity(DEPTH),
        result: Result {
            best,
            cuts: Vec::new(),
            log: Vec::new(),
            nodes: 0,
            events: 0,
            options: 0,
            pressure: 0,
            stop: Stop::Complete,
        },
    };
    let start = State {
        time: 0,
        used: 0,
        starts: g.clock[0],
    };
    tree.result.stop = tree.enter(start);
    assert_eq!(tree.result.log.len(), 2 * tree.result.nodes);
    tree.result
}
