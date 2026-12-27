//! Query-local reachability over the unchanged fiber image. No new edge list.
//! Reached endpoint roles and expandable roles are distinct. Only an actual
//! RDF ID, never equality of two unrelated leaders, certifies a meeting.
mod axis;
mod cover;
pub use cover::Lookahead;
mod direct;
mod factors;
mod guard;
pub use guard::{Guard, Selection};
mod support;
mod witness;
pub use support::Support;
pub use witness::{History, Reuse, Seed, Tables};
mod heads;
mod marks;
mod memo;
pub use memo::{Learned, Learning};
mod links;
pub use links::{LinkWork, Routing};
mod row;
mod search;
pub use search::Residency;
#[cfg(test)]
mod tests;

use super::{merge, Fibers};
use crate::contract::{Index, Order, Work};
use marks::Mask;

type Key = Option<u64>;
const FORWARD: Order = [0, 1, 2];
const REVERSE: Order = [2, 1, 0];

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Projection {
    /// Identity FIFO on the same physical quotient.
    Raw,
    /// One list per continuation class, coalescing the empty class.
    Group,
    /// Joint cells including one shared empty continuation per endpoint.
    Coalesced,
    /// All leaders plus the first live member of every other joint cell.
    Cells,
    /// Within each list also suppress aliases of prior continuation classes.
    Marks,
    /// Identical marks, obtained lazily without building terminal masks.
    Stream,
    /// Stream with direct joint heads and ordered gaps between live roles.
    Gaps,
    /// Gaps with a single minimum-witness table per guarded cursor.
    Indexed,
    /// Indexed with only first terminal heads and decreasing live arrivals.
    First,
    /// First with a complete one-hop certificate for each new live arrival.
    Cover,
}

impl Projection {
    fn indexed(self) -> bool {
        matches!(self, Self::Indexed | Self::First | Self::Cover)
    }

    fn gaps(self) -> bool {
        self == Self::Gaps || self.indexed()
    }

