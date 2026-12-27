//! Recover a direct positive hit from a discovery, a terminal leader
//! arrival, or one epoch in the opposite factor. The discovery case
//! must keep terminal hits with no live continuation separately.
use super::{
    axis::Endpoint, row::Hit, witness::Discovery, Budget, Failure, Key, Navigator, Projection,
    Reuse, Stats,
};
use std::collections::HashSet;

mod lifetime;
pub(super) use lifetime::{Detachable, Inline, Lifetime};

#[derive(Clone, Copy)]
enum Source {
    Explicit,
    Leaders,
    Discovered,
    Stamp(usize),
}

pub(super) struct Direct {
    source: Source,
    keys: HashSet<Key>,
    active: usize,
}

/// The cursor can use immediate credit or a cut-preserving test.
/// Only immediate credit supports expiry and prepayment.
pub(super) trait Evidence: Sized {
    type State: super::row::Pause;
    type Retention: Lifetime;
    fn frontier(&mut self) -> Option<&mut super::cover::Frontier> {
        None
    }
    fn arrived(&self, _key: u64) -> bool {
        unreachable!("posting reuse requires a complete positive register")
    }
    fn closed(&self, _goal: Endpoint<'_>) -> bool {
        unreachable!("only a complete terminal register can release its traversal")
    }
    fn open<const J: bool>(
        nav: &Navigator<J>,
        meet: bool,
        stamp: Option<usize>,
        stats: &mut Stats,
    ) -> Self;
    fn slots(&self) -> usize;
    fn bytes(&self, discovery: &Discovery) -> [usize; 4];
    fn has(&self, goal: Endpoint<'_>, discovery: &Discovery, cut: Key, stats: &mut Stats) -> bool;
    fn register(
        &mut self,
        hit: &Hit,
        goal: Endpoint<'_>,
        discovery: &Discovery,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<(), Failure>;
    fn end(&mut self) {}
    fn release(&self, _stats: &mut Stats) {}
}

impl Evidence for Direct {
    type State = super::row::Separate;
    type Retention = Inline;
    fn open<const J: bool>(
        nav: &Navigator<J>,
        meet: bool,
        stamp: Option<usize>,
        _: &mut Stats,
    ) -> Self {
        let mode = nav.mode;
        let reuse = nav.reuse.direct();
        let raw = mode == Projection::Raw;
        let source = match reuse {
            Reuse::Epoch if stamp.is_some() => Source::Stamp(stamp.unwrap()),
            Reuse::Leader if raw => Source::Discovered,
            Reuse::Leader if meet => Source::Leaders,
            Reuse::Raw | Reuse::Joint | Reuse::Epoch if raw => Source::Discovered,
            Reuse::Joint | Reuse::Epoch if J => Source::Discovered,
            _ => Source::Explicit,
        };
        Self {
            source,
            keys: HashSet::new(),
            active: 0,
        }
    }

    fn slots(&self) -> usize {
        self.keys.len()
    }

    fn bytes(&self, discovery: &Discovery) -> [usize; 4] {
        discovery
            .bytes([self.keys.len(), self.keys.capacity()].map(|n| n * std::mem::size_of::<Key>()))
    }

    fn has(&self, goal: Endpoint<'_>, discovery: &Discovery, _: Key, _: &mut Stats) -> bool {
        self.has_key(goal.key(), goal, discovery)
    }

    /// Called before updating discovery, so first credit is distinguishable
    /// even on a return to the seeded root.
    fn register(
        &mut self,
        hit: &Hit,
        goal: Endpoint<'_>,
        discovery: &Discovery,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<(), Failure> {
        let key = hit.reached;
        if !self.has_key(key, goal, discovery) {
            match self.source {
                Source::Leaders => debug_assert_eq!(key, Some(hit.id)),
                Source::Discovered if hit.continuation.is_some() => {
                    debug_assert_eq!(key, hit.continuation)
                }
                Source::Stamp(epoch) => goal.mark(key, epoch),
                _ => {
                    budget.add(1, stats)?;
                    self.keys.insert(key);
                }
            }
            self.active += 1;
        }
        Ok(())
    }
}

impl Direct {
    pub(super) fn pending(&self) -> usize {
        self.active
    }

    fn has_key(&self, key: Key, axis: Endpoint<'_>, discovery: &Discovery) -> bool {
        match self.source {
            Source::Explicit => self.keys.contains(&key),
            Source::Leaders => discovery.literal(key),
            Source::Discovered => discovery.positive(key) || self.keys.contains(&key),
            Source::Stamp(epoch) => axis.marked(key, epoch),
        }
    }

    pub(super) fn expire(
        &mut self,
        goal: Endpoint<'_>,
        discovery: &Discovery,
        budget: &mut Budget,
        stats: &mut Stats,
    ) {
        if self.has(goal, discovery, None, stats) {
            if self.keys.remove(&goal.key()) {
                budget.used -= 1;
            }
            self.active -= 1;
            stats.expired_hits += 1;
        }
    }

    /// No materialized payment list. An empty release is constant time.
    /// With inferred ownership, a nonempty release may visit the suffix.
    pub(super) fn pay(
        &self,
        goal: Endpoint<'_>,
        discovery: &Discovery,
        stats: &mut Stats,
        mut credit: impl FnMut(Key) -> Result<(), Failure>,
    ) -> Result<(), Failure> {
        if self.active == 0 {
            return Ok(());
        }
        if matches!(self.source, Source::Explicit) {
            for &key in &self.keys {
                stats.payment_probes += 1;
                credit(key)?;
            }
        } else {
            let mut owed = self.active;
            for key in goal.future() {
                stats.payment_probes += 1;
                if self.has_key(key, goal, discovery) {
                    credit(key)?;
                    owed -= 1;
                    if owed == 0 {
                        break;
                    }
                }
            }
            assert_eq!(owed, 0);
        }
        Ok(())
    }
}
