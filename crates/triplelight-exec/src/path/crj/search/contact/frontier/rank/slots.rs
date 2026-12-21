//! Reassign the finite exact mask once, when the next owner would
//! overflow it. Evidence in a folded table depends on these classes,
//! so the epoch change requires a fresh table. Subsequent assignments
//! only lower overflow leaves to previously unused bits.
mod deficit;
use deficit::Shortlist;

use super::{END, Plan, Space};
use std::fmt::Write;

const WIDTH: u32 = 31;

#[derive(Default)]
pub(super) struct Work {
    denied: bool,
    bytes: u64,
    used: u32,
    slack: u32,
    builds: u32,
    discarded: u64,
    size: u32,
    retired: u32,
    passive: u32,
}

impl Work {
    pub(super) fn record(&self, out: &mut String) {
        if !self.denied && self.builds == 0 {
            return;
        }
        write!(out, r#","slot_denied":{},"slot_bytes":{},"slot_used":{},"slot_slack":{},"slot_builds":{},"slot_discarded":{}"#,
               self.denied, self.bytes, self.used, self.slack, self.builds, self.discarded).unwrap();
        write!(
            out,
            r#","slot_size":{},"slot_retired":{},"slot_passive":{}"#,
            self.size, self.retired, self.passive
        )
        .unwrap();
    }

    pub(super) fn discount(&self, rank: u32, plan: Plan) -> bool {
        plan == Plan::Discount && rank == WIDTH + 1 && self.bytes == 0 && !self.denied
    }

    pub(super) fn bytes(&self) -> u64 {
        self.bytes
    }

    pub(super) fn discarded(&mut self, bits: u64) {
        self.discarded = bits;
    }
}

#[derive(Clone, Copy, Default)]
struct Owner {
    count: u32,
    bit: u32,
}

#[derive(Default)]
pub(super) struct Slots {
    owners: Vec<Owner>,
    remaining: u32,
    pending: u32,
    shortlist: Option<Shortlist>,
}

impl Slots {
    /// Zero means the exact singleton test is still necessary.
    pub(super) fn bit(&self, rank: u32) -> u32 {
        if rank == END || rank == 0 {
            0
        } else if self.owners.is_empty() {
            if rank > WIDTH { 0 } else { 1 << (rank - 1) }
        } else {
            self.owners[rank as usize - 1].bit
        }
    }

    /// Only unassigned active leaves contribute to the slack test.
    /// After assignment retain even retired leaves in the count.
    pub(super) fn consume(&mut self, rank: u32) {
        if self.owners.is_empty() {
            return;
        }
        self.remaining -= 1;
        if rank != 0 {
            let index = rank as usize - 1;
            let entry = &mut self.owners[index];
            self.pending += u32::from(entry.count == 0);
            entry.count += 1;
            if entry.bit == 0
                && let Some(top) = &mut self.shortlist
            {
                top.increase(&self.owners, index)
            }
        }
    }

    fn grant(&mut self, index: usize, work: &mut Work) {
        let owner = &mut self.owners[index];
        debug_assert!(owner.count > 0 && owner.bit == 0 && work.used < WIDTH);
        owner.bit = 1 << work.used;
        work.used += 1;
        self.pending -= 1;
        if let Some(top) = &mut self.shortlist {
            top.remove(index)
        }
    }

    fn full(&mut self, index: usize, work: &mut Work) {
        let threshold = work.size / (WIDTH + 1);
        let owner = self.owners[index];
        if owner.bit == 0 && owner.count > threshold {
            self.grant(index, work)
        }
    }

    /// Before overflow neither a queue nor the owner vector exists.
    /// Commit the replacement and drop folded rules only after funding
    /// the whole epoch. Denial leaves the old rank interpretation intact.
    fn open(n: usize, plan: Plan, work: &mut Work, space: &mut Space<'_>) -> Option<Self> {
        let exact = matches!(plan, Plan::Deficit | Plan::Discount);
        let bytes = (n * size_of::<Owner>()) as u64 + if exact { Shortlist::BYTES } else { 0 };
        let state = space.fund(bytes, |space| {
            let mut owners = Vec::new();
            owners.try_reserve_exact(n).ok()?;
            while owners.len() < n {
                space.check();
                owners.resize((owners.len() + 4096).min(n), Owner::default());
            }
            Some(Self {
                owners,
                remaining: n as u32,
                pending: 0,
                shortlist: if exact { Some(Shortlist::new()?) } else { None },
            })
        })?;
        work.bytes = bytes;
        work.size = n as u32;
        Some(state)
    }