    fn live_only(self) -> bool {
        self.gaps() || matches!(self, Self::Cells | Self::Marks | Self::Stream)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Schedule {
    Forward,
    Reverse,
    /// Deliberately uncompetitive, returns after a decisive forward half.
    Early,
    Paired,
    Meeting,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Failure {
    Overflow,
    Budget,
    Incompatible,
}

#[derive(Default, Debug)]
pub struct Preparation {
    pub work: Work,
    pub mask_bytes: usize,
    pub retained_aliases: usize,
    pub positions: usize,
    pub peak_owner_keys: usize,
}

#[derive(Default, Debug)]
pub struct Stats {
    pub learned: Learned,
    pub links: LinkWork,
    pub lookahead: Lookahead,
    pub work: Work,
    pub events: [u64; 2],
    pub ends: u64,
    pub alias_reads: u64,
    pub repeated_heads: u64,
    pub dominated: u64,
    pub gap_probes: u64,
    pub skipped_aliases: u64,
    pub direct_heads: u64,
    pub suppressed: u64,
    pub seeks: u64,
    pub positions: u64,
    pub steps: u64,
    pub reused: u64,
    pub meetings: u64,
    pub class_pairs: u64,
    pub starts: [u64; 2],
    pub diagonal: u128,
    pub peak_records: usize,
    pub tables: Tables,
    pub history: History,
    pub selection: Selection,
    pub residency: Residency,
    pub expired_hits: u64,
    pub skipped_hits: u64,
    pub prepaid_pairs: u64,
    pub payment_probes: u64,
    pub releases: [u64; 3],
}

impl<const JOINT: bool> Fibers<JOINT> {
    fn role(&self, axis: usize, id: u64, w: &mut Work) -> Key {
        let head = self.directory(axis).unwrap().representative(id, w);
        let active = if self.core.terminals.is_some() {
            let order = if axis == 0 { FORWARD } else { REVERSE };
            self.core.count(order, &[head], w) > 0
        } else {
            self.core.domain[axis].lookup(head, w).is_some()
        };
        active.then_some(head)
    }
}

/// Borrow a compressed relation and optionally derive two terminal bitmaps.
/// Construction counters and the owner scratch limit are separate from a call.
pub struct Navigator<'a, const JOINT: bool> {
    db: &'a Fibers<JOINT>,
    mode: Projection,
    masks: [Mask; 2],
    positions: bool,
    retire: bool,
    defer: bool,
    support: Support,
    reuse: Reuse,
    guard: Option<Guard>,
    learning: Option<(Learning, usize)>,
    routing: Option<(Routing, usize)>,
}

impl<'a, const JOINT: bool> Navigator<'a, JOINT> {
    pub fn prepare(
        db: &'a Fibers<JOINT>,
        mode: Projection,
        max_words: usize,
        max_owner_keys: usize,
        prep: &mut Preparation,
    ) -> Result<Self, Failure> {
        let mut masks = [Mask::All, Mask::All];
        if matches!(
            mode,
            Projection::Coalesced | Projection::Cells | Projection::Marks
        ) {
            let mut words = max_words;
            for (index, axis) in [0, 2].into_iter().enumerate() {
                masks[index] =
                    Mask::build(db, axis, mode.live_only(), &mut words, max_owner_keys, prep)?;
            }
        }
        Ok(Self {
            db,
            mode,
            masks,
            positions: false,
            retire: false,
            defer: false,
            support: Support::All,
            reuse: Reuse::Separate,
            guard: None,
            learning: None,
            routing: None,
        })
    }

    /// Retain one interval per active list, including its inverse position.
    pub fn positions(mut self) -> Self {
        self.positions = true;
        self
    }

    /// Retire a root when the ordered product will never pivot on it again.
    pub fn retire(mut self) -> Self {
        self.retire = true;
        self
    }

    /// Avoid starting a cursor if the shared opposite cursor decides the pivot.
    pub fn defer(mut self) -> Self {
        self.defer = true;
        self
    }

    /// All filtered scans finish a row before retiring its forward root.
    pub fn support(mut self, policy: Support) -> Self {
        if policy.trims() {
            self.retire = true;
        }
        self.support = policy;
        self
    }

    /// Shared discovery tables require pending support. Ordered probes
    /// retain separate literal evidence and change only the scan order.
    pub fn reuse(mut self, mode: Reuse) -> Self {
        self.reuse = mode;
        if !mode.ordered() && mode != Reuse::Separate {
            self.retire = true;
            if self.support == Support::All {
                self.support = Support::Pending;
            }
        }
        self
    }

    /// Use first-occurrence representatives and hold direct proofs until
    /// the selected endpoint could have arrived in the raw FIFO.
    pub fn guard(mut self, policy: Guard) -> Self {
        self.guard = Some(policy);
        self
    }

    /// Bound the retained cell payload separately from logical records.
    /// Learning has count-local lifetime and never changes the index.
    pub fn learn(mut self, policy: Learning, bytes: usize) -> Result<Self, Failure> {
        if self.mode != Projection::Stream && !self.mode.gaps() {
            return Err(Failure::Incompatible);
        }
        self.learning = Some((policy, bytes));
        Ok(self)
    }

    /// Configure a query-local partial inverse for unit posting edges.
    pub fn routes(mut self, policy: Routing, cap: usize) -> Self {
        self.routing = Some((policy, cap));
        self
    }

    fn has_predicate(&self, p: u64, work: &mut Work) -> bool {
        if self.db.core.terminals.is_none() {
            self.db.core.domain[1].lookup(p, work).is_some()
        } else {
            self.db.core.count([1, 0, 2], &[p], work) != 0
        }
    }

    /// Only a real posting in a joint image proves that the ID is
    /// its own representative on both axes. It may still be inactive.
    fn continuation(&self, axis: usize, id: u64, head: u64, w: &mut Work) -> Key {
        if JOINT && self.mode.gaps() && id == head && self.db.core.terminals.is_none() {
            self.db.core.domain[axis].lookup(id, w).map(|_| id)
        } else {
            self.key(axis, id, w)
        }
    }

    fn key(&self, axis: usize, value: u64, w: &mut Work) -> Key {
        if self.mode == Projection::Raw {
            Some(value)
        } else {
            self.db.role(axis, value, w)
        }
    }
}

/// Bound the number of live dynamic records across the factor and all cursors.
/// This is a logical cap. Byte and RSS observations require a separate meter.
struct Budget {
    memo: Option<memo::Memo>,
    links: Option<links::Links>,
    used: usize,
    limit: usize,
}

impl Budget {
    #[cfg(test)]
    fn bare(limit: usize) -> Self {
        Self {
            limit,
            used: 0,
            memo: None,
            links: None,
        }
    }

    fn add(&mut self, n: usize, stats: &mut Stats) -> Result<(), Failure> {
        if n > self.limit - self.used {
            return Err(Failure::Budget);
        }
        self.used += n;
        stats.peak_records = stats.peak_records.max(self.used);
        Ok(())
    }
}
