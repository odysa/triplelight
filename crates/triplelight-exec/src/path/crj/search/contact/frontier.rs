//! Dynamic positive proofs over an immutable order. Charge the active
//! column mass provisionally, subtract explicit negatives and replace
//! a closed row in full. Thus skipping a whole range never requires
//! summing the many different subsets of columns hidden in that range.
mod skip;

use super::super::Side;
use super::{END, Groups, Meter, Plan, Product, Searches, Space, TermId, UNBOUND, retire};
use skip::Layer;
use std::fmt::Write;

#[derive(Default)]
pub(super) struct Stats {
    checks: u64,
    hops: u64,
    groups: u64,
    direct: u64,
    paid: u64,
    preclosed: u64,
    promotions: u64,
    jump_bytes: u64,
    throttled: bool,
}

impl Stats {
    pub(super) fn record(&self, s: &mut String) {
        write!(
            s,
            r#","contact_ordinal_checks":{},"contact_local_hops":{},"contact_group_skips":{}"#,
            self.checks, self.hops, self.groups
        )
        .unwrap();
        write!(
            s,
            r#","contact_direct_skips":{},"contact_paid":{},"contact_preclosed":{}"#,
            self.direct, self.paid, self.preclosed
        )
        .unwrap();
        write!(
            s,
            r#","contact_promotions":{},"contact_jump_bytes":{},"contact_jump_limited":{}"#,
            self.promotions, self.jump_bytes, self.throttled
        )
        .unwrap();
    }
}

/// Stable handle to a retained private traversal. The order uses
/// these handles only to ask for proofs. It never owns a search.
#[derive(Clone, Copy)]
struct Role {
    reverse: bool,
    id: u32,
}

impl Side<'_> {
    fn arrival_ordinal(&self, root: u32, vertex: TermId) -> Option<u32> {
        self.seen.find((root, vertex))
    }
    fn reaches_root(&self, root: u32, target: &Self, other: u32) -> bool {
        self.has(root, target.roots.get(other).root)
    }
}

impl Searches<'_> {
    fn retained(&self, reverse: bool, key: TermId) -> Option<Role> {
        Some(Role {
            reverse,
            id: self.side(reverse).lookup(key)?,
        })
    }
    fn arrived(&self, role: Role, value: TermId) -> Option<u32> {
        self.side(role.reverse).arrival_ordinal(role.id, value)
    }
    fn finished(&self, role: Role) -> bool {
        self.side(role.reverse).exhausted(role.id)
    }
    fn connected(&self, a: Role, b: Role) -> bool {
        let f = self.side(a.reverse);
        let r = self.side(b.reverse);
        f.reaches_root(a.id, r, b.id) || r.reaches_root(b.id, f, a.id)
    }
    fn first_witness(&self, a: Role, b: Role, space: &Space<'_>) -> Option<TermId> {
        self.side(a.reverse)
            .arrivals(Some(a.id), None, space)
            .map(|(_, v)| v)
            .find(|&v| self.arrived(b, v).is_some())
    }
}

#[derive(Clone, Copy)]
struct Row {
    key: TermId,
    first: TermId,
    cursor: Role,
}

#[derive(Clone, Copy)]
struct Slot {
    first: TermId,
    cursor: Role,
    column: u32,
    after: u32,
}

pub(super) struct Order {
    slots: Vec<Slot>,
    mass: u64,
    live: Layer,
    hidden: Layer,
    pivot: Option<TermId>,
}

impl Groups {
    fn frontier_charge(&self, rows: usize, pivot: bool) -> u64 {
        let layers = 1 + usize::from(pivot);
        512 + (size_of::<retire::Credit>() * rows
            + size_of::<(u32, u32)>() * self.frequency.len()
            + size_of::<Slot>() * self.live
            + layers * Layer::charge(self.live)) as u64
    }

    /// The histogram gives stable group ordinals and exact bucket
    /// sizes. Place each live column once, preserving its order.
    fn frontier(
        &self,
        keys: &[TermId],
        reverse: bool,
        walks: &Searches<'_>,
        space: &Space<'_>,
    ) -> Option<Order> {
        let mut offsets: Vec<(u32, u32)> = Vec::new();
        offsets.try_reserve_exact(self.frequency.len()).ok()?;
        let mut slots = Vec::new();
        slots.try_reserve_exact(self.live).ok()?;
        let empty = Slot {
            first: UNBOUND,
            cursor: Role { reverse, id: END },
            column: END,
            after: END,
        };
        while slots.len() < self.live {
            space.check();
            slots.resize(self.live.min(slots.len() + 4096), empty);
        }
        for (j, &first) in self.first.iter().enumerate() {
            if j.is_multiple_of(4096) {
                space.check()
            }
            if first == UNBOUND {
                continue;
            }
            let label = self.frequency.get(&first)?;
            let group = label.ordinal as usize;
            if offsets.len() == group {
                let start = offsets.last().map_or(0, |v| v.1);
                offsets.push((start, start + label.count));
            }
            let (next, after) = offsets.get_mut(group)?;
            let cursor = walks.retained(!reverse, keys[j])?;
            slots[*next as usize] = Slot {
                first,
                cursor,
                column: j as u32,
                after: *after,
            };
            *next += 1;
        }
        let mut live = Layer::default();
        live.prepare(slots.len(), space)?;
        Some(Order {
            slots,
            mass: self.weight,
            live,
            hidden: Layer::default(),
            pivot: None,
        })
    }
}

impl Order {
    fn erase(&mut self, k: u32, weight: u64, space: &Space<'_>) -> Option<()> {
        self.mass = self.mass.checked_sub(weight)?;
        self.live.erase(k, space);
        if self.pivot.is_some() {
            self.hidden.erase(k, space);
        }
        Some(())
    }