    fn choice(&self, plan: Plan, work: &Work, space: &Space<'_>) -> Option<usize> {
        let free = WIDTH - work.used;
        if self.pending == 0 || free == 0 {
            return None;
        }
        if let Some(top) = &self.shortlist {
            return top.safe(&self.owners, work.size, free, self.remaining);
        }
        // The simpler fill control reserves one slot per unassigned
        // leaf, spending only the remaining slack on the largest owner.
        if plan != Plan::Fill || self.remaining >= free {
            return None;
        }
        let mut best = None;
        let mut count = 0;
        for (i, owner) in self.owners.iter().enumerate() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            if owner.bit == 0 && owner.count > count {
                count = owner.count;
                best = Some(i)
            }
        }
        best
    }

    /// For atomic nomination lists, do not grant spare bits until
    /// every eligible reverse role has received its owner.
    pub(super) fn update(
        &mut self,
        rank: u32,
        plan: Plan,
        leaves: &mut [u32],
        work: &mut Work,
        space: &mut Space<'_>,
        passive: impl Fn(usize) -> bool,
    ) -> bool {
        let reset = self.owners.is_empty();
        let before = work.used;
        if reset {
            if rank != WIDTH + 1 || work.denied {
                return false;
            }
            let Some(state) = Self::open(leaves.len(), plan, work, space) else {
                work.denied = true;
                return false;
            };
            *self = state;
            for (i, owner) in leaves.iter_mut().enumerate() {
                if i.is_multiple_of(4096) {
                    space.check()
                }
                if *owner == 0 {
                    work.retired += 1;
                } else if plan == Plan::Discount && passive(i) {
                    *owner = 0;
                    work.passive += 1;
                }
                if *owner != END {
                    self.consume(*owner);
                }
            }
            if plan == Plan::Discount {
                work.size -= work.passive + work.retired;
            }
            for i in 0..rank as usize {
                self.full(i, work);
            }
        } else {
            self.full(rank as usize - 1, work);
        }
        while let Some(best) = self.choice(plan, work, space) {
            self.grant(best, work);
            work.slack += 1;
        }
        let rebuild = reset || before != work.used;
        work.builds += u32::from(rebuild);
        rebuild
    }
}

#[cfg(test)]
mod tests {
    use super::super::Maxima;
    use super::*;
    use crate::MemoryBudget;

    #[test]
    fn denial_preserves_old_bits_on_both_sides_of_the_budget() {
        let n = 80;
        for cap in [8 * n - 1, 8 * n] {
            let budget = MemoryBudget::new(cap);
            let mut space = Space::new(Some(&budget), 0, None).unwrap();
            let mut tree = Maxima::new(n as usize, false, true, &space).unwrap();
            let mut work = Work::default();
            tree.lower(0, 1);
            for k in 1..n as u32 {
                tree.lower(k, 32);
            }
            let reset = tree.admit(32, Plan::Reset, &mut work, &mut space, |_| false);
            assert_eq!(reset, cap == 8 * n);
            assert_eq!(work.denied, !reset);
            assert_eq!(tree.bit(1), u32::from(!reset));
            assert_eq!(tree.bit(32), u32::from(reset));
            assert_eq!(tree.uncovered(0, 1), u32::from(!reset));
            assert_eq!(tree.uncovered(1, 1), if reset { n as u32 } else { 1 });
            assert_eq!(budget.used(), work.bytes());
            drop(space);
            assert_eq!(budget.used(), 0);
        }
    }

