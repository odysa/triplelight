//! Integral vertex cover via a capacitated directed graph. Source and
//! sink arcs encode weights. Interior vertices can carry many paths.
use std::collections::VecDeque;

const NONE: usize = usize::MAX;
const SOURCE: usize = 0;
const SINK: usize = 1;

struct Arc {
    to: usize,
    next: usize,
    capacity: u128,
}

pub(super) struct Network {
    first: Vec<usize>,
    edges: Vec<Arc>,
    infinite: u128,
}

pub(super) struct Cut {
    pub reachable: Vec<bool>,
    pub value: u128,
    pub arcs: usize,
    pub phases: usize,
}

impl Network {
    pub fn new(terminals: usize, unit: u128) -> Self {
        Self {
            first: vec![NONE; 2],
            edges: Vec::with_capacity(2 * terminals),
            infinite: terminals as u128 * unit + 1,
        }
    }

    fn node(&mut self) -> usize {
        self.first.push(NONE);
        self.first.len() - 1
    }

    fn edge(&mut self, from: usize, to: usize, capacity: u128) {
        let f = self.edges.len();
        self.edges.push(Arc {
            to,
            next: self.first[from],
            capacity,
        });
        self.edges.push(Arc {
            to: from,
            next: self.first[to],
            capacity: 0,
        });
        self.first[from] = f;
        self.first[to] = f + 1;
    }

    pub fn source(&mut self, cost: u128) -> usize {
        let id = self.node();
        self.edge(SOURCE, id, cost);
        id
    }

    pub fn destination(&mut self, cost: u128) -> usize {
        let id = self.node();
        self.edge(id, SINK, cost);
        id
    }

    pub fn link(&mut self, from: usize, to: usize) {
        self.edge(from, to, self.infinite);
    }

    pub fn union(&mut self, a: usize, b: usize) -> usize {
        let parent = self.node();
        self.link(parent, a);
        self.link(parent, b);
        parent
    }

    fn layers(&self, level: &mut [usize], queue: &mut VecDeque<usize>) -> bool {
        level.fill(NONE);
        level[SOURCE] = 0;
        queue.push_back(SOURCE);
        while let Some(v) = queue.pop_front() {
            let mut arc = self.first[v];
            while arc != NONE {
                let e = &self.edges[arc];
                if e.capacity > 0 && level[e.to] == NONE {
                    level[e.to] = level[v] + 1;
                    queue.push_back(e.to);
                }
                arc = e.next;
            }
        }
        level[SINK] != NONE
    }

    // Iterative blocking-flow search. Saturate at least one admissible arc
    // on each path, including paths that use reverse residual arcs.
    fn send(&mut self, level: &mut [usize], next: &mut [usize], path: &mut Vec<usize>) -> u128 {
        path.clear();
        let mut v = SOURCE;
        while v != SINK {
            while next[v] != NONE {
                let edge = &self.edges[next[v]];
                if edge.capacity > 0 && level[edge.to] == level[v] + 1 {
                    break;
                }
                next[v] = edge.next;
            }
            if next[v] == NONE {
                level[v] = NONE;
                let Some(arc) = path.pop() else { return 0 };
                v = self.edges[arc ^ 1].to;
            } else {
                path.push(next[v]);
                v = self.edges[next[v]].to;
            }
        }
        let amount = path.iter().map(|&e| self.edges[e].capacity).min().unwrap();
        for &arc in path.iter() {
            self.edges[arc].capacity -= amount;
            self.edges[arc ^ 1].capacity += amount;
        }
        amount
    }

    pub fn cut(mut self) -> Cut {
        let n = self.first.len();
        let mut levels = vec![NONE; n];
        let mut next = vec![NONE; n];
        let mut path = Vec::new();
        let mut queue = VecDeque::new();
        let mut value = 0;
        let mut phases = 0;
        while self.layers(&mut levels, &mut queue) {
            phases += 1;
            next.copy_from_slice(&self.first);
            loop {
                let sent = self.send(&mut levels, &mut next, &mut path);
                if sent == 0 {
                    break;
                }
                value += sent;
            }
        }
        Cut {
            reachable: levels.into_iter().map(|d| d != NONE).collect(),
            value,
            arcs: self.edges.len() / 2,
            phases,
        }
    }
}
