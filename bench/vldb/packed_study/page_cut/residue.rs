//! Two weighted prefix histograms over cumulative body and entry remainders.
//! Each positive insertion copies one nine-bit path; old prefixes stay immutable.
#[derive(Clone, Copy, Default)]
struct Node {
    child: [u32; 2],
    sum: u64,
}

pub(super) struct Histogram {
    nodes: Vec<Node>,
    roots: Vec<u32>,
}

impl Histogram {
    pub(super) fn new(n: usize) -> Self {
        let mut nodes = Vec::with_capacity(1 + 10 * n);
        nodes.push(Node::default());
        Self {
            nodes,
            roots: vec![0],
        }
    }

    pub(super) fn push(&mut self, value: usize, mass: u64) {
        let mut source = *self.roots.last().unwrap();
        if mass == 0 {
            self.roots.push(source);
            return;
        }
        self.roots.push(self.nodes.len() as u32);
        for bit in (0..=9).rev() {
            let mut node = self.nodes[source as usize];
            node.sum += mass;
            if bit != 0 {
                let side = value >> (bit - 1) & 1;
                source = node.child[side];
                node.child[side] = self.nodes.len() as u32 + 1;
            }
            self.nodes.push(node);
        }
    }

    pub(super) fn above(&self, begin: usize, end: usize, key: usize) -> i128 {
        let mut a = self.roots[begin];
        let mut b = self.roots[end];
        let mut sum = 0;
        for bit in (0..9).rev() {
            if a == b {
                break;
            }
            let side = key >> bit & 1;
            let left = self.nodes[a as usize];
            let right = self.nodes[b as usize];
            if side == 0 {
                sum += self.nodes[right.child[1] as usize].sum
                    - self.nodes[left.child[1] as usize].sum;
            }
            a = left.child[side];
            b = right.child[side];
        }
        i128::from(sum)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn strict_remainders_and_zero_weights() {
        let mut index = Histogram::new(519);
        let mut points = Vec::new();
        for i in 0..519 {
            let value = (93 * i + 17) * 13;
            let mass = (i % 13) as u64;
            index.push(value, mass);
            points.push((value % 512, mass));
        }
        for (lo, hi) in [(0, 0), (0, 519), (11, 57), (7, 9), (513, 519)] {
            for key in 0..512 {
                let expected: u64 = points[lo..hi]
                    .iter()
                    .filter(|(x, _)| *x > key)
                    .map(|p| p.1)
                    .sum();
                assert_eq!(index.above(lo, hi, key + 512), i128::from(expected));
            }
        }
    }
}
