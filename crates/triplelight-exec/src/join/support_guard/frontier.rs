//! A bounded FIFO and visited set. A full tier retains its queue and hash. We
//! never rehash a live tier or retain an uncharged replacement array.
mod linear;

use crate::limits::component::{Attempt, Step};
use crate::{ComponentOutcome as Stop, MemoryBudget, Reservation, TermId, UNBOUND};

const FIRST: usize = 8;
// Eight rows then seventeen capacity doublings cover the policy maximum.
const TIERS: usize = 18;

struct Tier<'a> {
    // First 2c elements are open-addressed slots, then up to c queue
    // entries. Release the allocation before returning its charge.
    words: Vec<TermId>,
    slots: usize,
    read: usize,
    _charge: Reservation<'a>,
}

impl<'a> Tier<'a> {
    fn start(
        id: TermId,
        budget: &'a MemoryBudget,
        requested: usize,
        meter: &mut Attempt<'_>,
        check: &dyn Fn(),
    ) -> Result<(Self, usize), Stop> {
        let per_row = (3 * size_of::<TermId>()) as u64;
        let n = (budget.available() / per_row).min(requested as u64) as usize;
        if n == 0 {
            return Err(Stop::Workspace);
        }
        // n is bounded by the vertex limit (2^20) on every platform.
        let bytes = per_row * n as u64;
        let charge = budget.try_charge(bytes).map_err(|_| Stop::Workspace)?;
        let mut words = Vec::new();
        words
            .try_reserve_exact(3 * n)
            .map_err(|_| Stop::Workspace)?;
        if words.capacity() != 3 * n {
            return Err(Stop::Workspace);
        }
        meter.allocated(bytes);
        let slots = 2 * n;
        while words.len() < slots {
            check();
            meter.step(Step::Initialize)?;
            words.resize((words.len() + 64).min(slots), UNBOUND);
        }
        let mut tier = Self {
            words,
            slots,
            read: slots,
            _charge: charge,
        };
        if !tier.accept(id, meter, check)? {
            return Err(Stop::Workspace);
        }
        Ok((tier, n))
    }

    /// None for an existing ID, Some for a vacant slot. Probe work is
    /// bounded even for adversarial collisions. Load never exceeds 1/2.
    fn vacant(
        &self,
        id: TermId,
        meter: &mut Attempt<'_>,
        check: &dyn Fn(),
    ) -> Result<Option<usize>, Stop> {
        let mixed = id.0.wrapping_mul(0x9e37_79b9_7f4a_7c15);
        let mut i = ((mixed as u128 * self.slots as u128) >> 64) as usize;
        loop {
            check();
            meter.step(Step::Slot)?;
            if self.words[i] == id {
                return Ok(None);
            }
            if self.words[i] == UNBOUND {
                return Ok(Some(i));
            }
            i = if i + 1 == self.slots { 0 } else { i + 1 };
        }
    }

    /// True if already present or newly queued. Only an absent ID
    /// in a full tier requires the caller to visit the next tier.
    fn accept(
        &mut self,
        id: TermId,
        meter: &mut Attempt<'_>,
        check: &dyn Fn(),
    ) -> Result<bool, Stop> {
        let Some(slot) = self.vacant(id, meter, check)? else {
            return Ok(true);
        };
        if self.words.len() == self.words.capacity() {
            return Ok(false);
        }
        meter.add_vertex()?;
        self.words[slot] = id;
        self.words.push(id);
        Ok(true)
    }

    fn resident_len(&self) -> usize {
        self.words.len() - self.slots
    }

    fn resident(&self, offset: usize) -> TermId {
        self.words[self.slots + offset]
    }

    fn pop(&mut self) -> Option<TermId> {
        let id = *self.words.get(self.read)?;
        self.read += 1;
        Some(id)
    }
}

struct Tiered<'a> {
    tiers: [Option<Tier<'a>>; TIERS],
    count: usize,
    capacity: usize,
    read_tier: usize,
}

impl<'a> Tiered<'a> {
    fn new() -> Self {
        Self {
            tiers: [const { None }; TIERS],
            count: 0,
            capacity: 0,
            read_tier: 0,
        }
    }

