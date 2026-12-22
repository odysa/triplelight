//! A frozen order of nonempty rows coexists with ordinary deferred
//! counts. For each label, emit rows from latest to earliest. Groups
//! themselves are in decreasing order of their last occurrence.
mod packing;
mod parking;
mod thread;
pub(super) use parking::{Coverage, Discharge, Parking, Review};
pub(super) use thread::Position;

use super::{TermId, UNBOUND};
use std::hash::{BuildHasher, RandomState};

#[derive(Default, Clone)]
pub(super) struct Credit {
    mass: u64,
    pairs: u32,
    order: u32,
}

impl Credit {
    /// The short-key layouts prepend to this row's due list in the
    /// upper half. Preserve the lower half, which belongs either to a
    /// distinct-column count or to a second obligation. Only the row
    /// owner consumes the list. The codec decodes the credits before
    /// any withdrawal, merge or count lookup.
    fn link_due(&mut self, head: u16) -> u16 {
        let previous = (self.pairs >> 16) as u16;
        self.pairs = (self.pairs & 0xffff) | (u32::from(head) << 16);
        previous
    }

    pub(super) fn mass(&self) -> u64 {
        self.mass
    }

    pub(super) fn pairs(&self) -> u64 {
        self.pairs.into()
    }

    pub(super) fn add(&mut self, weight: u64) -> Option<()> {
        self.mass = self.mass.checked_add(weight)?;
        self.pairs += 1;
        Some(())
    }

    pub(super) fn withdraw(&mut self, weight: u64) -> Option<()> {
        self.mass = self.mass.checked_sub(weight)?;
        self.pairs = self.pairs.checked_sub(1)?;
        Some(())
    }

    pub(super) fn merge(&mut self, prior: &Self) -> Option<()> {
        self.mass = self.mass.checked_add(prior.mass)?;
        self.pairs += prior.pairs;
        Some(())
    }
}

// Factor reservation limits the combined number of roles to 2^24.
// The spare word per credit holds a row ordinal, a group-head flag
// and one quarter of a 28-bit jump. A block records the exclusive
// end of the group containing the last of its four ordinals.
const HEAD: u32 = 1 << 24;
const SHIFT: u32 = 25;

fn seal(entries: &mut [Credit], start: usize, end: usize, tick: &mut impl FnMut()) {
    for block in start / 4..end / 4 {
        tick();
        for k in 0..4 {
            let part = ((end >> (7 * k)) & 127) as u32;
            entries[block * 4 + k].order |= part << SHIFT;
        }
    }
}

pub(super) struct Order<'a>(&'a [Credit]);

impl<'a> Order<'a> {
    pub(super) fn new(ledger: &'a [Credit], length: usize) -> Self {
        Self(&ledger[..length])
    }

    pub(super) fn row(&self, at: usize) -> usize {
        (self.0[at].order & (HEAD - 1)) as usize
    }

    pub(super) fn head(&self, at: usize) -> bool {
        self.0[at].order & HEAD != 0
    }

    pub(super) fn next_group(&self, at: usize) -> usize {
        let base = at & !3;
        for k in at + 1..(base + 4).min(self.0.len()) {
            if self.head(k) {
                return k;
            }
        }
        if base + 4 >= self.0.len() {
            return self.0.len();
        }
        let mut end = 0;
        for k in 0..4 {
            end |= ((self.0[base + k].order >> SHIFT) as usize) << (7 * k);
        }
        end
    }
}

/// Before any credit, borrow the mass words for a hash table. The high
/// half stores a bucket head and the low half the previous row of this
/// label. Pair counts temporarily carry collision links and a non-head
/// flag. Stop at the first equal entry. Only *other* labels can incur
/// collisions, so expected work is linear even for repeated labels.
/// The choice of hash key affects neither the order nor the proof.
pub(super) fn arrange(ledger: &mut [Credit], first: &[TermId], check: impl Fn()) -> usize {
    const INTERIOR: u32 = 1 << 31;
    let m = ledger.len();
    assert!(m <= HEAD as usize && m == first.len());
    let hashes = RandomState::new();
    let mut work = 0usize;
    let mut tick = || {
        work += 1;
        if work.is_multiple_of(4096) {
            check();
        }
    };
    for (i, &label) in first.iter().enumerate() {
        tick();
        if label == UNBOUND {
            continue;
        }
        let bucket = hashes.hash_one(label) as usize % m;
        let mut prev = (ledger[bucket].mass >> 32) as u32;
        ledger[i].pairs = prev;
        while prev != 0 {
            tick();
            let j = prev as usize - 1;
            if first[j] == label {
                ledger[j].pairs |= INTERIOR;
                ledger[i].mass |= u64::from(prev);
                break;
            }
            prev = ledger[j].pairs & !INTERIOR;
        }
        ledger[bucket].mass = (ledger[bucket].mass & 0xffff_ffff) | ((i as u64 + 1) << 32);
    }
    let mut end = 0;
    for i in (0..m).rev() {
        tick();
        if first[i] == UNBOUND || ledger[i].pairs & INTERIOR != 0 {
            continue;
        }
        let start = end;
        let mut row = i + 1;
        while row > 0 {
            tick();
            row -= 1;
            ledger[end].order = row as u32 | if end == start { HEAD } else { 0 };
            end += 1;
            row = ledger[row].mass as u32 as usize;
        }
        seal(ledger, start, end, &mut tick);
    }
    for entry in ledger {
        tick();
        entry.mass = 0;
        entry.pairs = 0;
    }
    end
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeMap;

    fn check(first: Vec<TermId>) {
        let mut groups = BTreeMap::<u64, Vec<usize>>::new();
        for i in (0..first.len()).rev() {
            if first[i] != UNBOUND {
                groups.entry(first[i].0).or_default().push(i);
            }
        }
        let mut expected = groups.into_values().collect::<Vec<_>>();
        expected.sort_unstable_by_key(|rows| std::cmp::Reverse(rows[0]));
        let mut ledger = vec![Credit::default(); first.len()];
        let opened = arrange(&mut ledger, &first, || {});
        for row in &mut ledger {
            assert_eq!((row.mass(), row.pairs()), (0, 0));
            row.add(23).unwrap();
            assert_eq!((row.mass(), row.pairs()), (23, 1));
        }
        let order = Order::new(&ledger, opened);
        let mut start = 0;
        for group in expected {
            let end = start + group.len();
            for (k, row) in group.into_iter().enumerate() {
                let at = start + k;
                assert_eq!(order.row(at), row);
                assert_eq!(order.head(at), k == 0);
                assert_eq!(order.next_group(at), end);
            }
            start = end;
        }
        assert_eq!(start, opened);
    }

    #[test]
    fn packed_group_boundaries_survive_credits_and_unaligned_tails() {
        for n in 0..40 {
            for width in 1..10 {
                check(
                    (0..n)
                        .map(|i| {
                            if (i + 5) % 7 == 0 {
                                UNBOUND
                            } else {
                                TermId(i % width + 1)
                            }
                        })
                        .collect(),
                );
            }
        }
        check(vec![TermId(1); 16_519]);
        check((0..25_003).map(|i| TermId((i * 43) % 19 + 1)).collect());
    }
}
