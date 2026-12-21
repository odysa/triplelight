//! A capacitated directed graph. Node 0 is the source, node 1 the sink.
//! The graph can contain a full relation. Augment on a heap stack.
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

    fn push(&mut self, path: &mut Vec<(usize, usize, u64)>) -> u64 {
        path.clear();
        let mut v = 0;
        let mut limit = HARD;
        loop {
            if v == 1 {
                for &(from, edge, _) in path.iter() {
                    let Arc { to, reverse, .. } = self.0[from].edges[edge];
                    self.0[from].edges[edge].remaining -= limit;
                    self.0[to].edges[reverse].remaining += limit;
                }
                return limit;
            }
            let i = self.0[v].next;
            if let Some(&Arc { to, remaining, .. }) = self.0[v].edges.get(i) {
                if remaining != 0 && self.0[to].distance == self.0[v].distance + 1 {
                    path.push((v, i, limit));
                    v = to;
                    limit = limit.min(remaining);
                } else {
                    self.0[v].next += 1;
                }
            } else if let Some((parent, index, prior)) = path.pop() {
                self.0[parent].next = index + 1;
                v = parent;
                limit = prior;
            } else {
                return 0;
            }
        }
    }

    pub(super) fn solve(mut self) -> (u64, Vec<bool>) {
        let mut price = 0;
        let mut path = vec![];
        while self.levels() {
            loop {
                let sent = self.push(&mut path);
                if sent == 0 {
                    break;
                }
                price += sent;
                assert!(price < HARD, "no feasible plan");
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

#[test]
fn long_transition_path_has_no_recursive_depth_limit() {
    let mut net = Network::new();
    let mut old = 0;
    for _ in 0..65536 {
        let next = net.node();
        net.arc(old, next, 7);
        old = next;
    }
    net.arc(old, 1, 9);
    assert_eq!(net.solve().0, 7);
}
