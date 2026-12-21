//! A capacitated directed graph. Node 0 is the source, node 1 the sink.
//! The input is bounded by one tile. Capacities are integral.
use std::collections::VecDeque;

pub(super) const HARD: u64 = 1 << 61;

#[derive(Clone, Copy)]
struct Arc {
    to: usize,
    reverse: usize,
    remaining: u64,
}

#[derive(Default)]
struct Vertex {
    next: usize,
    edges: Vec<Arc>,
    distance: usize,
}

pub(super) struct Network(Vec<Vertex>);

impl Network {
    pub(super) fn new() -> Self {
        Network(vec![Vertex::default(), Vertex::default()])
    }

    pub(super) fn node(&mut self) -> usize {
        self.0.push(Vertex::default());
        self.0.len() - 1
    }

    pub(super) fn arc(&mut self, from: usize, to: usize, price: u64) {
        if price == 0 {
            return;
        }
        let a = self.0[from].edges.len();
        let b = self.0[to].edges.len();
        self.0[from].edges.push(Arc {
            to,
            reverse: b,
            remaining: price,
        });
        self.0[to].edges.push(Arc {
            to: from,
            reverse: a,
            remaining: 0,
        });
    }

    /// Unit of cost for an event. Positive events are on the source side.
    pub(super) fn fee(&mut self, event: usize, positive: bool, price: u64) {
        if positive {
            self.arc(event, 1, price);
        } else {
            self.arc(0, event, price);
        }
    }

    /// A directed arc charges exactly when the first event occurs and
    /// the second does not. Complementing both events reverses the arc.
    pub(super) fn link(&mut self, first: usize, second: usize, positive: bool, price: u64) {
        if positive {
            self.arc(first, second, price);
        } else {
            self.arc(second, first, price);
        }
    }

    fn levels(&mut self) -> bool {
        for v in &mut self.0 {
            v.distance = usize::MAX;
            v.next = 0;
        }
        self.0[0].distance = 0;
        let mut queue = VecDeque::from([0]);
        while let Some(v) = queue.pop_front() {
            let distance = self.0[v].distance + 1;
            for i in 0..self.0[v].edges.len() {
                let Arc { to, remaining, .. } = self.0[v].edges[i];
                if remaining != 0 && self.0[to].distance == usize::MAX {
                    self.0[to].distance = distance;
                    queue.push_back(to);
                }
            }
        }
        self.0[1].distance != usize::MAX
    }

    fn push(&mut self, v: usize, limit: u64) -> u64 {
        if v == 1 {
            return limit;
        }
        while self.0[v].next < self.0[v].edges.len() {
            let i = self.0[v].next;
            let Arc {
                to,
                reverse,
                remaining,
            } = self.0[v].edges[i];
            if remaining != 0 && self.0[to].distance == self.0[v].distance + 1 {
                let sent = self.push(to, limit.min(remaining));
                if sent > 0 {
                    self.0[v].edges[i].remaining -= sent;
                    self.0[to].edges[reverse].remaining += sent;
                    return sent;
                }
            }
            self.0[v].next += 1;
        }
        0
    }

    pub(super) fn solve(mut self) -> (u64, Vec<bool>) {
        let mut price = 0;
        while self.levels() {
            loop {
                let sent = self.push(0, HARD);
                if sent == 0 {
                    break;
                }
                price += sent;
                assert!(price < HARD, "no feasible tile plan");
            }
        }
        (
            price,
            self.0
                .into_iter()
                .map(|v| v.distance != usize::MAX)
                .collect(),
        )
    }
}