    fn discover(
        &mut self,
        id: TermId,
        meter: &mut Attempt<'_>,
        budget: &'a MemoryBudget,
        check: &dyn Fn(),
    ) -> Result<(), Stop> {
        for tier in self.tiers[..self.count].iter_mut().flatten() {
            if tier.accept(id, meter, check)? {
                return Ok(());
            }
        }
        // All previous tiers are full. At the limit a duplicate remains
        // admissible, so check the bound only after the membership test.
        let left = meter.vertex_limit() - 1 - self.capacity;
        if left == 0 {
            return Err(Stop::VertexLimit);
        }
        if self.count == TIERS {
            return Err(Stop::Workspace);
        }
        let wanted = (if self.capacity == 0 {
            FIRST
        } else {
            self.capacity
        })
        .min(left);
        let (tier, growth) = Tier::start(id, budget, wanted, meter, check)?;
        self.capacity += growth;
        self.tiers[self.count] = Some(tier);
        self.count += 1;
        Ok(())
    }

    fn resident_len(&self, part: usize) -> Option<usize> {
        self.tiers[..self.count]
            .get(part)?
            .as_ref()
            .map(Tier::resident_len)
    }

    fn resident(&self, part: usize, offset: usize) -> TermId {
        self.tiers[part]
            .as_ref()
            .expect("retained tier")
            .resident(offset)
    }

    fn pop(&mut self) -> Option<TermId> {
        while self.read_tier < self.count {
            let t = self.tiers[self.read_tier].as_mut().expect("installed tier");
            if let Some(id) = t.pop() {
                return Some(id);
            }
            // A partially drained batch may run out of ready vertices,
            // then discover more in this same tier. Only a superseded
            // tier is guaranteed never to receive another append.
            if self.read_tier + 1 == self.count {
                return None;
            }
            self.read_tier += 1;
        }
        None
    }
}

enum Index<'a> {
    Tiers(Tiered<'a>),
    Linear(linear::Table<'a>),
    Failed(Stop),
}

pub(super) struct Queue<'a> {
    budget: &'a MemoryBudget,
    check: &'a dyn Fn(),
    anchor: TermId,
    index: Index<'a>,
}

impl<'a> Queue<'a> {
    pub(super) fn new(budget: &'a MemoryBudget, check: &'a dyn Fn(), anchor: TermId) -> Self {
        let index = if budget.linear_frontier() {
            Index::Linear(linear::Table::new())
        } else {
            Index::Tiers(Tiered::new())
        };
        Self {
            budget,
            check,
            anchor,
            index,
        }
    }

    pub(super) fn discover(&mut self, id: TermId, meter: &mut Attempt<'_>) -> Result<(), Stop> {
        if let Index::Failed(stop) = &self.index {
            return Err(*stop);
        }
        // The active anchor lives in a register, including self-loops.
        if id == self.anchor {
            return Ok(());
        }
        match &mut self.index {
            Index::Tiers(t) => t.discover(id, meter, self.budget, self.check),
            Index::Linear(t) => {
                let result = t.discover(id, meter, self.budget, self.check);
                if let Err(stop) = result {
                    // A work limit can interrupt a destructive split.
                    // Drop the entire private index before returning.
                    self.index = Index::Failed(stop);
                }
                result
            }
            Index::Failed(stop) => Err(*stop),
        }
    }

    pub(super) fn anchor(&self) -> TermId {
        self.anchor
    }

    pub(super) fn resident_len(&self, part: usize) -> Option<usize> {
        match &self.index {
            Index::Tiers(t) => t.resident_len(part),
            Index::Linear(t) => t.resident_len(part),
            Index::Failed(_) => None,
        }
    }

    pub(super) fn resident(&self, part: usize, offset: usize) -> TermId {
        match &self.index {
            Index::Tiers(t) => t.resident(part, offset),
            Index::Linear(t) => t.resident(part, offset),
            Index::Failed(_) => unreachable!("failed queue cannot resume"),
        }
    }

    pub(super) fn pop(&mut self) -> Option<TermId> {
        match &mut self.index {
            Index::Tiers(t) => t.pop(),
            Index::Linear(t) => t.pop(),
            Index::Failed(_) => None,
        }
    }
}
