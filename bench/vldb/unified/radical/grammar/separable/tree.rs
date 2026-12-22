//! Rank navigation through a bounded page. Each internal production
//! has a six-bit split and two signs for the role orders PSO and OSP.
//! SPO is canonical. A zero command means the whole subtree agrees.
use super::{column::Column, invalid, prefix};
use crate::contract::{Order, Triple, Work};
use std::io;
use std::ops::Range;

#[derive(Clone, Copy)]
pub(super) struct Tree<'a> {
    roles: [Column<'a>; 3],
    explicit: u64,
    bytes: &'a [u8],
}

#[derive(Clone, Copy)]
pub(super) struct Node {
    at: [usize; 3],
    n: usize,
    slot: usize,
}

impl Node {
    pub fn block(start: usize, n: usize, number: usize) -> Self {
        Self {
            at: [start; 3],
            n,
            slot: start - number,
        }
    }
    pub fn start(self) -> usize {
        self.at[0]
    }
    pub fn len(self) -> usize {
        self.n
    }

    fn children(self, command: u8) -> [Self; 2] {
        let left = (command & 63) as usize;
        let right = self.n - left;
        let flips = command >> 5 & 6;
        let mut a = self.at;
        let mut b = self.at;
        for i in 0..3 {
            if flips & (1 << i) == 0 {
                b[i] += left;
            } else {
                a[i] += right;
            }
        }
        [
            Self {
                at: a,
                n: left,
                slot: self.slot + 1,
            },
            Self {
                at: b,
                n: right,
                slot: self.slot + left,
            },
        ]
    }
}

#[derive(Clone, Copy, Default)]
pub(super) struct Hit {
    pub first: usize,
    pub count: usize,
}

/// Swap the adjacent pieces [first,cut) and [cut,end).
/// Neither child changes its internal order.
struct Middle {
    first: usize,
    cut: usize,
    end: usize,
}

impl Middle {
    fn to_output(&self, i: usize) -> usize {
        if i < self.first || i >= self.end {
            i
        } else if i < self.cut {
            i + (self.end - self.cut)
        } else {
            i - (self.cut - self.first)
        }
    }
    fn from_output(&self, i: usize) -> usize {
        if i < self.first || i >= self.end {
            i
        } else if i - self.first < self.end - self.cut {
            i + (self.cut - self.first)
        } else {
            i - (self.end - self.cut)
        }
    }
    fn merged(self, a: Hit, b: Hit) -> Hit {
        let left = if a.count == 0 {
            usize::MAX
        } else {
            self.to_output(a.first)
        };
        let right = if b.count == 0 {
            usize::MAX
        } else {
            self.to_output(self.cut + b.first)
        };
        let count = a.count + b.count;
        Hit {
            first: if count == 0 { 0 } else { left.min(right) },
            count,
        }
    }
}

