//! Build separable blocks directly from canonical triples. A frame is a
//! left sibling on the current right spine. Its window includes the
//! constraints of all earlier frames. No auxiliary order is sorted.
use super::{Policy, PAGE};
use crate::contract::Triple;

#[derive(Clone, Copy)]
struct Extrema {
    low: Triple,
    high: Triple,
}

impl Extrema {
    fn merged(a: Self, b: Self) -> Self {
        Self {
            low: std::array::from_fn(|i| a.low[i].min(b.low[i])),
            high: std::array::from_fn(|i| a.high[i].max(b.high[i])),
        }
    }
}

#[derive(Clone, Copy)]
struct Window {
    low: [i128; 3],
    high: [i128; 3],
}

impl Window {
    const ALL: Self = Self {
        low: [0; 3],
        high: [u64::MAX as i128; 3],
    };
    fn accepts(self, value: Triple) -> bool {
        (0..3).all(|i| self.low[i] <= value[i] as i128 && value[i] as i128 <= self.high[i])
    }

    fn adding(mut self, e: Extrema, signs: [i8; 3], leading: bool) -> Self {
        let mixed = !leading && signs.contains(&-1);
        for (i, sign) in signs.into_iter().enumerate() {
            if sign >= 0 {
                let open = mixed && sign > 0;
                self.low[i] = self.low[i].max(e.high[i] as i128 + i128::from(open));
            }
            if sign < 0 || mixed && sign == 0 {
                self.high[i] = self.high[i].min(e.low[i] as i128 - i128::from(sign < 0));
            }
        }
        self
    }
}

struct Frame {
    id: usize,
    flips: u8,
    window: Window,
}

struct Tree {
    extent: Extrema,
    // Size one is a leaf, so both child IDs are ignored.
    first: usize,
    n: usize,
    children: [usize; 2],
    flips: u8,
}

impl Tree {
    fn leaf(source: &[Triple], i: usize) -> Self {
        let extent = Extrema {
            low: source[i],
            high: source[i],
        };
        Self {
            extent,
            first: i,
            n: 1,
            children: [0, 0],
            flips: 0,
        }
    }

    fn close(nodes: &mut Vec<Self>, left: Frame, right: usize) -> usize {
        let (a, b) = (&nodes[left.id], &nodes[right]);
        debug_assert_eq!(a.first + a.n, b.first);
        nodes.push(Self {
            extent: Extrema::merged(a.extent, b.extent),
            first: a.first,
            n: a.n + b.n,
            children: [left.id, right],
            flips: left.flips,
        });
        nodes.len() - 1
    }
}

/// Role-leading positions in SPO, PSO and OSP. Two sign bits suffice
/// because these break all ties using canonical priority.
pub(super) struct Forest {
    pub roots: u64,
    pub lanes: [[u64; PAGE]; 3],
    pub controls: [u8; PAGE],
}

impl Forest {
    fn place(&mut self, nodes: &[Tree], id: usize, slot: usize, at: [usize; 3]) -> bool {
        let node = &nodes[id];
        if node.n == 1 {
            for (i, pos) in at.into_iter().enumerate() {
                self.lanes[i][pos] = node.extent.low[i];
            }
            return false;
        }
        let [left, right] = node.children;
        let (l, r) = (nodes[left].n, nodes[right].n);
        let mut a = at;
        let mut b = at;
        for i in 0..3 {
            if node.flips & (1 << i) == 0 {
                b[i] += l;
            } else {
                a[i] += r;
            }
        }
        let l_active = self.place(nodes, left, slot + 1, a);
        let r_active = self.place(nodes, right, slot + l, b);
        // A whole monotone subtree is implicit. Every order agrees.
        if node.flips == 0 && !l_active && !r_active {
            return false;
        }
        self.controls[slot] = l as u8 | (node.flips << 5);
        true
    }

    pub fn new(rows: &[Triple], mode: Policy) -> Self {
        assert!(!rows.is_empty() && rows.len() <= PAGE);
        let limit = match mode {
            Policy::Points => 1,
            Policy::Pairs => 2,
            Policy::Greedy | Policy::Projected(_) | Policy::Leading(_) => PAGE,
        };
        let mut result = Self {
            roots: 0,
            lanes: [[0; PAGE]; 3],
            controls: [0; PAGE],
        };
        let mut path: Vec<Frame> = Vec::with_capacity(rows.len());
        let mut nodes = Vec::with_capacity(rows.len() * 2);
        let mut start = 0;
        for j in 1..=rows.len() {
            let mut tree = nodes.len();
            nodes.push(Tree::leaf(rows, j - 1));
            if j < rows.len() && j - start < limit {
                let next = rows[j];
                let signs = std::array::from_fn(|i| next[i].cmp(&rows[j - 1][i]) as i8);
                let flips = 2 * u8::from(signs[1] < 0) + 4 * u8::from(signs[2] < 0);
                let mut possible = true;
                while let Some(prior) = path.last() {
                    if prior.window.accepts(next) {
                        break;
                    }
                    if !Window::ALL
                        .adding(nodes[prior.id].extent, signs, mode.leading())
                        .accepts(next)
                    {
                        possible = false;
                        break;
                    }
                    tree = Tree::close(&mut nodes, path.pop().unwrap(), tree);
                }
                if possible {
                    let inherited = path.last().map_or(Window::ALL, |x| x.window);
                    let window = inherited.adding(nodes[tree].extent, signs, mode.leading());
                    debug_assert!(window.accepts(next));
                    path.push(Frame {
                        id: tree,
                        flips,
                        window,
                    });
                    continue;
                }
            }
            while let Some(prior) = path.pop() {
                tree = Tree::close(&mut nodes, prior, tree);
            }
            let slot = start - result.roots.count_ones() as usize;
            result.roots |= 1 << start;
            result.place(&nodes, tree, slot, [start; 3]);
            start = j;
        }
        result
    }
}
