//! Eliminate every endpoint pair that participates only in its own
//! ordered chain. Adjacent retained decisions share a 2 by 2 transfer
//! table. Store four one-bit predecessors per pair to recover the plan.
use super::super::{
    cut::{Network, HARD},
    Prices,
};

const RECORD_BYTES: u64 = 12;

fn unary(net: &mut Network, node: usize, positive: bool, off: u64, on: u64) {
    net.fee(node, positive == (on >= off), on.abs_diff(off));
}

fn charge(
    net: &mut Network,
    positive: bool,
    left: Option<usize>,
    right: Option<usize>,
    table: [[u64; 2]; 2],
) {
    let [[a, b], [c, d]] = table;
    match (left, right) {
        (Some(x), Some(y)) => {
            // Additive constant a is independent of both endpoints.
            unary(net, x, positive, a, c);
            unary(net, y, positive, c, d);
            net.link(
                y,
                x,
                positive,
                (b + c).checked_sub(a + d).expect("submodular chain"),
            );
        }
        (None, Some(y)) => unary(net, y, positive, a, b),
        (Some(x), None) => unary(net, x, positive, a, c),
        (None, None) => {}
    }
}

/// Each entry holds either no graph vertex or the vertex required by
/// an exceptional cell. Other choices occur only inside a transfer.
pub(super) struct Chain {
    nodes: Vec<Option<usize>>,
    saved: Vec<u64>,
    back: Vec<u8>,
}

impl Chain {
    pub(super) fn new(labels: usize) -> Self {
        let n = labels.div_ceil(2);
        Self {
            nodes: vec![None; n],
            saved: vec![0; n],
            back: vec![0; n + 1],
        }
    }

    pub(super) fn node(&mut self, i: usize, net: &mut Network) -> usize {
        *self.nodes[i].get_or_insert_with(|| net.node())
    }

    pub(super) fn probe(&mut self, i: usize, benefit: u64) {
        self.saved[i] = self.saved[i].saturating_add(benefit);
    }

    pub(super) fn reduce(
        &mut self,
        net: &mut Network,
        positive: bool,
        starts: &[usize],
        count: usize,
        prices: Prices,
    ) {
        let byte = u64::from(prices.stored_byte);
        let open = RECORD_BYTES * byte + u64::from(prices.build_record);
        let (mut next, mut left) = (0, None);
        for (end, right) in Self::boundaries(&self.nodes) {
            let mut table = [[0, HARD], [HARD, 0]];
            for i in next..=end {
                let a = starts.get(i * 2).copied().unwrap_or(count);
                let b = starts.get(i * 2 + 2).copied().unwrap_or(count);
                let body = byte * (b / 8 - a / 8) as u64;
                let pad = if a % 8 == 0 { 0 } else { byte };
                // Selecting a single pair between two inactive neighbors
                // costs at most this much. A higher skip price must force it.
                let skip = self
                    .saved
                    .get(i)
                    .copied()
                    .unwrap_or(0)
                    .min(open + body + byte + 1);
                let mut code = 0;
                for (x, row) in table.iter_mut().enumerate() {
                    let [off, on] = *row;
                    code |= u8::from(on + pad < off) << (2 * x);
                    code |= u8::from(on < off + open) << (2 * x + 1);
                    *row = [off.min(on + pad) + skip, (off + open).min(on) + body];
                }
                self.back[i] = code;
            }
            charge(net, positive, left, right, table);
            left = right;
            next = end + 1;
        }
    }

    fn boundaries(nodes: &[Option<usize>]) -> impl Iterator<Item = (usize, Option<usize>)> + '_ {
        nodes
            .iter()
            .copied()
            .enumerate()
            .filter(|(_, v)| v.is_some())
            .chain(std::iter::once((nodes.len(), None)))
    }

    pub(super) fn recover(&self, cut: &[bool], positive: bool) -> Vec<bool> {
        let mut result = vec![false; self.nodes.len() + 1];
        let (mut next, mut left) = (0, 0);
        for (end, node) in Self::boundaries(&self.nodes) {
            let right = node.is_some_and(|id| cut[id] == positive);
            let mut state = right;
            for i in (next..=end).rev() {
                result[i] = state;
                state = self.back[i] >> (2 * left + usize::from(state)) & 1 != 0;
            }
            debug_assert_eq!(usize::from(state), left);
            next = end + 1;
            left = usize::from(right);
        }
        result.pop();
        result
    }
}