    /// Query the promoted layer only after the row has reached the
    /// promoted vertex. Reverse hits on the row's first label are
    /// permanent local deletions shared by every row with that label.
    fn next(
        &mut self,
        mut start: u32,
        row: Row,
        walks: &Searches<'_>,
        stats: &mut Stats,
        space: &mut Space<'_>,
    ) -> Option<u32> {
        let layer = if self
            .pivot
            .is_some_and(|h| walks.arrived(row.cursor, h).is_some())
        {
            &mut self.hidden
        } else {
            &mut self.live
        };
        let hit = |k: u32| walks.arrived(self.slots.get(k as usize)?.cursor, row.first);
        while (start as usize) < self.slots.len() {
            let k = layer.successor(start, hit, stats, space);
            let slot = *self.slots.get(k as usize)?;
            if stats.checks.is_multiple_of(4096) {
                space.check()
            }
            stats.checks += 1;
            if slot.first == row.key || walks.arrived(row.cursor, slot.first).is_some() {
                stats.groups += 1;
                start = slot.after;
            } else if walks.connected(row.cursor, slot.cursor) {
                stats.direct += 1;
                start = k + 1;
            } else {
                return Some(k);
            }
        }
        None
    }

    /// The first successful decision requiring two non-first arrivals
    /// nominates its earliest forward witness. A single scan discovers
    /// all reverse roots that have reached it. Every later reverse step
    /// occurs within a visit to one known column.
    fn observe(
        &mut self,
        k: u32,
        row: Row,
        walks: &Searches<'_>,
        stats: &mut Stats,
        space: &Space<'_>,
    ) -> Option<()> {
        let slot = self.slots[k as usize];
        if let Some(h) = self.pivot {
            if walks.arrived(slot.cursor, h).is_some() {
                self.hidden.erase(k, space);
            }
            return Some(());
        }
        if walks.arrived(row.cursor, slot.first).is_some()
            || walks.arrived(slot.cursor, row.first).is_some()
            || walks.connected(row.cursor, slot.cursor)
        {
            return Some(());
        }
        let h = walks.first_witness(row.cursor, slot.cursor, space)?;
        self.hidden.prepare(self.slots.len(), space)?;
        for (i, entry) in self.slots.iter().enumerate() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            if walks.finished(entry.cursor) || walks.arrived(entry.cursor, h).is_some() {
                self.hidden.erase(i as u32, space);
            }
        }
        self.pivot = Some(h);
        stats.promotions += 1;
        Some(())
    }
}

impl Product<'_> {
    pub(super) fn frontier_index(
        &mut self,
        walks: &Searches<'_>,
        space: &mut Space<'_>,
    ) -> Option<Option<Order>> {
        let groups = std::mem::take(&mut self.groups);
        let charge = groups.frontier_charge(self.rows.keys.len(), self.plan == Plan::Pivot);
        let retired = groups.payload();
        let order = space.exchange(groups, retired, charge, |g, space| {
            g.frontier(self.columns.keys, self.reverse, walks, space)
        })?;
        if order.is_some() {
            self.trial.index_bytes = charge
        }
        Some(order)
    }

    pub(super) fn frontier_count(
        &mut self,
        mut order: Order,
        walks: &mut Searches<'_>,
        calls: &mut usize,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<u64> {
        let mut sum = self.reverse_count(walks, space)?;
        let (rows, columns) = (self.rows, self.columns);
        let mut ledger = retire::credits(rows.keys.len(), space)?;
        // A failed unmatched probe may already have exhausted a column.
        for k in 0..order.slots.len() {
            if k.is_multiple_of(4096) {
                space.check()
            }
            let slot = order.slots[k];
            if walks.finished(slot.cursor) {
                let j = slot.column as usize;
                self.close_column(walks, 0, j, &mut ledger, space)?;
                order.erase(k as u32, columns.mass[j], space)?;
                self.trial.frontier.preclosed += 1;
            }
        }
        for (i, &key) in rows.keys.iter().enumerate() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let Some(Some(first)) = walks.first_contact(key, self.reverse, space) else {
                continue;
            };
            let row = Row {
                key,
                first,
                cursor: walks.retained(self.reverse, key)?,
            };
            let mut mass = ledger[i].mass.checked_add(order.mass)?;
            let mut start = 0;
            while let Some(k) = order.next(start, row, walks, &mut self.trial.frontier, space) {
                let slot = order.slots[k as usize];
                let j = slot.column as usize;
                let prior = meter.contact_work()[0];
                let answer = self.visit(walks, i, j, calls, meter, space)?;
                self.trial.frontier.paid += u64::from(meter.contact_work()[0] > prior);
                if answer == 0 {
                    self.trial.retired.negative();
                    mass = mass.checked_sub(columns.mass[j])?;
                }
                // A negative may exhaust just the row, leaving a new
                // reverse hit on the promoted label for all later rows.
                if self.plan == Plan::Pivot && (answer != 0 || order.pivot.is_some()) {
                    order.observe(k, row, walks, &mut self.trial.frontier, space)?;
                }
                if walks.finished(slot.cursor) {
                    self.close_column(walks, i + 1, j, &mut ledger, space)?;
                    order.erase(k, columns.mass[j], space)?;
                }
                if walks.finished(row.cursor) {
                    mass = self.close_row(walks, i, &ledger[i], space)?;
                    break;
                }
                start = k + 1;
            }
            sum = sum.checked_add(rows.mass[i].checked_mul(mass)?)?;
        }
        Some(sum)
    }
}
