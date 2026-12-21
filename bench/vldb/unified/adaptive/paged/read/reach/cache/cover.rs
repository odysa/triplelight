//! Each unpaid pair of blocks represents a valid constraint of
//! the offline union problem. Accumulated credit belongs to
//! the file block, across all roots, directions and rounds.
use super::{Billing, Epoch, Span};
use std::collections::BTreeMap;

pub(super) struct Offer {
    span: Option<Span>,
    users: [u64; 2],
    bytes: u64,
}

impl Offer {
    pub(super) fn block(span: Span, users: [u64; 2], bytes: u64) -> Self {
        Self {
            span: Some(span),
            users,
            bytes,
        }
    }

    pub(super) fn layer(side: usize, lane: usize, bytes: u64) -> Self {
        let mut users = [0, 0];
        users[side] = 1u64 << lane;
        Self {
            span: None,
            users,
            bytes,
        }
    }

    pub(super) fn span(&self) -> Option<Span> {
        self.span
    }

    /// File offsets and root-layer slots have disjoint namespaces.
    /// A slot can be reused after its layer has been consumed.
    fn key(&self) -> (bool, u64) {
        (self.span.is_none(), self.end())
    }

    fn end(&self) -> u64 {
        match self.span {
            Some(span) => span.start + span.bytes,
            None => {
                let side = usize::from(self.users[0] == 0);
                u64::MAX - (64 * side as u64 + u64::from(self.users[side].trailing_zeros()))
            }
        }
    }

    fn needed(&self, selected: [u64; 2]) -> bool {
        self.users[0] & selected[0] != 0 || self.users[1] & selected[1] != 0
    }
}

fn conflicts(edges: &[u64; 64], [mut left, right]: [u64; 2]) -> bool {
    while left != 0 {
        if edges[left.trailing_zeros() as usize] & right != 0 {
            return true;
        }
        left &= left - 1;
    }
    false
}

fn fingerprint(epoch: &mut Epoch, n: u64) {
    epoch.digest = (epoch.digest ^ n)
        .rotate_left(23)
        .wrapping_mul(0x9e3779b97f4a7c15);
}

#[derive(Default)]
pub(super) struct Credits {
    paid: BTreeMap<(bool, u64), u64>,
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
            fingerprint(self.epoch, n);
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

    fn total(&self, lanes: [u64; 2]) -> u64 {
        self.offers
            .iter()
            .filter(|o| o.needed(lanes))
            .map(|o| o.bytes)
            .sum()
    }

    /// Reverse deletion operates on root masks. Rejecting an offer
    /// blocks every root that needs it. Such a rejection is safe
    /// exactly when no unresolved demand loses both its endpoints.
    fn choose(&self, edges: &[u64; 64], pairs: &[[usize; 2]], compare: bool) -> [u64; 2] {
        let mut denied = [0u64; 2];
        let mut tight = Vec::new();
        for (i, o) in self.offers.iter().enumerate() {
            if self.due[i] == 0 {
                tight.push(i);
            } else {
                denied[0] |= o.users[0];
                denied[1] |= o.users[1];
            }
        }
        assert!(!conflicts(edges, denied));
        let eligible = std::array::from_fn::<_, 2, _>(|i| self.epoch.active[i] & !denied[i]);
        tight.sort_unstable_by_key(|&i| (std::cmp::Reverse(self.offers[i].bytes), i));
        for i in tight {
            let trial = std::array::from_fn(|k| denied[k] | self.offers[i].users[k]);
            if !conflicts(edges, trial) {
                denied = trial;
            }
        }
        let mut selected = std::array::from_fn(|k| self.epoch.active[k] & !denied[k]);
        if compare {
            let mut best = self.total(selected);
            for side in 0..2 {
                let mut prefer = [0, 0];
                prefer[side] = eligible[side];
                for e in pairs {
                    if prefer[side] & (1 << e[side]) == 0 {
                        prefer[1 - side] |= 1 << e[1 - side];
                    }
                }
                let price = self.total(prefer);
                if price < best {
                    selected = prefer;
                    best = price;
                }
            }
        }
        selected
    }
}

impl Credits {
    pub(super) fn select(
        &mut self,
        offers: &[Offer],
        pairs: &[[usize; 2]],
        billing: Billing,
        epoch: &mut Epoch,
    ) -> Vec<Span> {
        let due = offers
            .iter()
            .map(|o| o.bytes - self.paid.remove(&o.key()).unwrap_or(0))
            .collect();
        let mut plan = Plan { offers, due, epoch };
        let mut edges = [0u64; 64];
        let mut mandatory = false;
        if billing != Billing::Paired {
            for &[i, j] in pairs {
                edges[i] |= 1 << j;
            }
            for (k, offer) in offers.iter().enumerate() {
                if conflicts(&edges, offer.users) {
                    mandatory = true;
                    if plan.due[k] > 0 {
                        plan.pay(k, k);
                    }
                }
            }
        }
        let forced_only = mandatory && billing == Billing::Forced;
        if !forced_only {
            for &[i, j] in pairs {
                plan.pair(i, j);
            }
        }
        let delayed = matches!(
            billing,
            Billing::Prune | Billing::Choose | Billing::Forced | Billing::Combined(_)
        );
        let lanes = if delayed && !forced_only {
            plan.choose(&edges, pairs, billing != Billing::Prune)
        } else {
            plan.epoch.active
        };
        // Loaded blocks are visible only in the next survey.
        // Keep every funded layer slot until its whole layer runs.
        let admitted = |o: &Offer| o.needed(lanes) && (!forced_only || conflicts(&edges, o.users));
        let opened: Vec<_> = offers
            .iter()
            .zip(&plan.due)
            .filter_map(|(o, &unpaid)| {
                if unpaid == 0 && admitted(o) {
                    o.span()
                } else {
                    None
                }
            })
            .collect();
        let execute = opened.is_empty();
        for (o, unpaid) in offers.iter().zip(plan.due) {
            if unpaid == 0 && admitted(o) && (o.span.is_some() || execute) {
                if delayed {
                    fingerprint(plan.epoch, o.end());
                }
                if execute {
                    plan.epoch.work += o.bytes;
                    plan.epoch.advance[0] |= o.users[0];
                    plan.epoch.advance[1] |= o.users[1];
                }
            } else if unpaid < o.bytes {
                self.paid.insert(o.key(), o.bytes - unpaid);
            }
        }
        epoch.residual = self.paid.values().sum();
        opened
    }
}
