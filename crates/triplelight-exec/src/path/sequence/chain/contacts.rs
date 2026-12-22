//! Algebra of the first q scans. The wave retains the sent masks in
//! source cells while this local matrix is reused for P ∪ R or R.
//! No graph or queue access is needed inside the Warshall recurrence.
use super::{Attempt, ChainMode, Charge, Trial};

const UNSEEN: u32 = u32::MAX;

#[derive(Clone, Copy, Eq, PartialEq)]
pub(super) enum Plan {
    /// A full closure with no cross-source arc has nothing to install.
    Identity,
    /// Continue the provisional FIFO with the originally sent masks.
    Continue,
    Full,
    Heads,
    Returns,
}

pub(super) struct Contacts {
    slots: [u32; 32],
    columns: [u32; 32],
    /// Recipients of cross-source arcs for full closure. In sparse
    /// modes this is just T, the recipients of fresh backward arrivals.
    selected: u32,
    returned: u32,
    width: usize,
}

fn positions(mut mask: u32) -> impl Iterator<Item = usize> {
    std::iter::from_fn(move || {
        if mask == 0 {
            return None;
        }
        let bit = mask.trailing_zeros() as usize;
        mask &= mask - 1;
        Some(bit)
    })
}

impl Contacts {
    pub(super) fn new(width: usize) -> Self {
        debug_assert!((2..=32).contains(&width));
        Self {
            slots: [UNSEEN; 32],
            columns: [0; 32],
            selected: 0,
            returned: 0,
            width,
        }
    }

    pub(super) fn slots(&self) -> impl Iterator<Item = u32> + '_ {
        self.slots[..self.width].iter().copied()
    }

    pub(super) fn source(&mut self, i: usize, slot: u32, meter: &mut Attempt<'_>) -> Trial<u32> {
        meter.charge(Charge::Alias)?;
        self.slots[i] = slot;
        self.columns[i] |= 1 << i;
        Ok(if meter.mode().paid() {
            self.columns[i]
        } else {
            1 << i
        })
    }

    /// Forward arrivals join their seed's first pop. Only an arrival
    /// after that pop can require a second queue entry for the seed.
    pub(super) fn edge(&mut self, source: u32, owner: u32, mode: ChainMode) -> u32 {
        debug_assert!(owner.is_power_of_two());
        let i = owner.trailing_zeros() as usize;
        if !mode.sparse() && source != owner {
            self.selected |= owner;
        }
        if mode.paid() && self.slots[i] != UNSEEN {
            let late = source & !self.columns[i];
            self.returned |= late;
            if late != 0 {
                self.selected |= owner;
            }
            late
        } else {
            self.columns[i] |= source;
            0
        }
    }

    fn price(&self, meter: &mut Attempt<'_>) -> Trial<bool> {
        meter.charge(Charge::Price)?;
        let r = self.selected.count_ones();
        let c = (self.selected & self.returned).count_ones();
        debug_assert!(r > 0);
        if c >= r - 1 {
            return Ok(true);
        }
        if 2 * c < r {
            return Ok(false);
        }
        // Only the overlap of the two price intervals requires a census.
        let mut e = 0;
        for i in positions(self.selected) {
            meter.charge(Charge::Price)?;
            e += (self.columns[i] & self.selected).count_ones();
        }
        Ok(r * (r - c) <= e)
    }

    fn decide(&self, meter: &mut Attempt<'_>) -> Trial<Plan> {
        if !meter.mode().paid() {
            return Ok(if self.selected == 0 {
                Plan::Identity
            } else {
                Plan::Full
            });
        }
        let bits = self.returned.count_ones();
        let close = 2 * (1 + bits as usize) > self.width;
        meter.charge(Charge::Choose { bits, close })?;
        if !close {
            return Ok(Plan::Continue);
        }
        let heads = match meter.mode() {
            ChainMode::PaidHeads => true,
            ChainMode::PaidReturns => false,
            ChainMode::PaidPivots => self.price(meter)?,
            _ => return Ok(Plan::Full),
        };
        meter.record_matrix(heads);
        Ok(if heads { Plan::Heads } else { Plan::Returns })
    }

    /// Exchange the sent masks for the pending ones exactly once. For a
    /// sparse plan only the selected columns will supply later unions.
    pub(super) fn prepare(
        &mut self,
        mut exchange: impl FnMut(u32, u32) -> u32,
        meter: &mut Attempt<'_>,
    ) -> Trial<Plan> {
        let plan = self.decide(meter)?;
        if matches!(plan, Plan::Continue | Plan::Identity) {
            return Ok(plan);
        }
        if meter.mode().paid() {
            for i in 0..self.width {
                meter.charge(Charge::Alias)?;
                let pending = exchange(self.slots[i], self.columns[i]);
                if plan == Plan::Returns {
                    self.columns[i] = pending;
                } else {
                    self.columns[i] |= pending;
                }
            }
        }
        let full = u32::MAX >> (32 - self.width);
        let (pivots, columns) = match plan {
            Plan::Heads => (self.selected, self.selected),
            Plan::Returns => (self.selected & self.returned, self.selected),
            _ => (full, full),
        };
        for i in positions(pivots) {
            let before = self.columns[i];
            for j in positions(columns) {
                meter.charge(Charge::Alias)?;
                if self.columns[j] & (1 << i) != 0 {
                    self.columns[j] |= before;
                }
            }
        }
        Ok(plan)
    }

    pub(super) fn install(
        &self,
        i: usize,
        sent: u32,
        plan: Plan,
        meter: &mut Attempt<'_>,
    ) -> Trial<u32> {
        meter.charge(Charge::Alias)?;
        if plan == Plan::Returns || (plan == Plan::Heads && self.selected & (1 << i) == 0) {
            self.expand(sent, meter)
        } else {
            Ok(self.columns[i])
        }
    }

    pub(super) fn expand(&self, mut mask: u32, meter: &mut Attempt<'_>) -> Trial<u32> {
        for i in positions(mask & self.selected) {
            meter.charge(Charge::Alias)?;
            mask |= self.columns[i];
        }
        Ok(mask)
    }
}