impl<'a> Tree<'a> {
    pub fn new(roles: [Column<'a>; 3], explicit: u64, bytes: &'a [u8]) -> Self {
        Self {
            roles,
            explicit,
            bytes,
        }
    }

    fn command(self, node: Node, w: &mut Work) -> u8 {
        if node.n <= 1 {
            return 0;
        }
        self.code_at(node.slot, w)
    }
    fn code_at(self, slot: usize, w: &mut Work) -> u8 {
        if self.explicit & (1 << slot) == 0 {
            return 0;
        }
        let i = (self.explicit & prefix(slot)).count_ones() as usize;
        w.read_bytes += 1;
        self.bytes[i]
    }

    fn middle(self, node: Node, code: u8, order: Order) -> Middle {
        let [x, y, _] = order;
        let cut = (code & 63) as usize;
        let flips = code >> 5 & 6;
        let exchange = if flips & (1 << x) != 0 {
            0..node.n
        } else if flips & (1 << y) != 0 {
            self.roles[x].crossing(node.at[x], node.n, cut)
        } else {
            cut..cut
        };
        Middle {
            first: exchange.start,
            cut,
            end: exchange.end,
        }
    }

    fn navigate(self, mut node: Node, order: Order, mut offset: usize, w: &mut Work) -> [usize; 3] {
        debug_assert!(offset < node.n);
        loop {
            let code = self.command(node, w);
            if code == 0 {
                return node.at.map(|v| v + offset);
            }
            offset = self.middle(node, code, order).from_output(offset);
            let pair = node.children(code);
            if offset < pair[0].n {
                node = pair[0];
            } else {
                offset -= pair[0].n;
                node = pair[1];
            }
        }
    }
    pub fn row(self, node: Node, order: Order, i: usize, w: &mut Work) -> Triple {
        let positions = self.navigate(node, order, i, w);
        w.decoded += 1;
        std::array::from_fn(|k| self.roles[k].get(positions[k], w))
    }
    /// A packet's primary rank already gives the primary ID. Two or
    /// three fields require finding the actual leaf. Save its tail
    /// position in the two-field case to avoid walking the tree twice.
    pub fn offer<const D: usize>(
        self,
        node: Node,
        order: Order,
        i: usize,
        w: &mut Work,
    ) -> ([u64; D], u8) {
        let positions = if D == 1 {
            [node.at[order[0]] + i; 3]
        } else {
            self.navigate(node, order, i, w)
        };
        let key = std::array::from_fn(|j| {
            let role = order[j];
            self.roles[role].get(positions[role], w)
        });
        if D == 3 {
            w.decoded += 1;
        }
        (key, positions[order[2]] as u8)
    }

    pub fn finish<const D: usize>(
        self,
        node: Node,
        order: Order,
        i: usize,
        key: [u64; D],
        tail: u8,
        w: &mut Work,
    ) -> Triple {
        let positions = if D == 1 {
            self.navigate(node, order, i, w)
        } else {
            [tail as usize; 3]
        };
        let mut row = [0; 3];
        for (j, role) in order.into_iter().enumerate() {
            row[role] = if j < D {
                key[j]
            } else {
                self.roles[role].get(positions[role], w)
            };
        }
        if D < 3 {
            w.decoded += 1;
        }
        row
    }
    pub fn tail(self, node: Node, order: Order, i: usize, w: &mut Work) -> u64 {
        let positions = self.navigate(node, order, i, w);
        let k = order[2];
        self.roles[k].get(positions[k], w)
    }

    /// Count arbitrary intersections of rank windows. For a prefix
    /// and next-coordinate interval the result is one contiguous slice
    /// in the requested order, so its first rank also supports seek.
    fn clipped(self, node: Node, order: Order, bounds: &[Range<usize>; 3], w: &mut Work) -> Hit {
        let mut first = 0;
        let mut end = node.n;
        for (r, portion) in bounds.iter().enumerate() {
            let base = node.at[r];
            if portion.start >= base + node.n || portion.end <= base {
                return Hit::default();
            }
            first = first.max(portion.start.saturating_sub(base));
            end = end.min(portion.end - base);
        }
        if first == 0 && end == node.n {
            return Hit {
                first: 0,
                count: node.n,
            };
        }
        let code = self.command(node, w);
        if code == 0 {
            return Hit {
                first,
                count: end.saturating_sub(first),
            };
        }
        let pair = node.children(code);
        let a = self.clipped(pair[0], order, bounds, w);
        let b = self.clipped(pair[1], order, bounds, w);
        self.middle(node, code, order).merged(a, b)
    }
    pub fn restrict(self, node: Node, order: Order, lo: Triple, hi: Triple, w: &mut Work) -> Hit {
        let mut bounds: [Range<usize>; 3] = std::array::from_fn(|_| 0..0);
        for r in order {
            let interval = self.roles[r].interval(node.at[r], node.n, lo[r], hi[r], w);
            if interval.is_empty() {
                return Hit::default();
            }
            bounds[r] = interval;
        }
        self.clipped(node, order, &bounds, w)
    }

    pub fn subject(self, i: usize, w: &mut Work) -> u64 {
        self.roles[0].get(i, w)
    }

    pub fn may_match(self, lo: Triple, hi: Triple) -> bool {
        (0..3).all(|i| self.roles[i].may_match(lo[i], hi[i]))
    }

    fn legal(
        self,
        node: Node,
        prior: &mut Option<Triple>,
        w: &mut Work,
        leading: bool,
    ) -> io::Result<bool> {
        let code = self.command(node, w);
        if code == 0 {
            for i in 1..node.n.saturating_sub(1) {
                if self.code_at(node.slot + i, w) != 0 {
                    return Err(invalid());
                }
            }
            for i in 0..node.n {
                let row = std::array::from_fn(|k| self.roles[k].get(node.at[k] + i, w));
                if prior.is_some_and(|v| v >= row) {
                    return Err(invalid());
                }
                *prior = Some(row);
            }
            return Ok(false);
        }
        let span = (code & 63) as usize;
        if span == 0 || span >= node.n {
            return Err(invalid());
        }
        let [a, b] = node.children(code);
        let mixed = code >= 64;
        let flips = (code >> 5) & 6;
        for k in 0..3 {
            let column = self.roles[k];
            if flips & (1 << k) != 0 {
                if column.get(a.at[k], w) <= column.get(b.at[k] + b.n - 1, w) {
                    return Err(invalid());
                }
            } else {
                let l = column.get(a.at[k] + a.n - 1, w);
                let r = column.get(b.at[k], w);
                if l > r || !leading && mixed && l == r && !column.constant(node.at[k], node.n) {
                    return Err(invalid());
                }
            }
        }
        let left = self.legal(a, prior, w, leading)?;
        let right = self.legal(b, prior, w, leading)?;
        if !mixed && !left && !right {
            return Err(invalid());
        }
        Ok(true)
    }
    pub fn validate(
        self,
        root: Node,
        prior: &mut Option<Triple>,
        w: &mut Work,
        leading: bool,
    ) -> io::Result<()> {
        self.legal(root, prior, w, leading).map(drop)
    }
}