    #[test]
    fn exact_slots_require_full_funding_before_any_passive_erasure() {
        let n = 128;
        let need = 8 * n + 128;
        for plan in [Plan::Deficit, Plan::Discount] {
            for cap in [need - 1, need] {
                let budget = MemoryBudget::new(cap);
                let mut space = Space::new(Some(&budget), 0, None).unwrap();
                let mut tree = Maxima::new(n as usize, false, true, &space).unwrap();
                let mut work = Work::default();
                for i in 0..32 {
                    tree.lower(i, i + 1);
                }
                if plan == Plan::Discount {
                    tree.lower(124, 0);
                    tree.lower(125, 0);
                }
                let reset = tree.admit(32, plan, &mut work, &mut space, |k| k >= 126);
                assert_eq!(reset, cap == need);
                assert_eq!(work.denied, !reset);
                assert_eq!(budget.used(), if reset { need } else { 0 });
                if !reset {
                    assert_eq!(tree.at(126), END);
                    assert_eq!(work.size + work.used + work.passive + work.retired, 0);
                    assert_eq!(tree.bit(31), 1 << 30);
                } else if plan == Plan::Discount {
                    assert_eq!(tree.at(126), 0);
                    assert_eq!((work.size, work.retired, work.passive), (124, 2, 2));
                    // The second admission would leave 30 other
                    // deficits of three against 92 unassigned leaves.
                    assert_eq!(work.used, 1);
                } else {
                    // Remaining mass 96 equals 24 future deficits.
                    // Taking an eighth bit would no longer be safe.
                    assert_eq!(work.used, 7);
                    assert_eq!(tree.bit(7), 64);
                    assert_eq!(tree.bit(8), 0);
                }
                drop(space);
                assert_eq!(budget.used(), 0);
            }
        }
    }

    #[test]
    fn repeated_admissions_preserve_historical_counts_and_exact_suffixes() {
        let mut space = Space::new(None, 0, None).unwrap();
        for plan in [Plan::Reset, Plan::Fill, Plan::Deficit, Plan::Discount] {
            for n in [32u32, 33, 63, 64, 65, 127, 128, 257] {
                let mut tree = Maxima::new(n as usize, false, true, &space).unwrap();
                let mut work = Work::default();
                let mut lifetime = vec![0; n as usize + 1];
                let mut prior = vec![0; n as usize + 1];
                for step in 0..n {
                    let k = n - 1 - step;
                    if step > 31 && step.is_multiple_of(13) {
                        tree.lower(k, 0);
                        continue;
                    }
                    let rank = if step < 32 {
                        step + 1
                    } else {
                        1 + (step * 7) % 9
                    };
                    tree.lower(k, rank);
                    if step == 25 {
                        tree.lower(n - 1, 0);
                        lifetime[1] = 0;
                    }
                    lifetime[rank as usize] += 1;
                    tree.admit(rank, plan, &mut work, &mut space, |_| false);
                    if step < 31 {
                        continue;
                    }
                    if step.is_multiple_of(11) {
                        tree.lower(k + 1, 0);
                    }
                    let mut bits = 0;
                    for r in 1..=n {
                        let bit = tree.bit(r);
                        assert_eq!(bit & bits, 0);
                        bits |= bit;
                        let old = prior[r as usize];
                        if old != 0 {
                            assert_eq!(old, bit)
                        }
                        prior[r as usize] = bit;
                        if lifetime[r as usize] > n / 32 {
                            assert_ne!(bit, 0)
                        }
                    }
                    assert_eq!(bits.count_ones(), work.used);
                    for active in [0, 1, 0x5555_5555, 0x7fff_ffff] {
                        for start in [0, k / 2, k, n / 2, n - 3, n] {
                            let exact = (start..n)
                                .find(|&i| {
                                    let r = tree.at(i);
                                    r != 0 && active & tree.bit(r) == 0
                                })
                                .unwrap_or(n);
                            assert_eq!(tree.uncovered(start, active), exact);
                        }
                    }
                }
                assert!(work.used <= WIDTH && work.builds <= WIDTH + 1);
                if matches!(plan, Plan::Reset | Plan::Fill) {
                    assert_eq!(work.slack > 0, plan == Plan::Fill);
                }
            }
        }
    }
}
