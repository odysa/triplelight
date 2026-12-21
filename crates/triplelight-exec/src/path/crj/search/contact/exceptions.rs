//! Residual index for an incomplete contact certificate. The index
//! freezes the original first arrivals, never a moving traversal label.
//! Every excluded group is credited as one scalar. Every other group
//! contains an exception, except for at most one direct singleton.
use super::{END, IdMap, Space, TermId, UNBOUND};

struct Group {
    label: TermId,
    head: u32,
    tail: u32,
    mass: u64,
}

impl Group {
    fn start(label: TermId, index: u32, mass: u64) -> Self {
        Self {
            label,
            head: index,
            tail: index,
            mass,
        }
    }

    fn append(&mut self, index: u32, mass: u64, next: &mut [u32]) -> Option<()> {
        self.mass = self.mass.checked_add(mass)?;
        next[self.tail as usize] = index;
        self.tail = index;
        Some(())
    }

    fn credit(
        &self,
        s: TermId,
        f: TermId,
        next: &[u32],
        visit: &mut impl FnMut(usize) -> Option<u64>,
    ) -> Option<u64> {
        if self.label == s || self.label == f {
            return Some(self.mass);
        }
        let mut total = 0u64;
        let mut i = self.head;
        while i != END {
            total = total.checked_add(visit(i as usize)?)?;
            i = next[i as usize];
        }
        Some(total)
    }
}

pub(super) struct Index {
    groups: Vec<Group>,
    next: Vec<u32>,
}

impl Index {
    /// A 24-byte record per group, four bytes per column and the
    /// temporary ordinal map including spare buckets and control bytes.
    /// The surrounding product already caps both axes at 2^24 keys.
    pub(super) fn charge(columns: usize) -> u64 {
        512 + 96 * columns as u64
    }

    pub(super) fn build(first: &[TermId], weights: &[u64], space: &Space<'_>) -> Option<Self> {
        let mut groups: Vec<Group> = Vec::new();
        let mut next = Vec::new();
        let mut by_label = IdMap::<usize>::default();
        groups.try_reserve_exact(first.len()).ok()?;
        next.try_reserve_exact(first.len()).ok()?;
        by_label.try_reserve(first.len()).ok()?;
        for (i, &label) in first.iter().enumerate() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            next.push(END);
            if label == UNBOUND {
                continue;
            }
            let k = *by_label.entry(label).or_insert(groups.len());
            if let Some(group) = groups.get_mut(k) {
                group.append(i as u32, weights[i], &mut next)?;
            } else {
                groups.push(Group::start(label, i as u32, weights[i]));
            }
        }
        Some(Self { groups, next })
    }

    /// First-appearance group order and stable order within a group
    /// keep the exception stream independent of hash iteration order.
    pub(super) fn row(
        &self,
        s: TermId,
        first: TermId,
        mut visit: impl FnMut(usize) -> Option<u64>,
    ) -> Option<u64> {
        self.groups.iter().try_fold(0u64, |total, group| {
            total.checked_add(group.credit(s, first, &self.next, &mut visit)?)
        })
    }
}
