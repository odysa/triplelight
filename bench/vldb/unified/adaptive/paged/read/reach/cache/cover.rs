//! Each unpaid pair of blocks represents a valid constraint of
//! the offline union problem. Accumulated credit belongs to
//! the file block, across all roots, directions and rounds.
use super::{Epoch, Span};
use std::collections::BTreeMap;

pub(super) struct Offer {
    pub(super) span: Span,
    pub(super) users: [u64; 2],
    pub(super) bytes: u64,
}

impl Offer {
    fn end(&self) -> u64 {
        self.span.start + self.span.bytes
    }

    fn forced(&self, edges: &[u64; 64]) -> bool {
        let [mut left, right] = self.users;
        while left != 0 {
            if edges[left.trailing_zeros() as usize] & right != 0 {
                return true;
            }
            left &= left - 1;
        }
        false
    }
}

#[derive(Default)]
pub(super) struct Credits {
    paid: BTreeMap<u64, u64>,
}

struct Plan<'a> {
    offers: &'a [Offer],
    due: Vec<u64>,
    epoch: &'a mut Epoch,
}

impl Plan<'_> {
    fn pay(&mut self, a: usize, b: usize) {
        let units = self.due[a].min(self.due[b]);
        self.due[a] -= units;
        if a != b {
            self.due[b] -= units;
        } else {
            self.epoch.forced += units;
        }
        self.epoch.dual += units;
        for n in [self.offers[a].end(), self.offers[b].end(), units] {
            self.epoch.digest = (self.epoch.digest ^ n)
                .rotate_left(23)
                .wrapping_mul(0x9e3779b97f4a7c15);
        }
    }

    fn next(&self, from: usize, axis: usize, lane: usize) -> Option<usize> {
        (from..self.due.len())
            .find(|&i| self.due[i] != 0 && self.offers[i].users[axis] & (1 << lane) != 0)
    }

    fn pair(&mut self, i: usize, j: usize) {
        let mut next = [0, 0];
        while let (Some(a), Some(b)) = (self.next(next[0], 0, i), self.next(next[1], 1, j)) {
            self.pay(a, b);
            next = [a, b];
        }
    }
}

impl Credits {
    pub(super) fn select(
        &mut self,
        offers: &[Offer],
        pairs: &[[usize; 2]],
        shared: bool,
        epoch: &mut Epoch,
    ) -> Vec<Span> {
        let due = offers
            .iter()
            .map(|o| o.bytes - self.paid.remove(&o.end()).unwrap_or(0))
            .collect();
        let mut plan = Plan { offers, due, epoch };
        if shared {
            let mut edges = [0u64; 64];
            for &[i, j] in pairs {
                edges[i] |= 1 << j;
            }
            for (k, offer) in offers.iter().enumerate() {
                if offer.forced(&edges) {
                    plan.pay(k, k);
                }
            }
        }
        for &[i, j] in pairs {
            plan.pair(i, j);
        }
        let mut selected = Vec::new();
        for (o, unpaid) in offers.iter().zip(plan.due) {
            if unpaid == 0 {
                selected.push(o.span);
            } else if unpaid < o.bytes {
                self.paid.insert(o.end(), o.bytes - unpaid);
            }
        }
        epoch.residual = self.paid.values().sum();
        selected
    }
}
