//! A map per cursor, keyed by terminal classes of the current predicate.
//! An entry promises the class on a FIFO list ahead of any new expansion.
//! A positive literal, if present, is the least such predecessor seen.
use super::{heads::Heads, Budget, Failure, Key, Navigator, Order, Stats};
use std::collections::{hash_map::Entry, HashMap};
use std::mem::size_of;

#[derive(Default)]
pub(super) struct Frontier {
    promises: HashMap<u64, Key>,
    seeded: bool,
}

#[derive(Default, Debug)]
pub struct Lookahead {
    pub rows: u64,
    pub heads: u64,
    pub seeded: u64,
    pub promised: u64,
    pub improvements: u64,
    pub excluded: u64,
    pub redundant: u64,
}

/// Kept out of the compact cursor layouts, even when an experiment is built.
pub(super) trait Extra: Default {
    fn map(&mut self) -> Option<&mut Frontier> {
        None
    }
    fn records(&self) -> usize {
        0
    }
    fn bytes(&self) -> [usize; 2] {
        [0; 2]
    }
}

impl Extra for () {}

impl Extra for Frontier {
    fn map(&mut self) -> Option<&mut Frontier> {
        Some(self)
    }
    fn records(&self) -> usize {
        self.promises.len()
    }
    fn bytes(&self) -> [usize; 2] {
        [self.promises.len(), self.promises.capacity()].map(|n| n * size_of::<(u64, Key)>())
    }
}

impl Frontier {
    pub(super) fn seed<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        order: Order,
        root: Key,
        p: u64,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<(), Failure> {
        if !self.seeded {
            self.seeded = true;
            if let Some(id) = root {
                self.include(nav, order, ([id, p], None), budget, stats)?;
            }
        }
        Ok(())
    }

    /// Return (new positive evidence, new FIFO obligation). Only a complete
    /// scan can rule out either. All members of a terminal class share
    /// exactly these predecessors, so one compressed key pays for the class.
    pub(super) fn include<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        order: Order,
        (prefix, literal): ([u64; 2], Key),
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<(bool, bool), Failure> {
        stats.lookahead.rows += 1;
        let mut heads = Heads::open(nav, order, Some(prefix), stats);
        let mut changed = false;
        let mut enqueue = false;
        while let Some(head) = heads.next(nav, order, budget, stats) {
            let cost = &mut stats.lookahead;
            cost.heads += 1;
            match self.promises.entry(head) {
                Entry::Vacant(slot) => {
                    budget.add(1, stats)?;
                    slot.insert(literal);
                    if literal.is_some() {
                        stats.lookahead.improvements += 1;
                        stats.lookahead.promised += 1;
                        changed = true;
                        enqueue = true;
                    } else {
                        stats.lookahead.seeded += 1;
                    }
                }
                Entry::Occupied(mut slot) => {
                    if let Some(x) = literal {
                        if slot.get().is_none_or(|y| x < y) {
                            slot.insert(Some(x));
                            cost.improvements += 1;
                            changed = true;
                        }
                    }
                }
            }
        }
        Ok((changed, enqueue))
    }
}
