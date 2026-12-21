//! Reassign the finite exact mask once, when the next owner would
//! overflow it. Evidence in a folded table depends on these classes,
//! so the epoch change requires a fresh table. Subsequent assignments
//! only lower overflow leaves to previously unused bits.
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
}

impl Work {
    pub(super) fn record(&self, out: &mut String) {
        if !self.denied && self.builds == 0 {
            return;
        }
        write!(out, r#","slot_denied":{},"slot_bytes":{},"slot_used":{},"slot_slack":{},"slot_builds":{},"slot_discarded":{}"#,
               self.denied, self.bytes, self.used, self.slack, self.builds, self.discarded).unwrap();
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
            let entry = &mut self.owners[rank as usize - 1];
            self.pending += u32::from(entry.count == 0);
            entry.count += 1;
        }
    }

    fn grant(&mut self, index: usize, work: &mut Work) {
        let owner = &mut self.owners[index];
        debug_assert!(owner.count > 0 && owner.bit == 0 && work.used < WIDTH);
        owner.bit = 1 << work.used;
        work.used += 1;
        self.pending -= 1;
    }

    fn full(&mut self, index: usize, work: &mut Work) {
        let threshold = self.owners.len() as u32 / (WIDTH + 1);
        let owner = self.owners[index];
        if owner.bit == 0 && owner.count > threshold {
            self.grant(index, work)
        }
    }

    /// For atomic nomination lists, do not grant spare bits until
    /// every eligible reverse role has received its owner.
    pub(super) fn update(
        &mut self,
        rank: u32,
        plan: Plan,
        leaves: &[u32],
        work: &mut Work,
        space: &mut Space<'_>,
    ) -> bool {
        let reset = self.owners.is_empty();
        let before = work.used;
        if reset {
            if rank != WIDTH + 1 || work.denied {
                return false;
            }
            if space.grow(&mut self.owners, leaves.len()).is_none() {
                work.denied = true;
                return false;
            }
            work.bytes = (self.owners.capacity() * size_of::<Owner>()) as u64;
            self.remaining = leaves.len() as u32;
            while self.owners.len() < leaves.len() {
                space.check();
                self.owners.resize(
                    (self.owners.len() + 4096).min(leaves.len()),
                    Owner::default(),
                );
            }
            for (i, &owner) in leaves.iter().enumerate() {
                if i.is_multiple_of(4096) {
                    space.check()
                }
                if owner != END {
                    self.consume(owner);
                }
            }
            for i in 0..rank as usize {
                self.full(i, work);
            }
        } else {
            self.full(rank as usize - 1, work);
        }
        // An unselected owner must consume at least one unassigned
        // leaf before it can reach threshold. Reserve a bit for each
        // such leaf, and spend the remainder on the largest supports.
        if plan == Plan::Fill {
            while self.pending != 0 && self.remaining < WIDTH - work.used {
                let mut best = 0;
                let mut count = 0;
                for (i, owner) in self.owners.iter().enumerate() {
                    if i.is_multiple_of(4096) {
                        space.check()
                    }
                    if owner.bit == 0 && owner.count > count {
                        count = owner.count;
                        best = i;
                    }
                }
                self.grant(best, work);
                work.slack += 1;
            }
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
            let reset = tree.admit(32, Plan::Reset, &mut work, &mut space);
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
    fn repeated_admissions_preserve_historical_counts_and_exact_suffixes() {
        let mut space = Space::new(None, 0, None).unwrap();
        for plan in [Plan::Reset, Plan::Fill] {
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
                    tree.admit(rank, plan, &mut work, &mut space);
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
                assert_eq!(work.slack > 0, plan == Plan::Fill);
            }
        }
    }
}
