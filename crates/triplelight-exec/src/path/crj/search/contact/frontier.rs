//! Dynamic positive proofs over an immutable order. Charge the active
//! column mass provisionally, subtract explicit negatives and replace
//! a closed row in full. Thus skipping a whole range never requires
//! summing the many different subsets of columns hidden in that range.
mod rank;
mod skip;
mod witness;
use rank::Ranked;
use witness::Witnesses;

use super::super::Side;
use super::{
    END, Groups, Meter, Plan, Product, Searches, Space, TermId, UNBOUND, exceptions::Active, retire,
};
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
    rank: rank::Work,
}

impl Stats {
    pub(super) fn record(&self, s: &mut String) {
        self.rank.record(s);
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
    fn tape_checkpoint(&self, id: u32) -> (u32, u64) {
        (self.roots.get(id).tail, self.seen.next_growth())
    }
    fn after_checkpoint(&self, id: u32, mark: u32) -> Option<(u32, TermId)> {
        let index = if mark == END {
            self.roots.get(id).first
        } else {
            self.seen.get(mark).next
        };
        if index == END {
            return None;
        }
        let node = self.seen.get(index);
        debug_assert_eq!(node.origin, id);
        Some((index, node.value))
    }
    fn arrival_ordinal(&self, root: u32, vertex: TermId) -> Option<u32> {
        self.seen.find((root, vertex))
    }
    fn reaches_root(&self, root: u32, target: &Self, other: u32) -> bool {
        self.has(root, target.roots.get(other).root)
    }
}

impl Searches<'_> {
    /// Retain both discovery marks and estimate the room for one
    /// additional distinct discovery on each side of the next pivot.
    fn checkpoint(&self, row: Role, column: Role) -> ([u32; 2], u64) {
        let [(f, x), (r, y)] =
            [row, column].map(|role| self.side(role.reverse).tape_checkpoint(role.id));
        ([f, r], x + y)
    }
    fn after(&self, role: Role, mark: u32) -> Option<(u32, TermId)> {
        self.side(role.reverse).after_checkpoint(role.id, mark)
    }
    fn reverse_witness(&self, row: Role, column: Role, space: &Space<'_>) -> Option<TermId> {
        self.side(column.reverse)
            .arrivals(Some(column.id), None, space)
            .map(|(_, v)| v)
            .filter(|&v| self.arrived(row, v).is_some())
            .min()
    }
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

struct Visit {
    k: u32,
    row: Row,
    prior: [u32; 2],
    yes: bool,
    paid: bool,
}

impl Visit {
    fn deep(&self, slot: Slot, walks: &Searches<'_>) -> bool {
        self.yes
            && !walks.connected(self.row.cursor, slot.cursor)
            && walks.arrived(self.row.cursor, slot.first).is_none()
            && walks.arrived(slot.cursor, self.row.first).is_none()
    }
}

pub(super) struct Order {
    slots: Vec<Slot>,
    mass: u64,
    live: Layer,
    known: Witnesses,
    rank: Option<Ranked>,
}

impl Groups {
    fn frontier_charge(&self, rows: usize, plan: Plan) -> u64 {
        Order::charge(self.live, plan)
            + (size_of::<retire::Credit>() * rows + size_of::<(u32, u32)>() * self.frequency.len())
                as u64
    }

    /// The histogram gives stable group ordinals and exact bucket
    /// sizes. Place each live column once, preserving its order.
    fn frontier(
        &self,
        keys: &[TermId],
        plan: Plan,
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
            known: Witnesses::new(plan),
            rank: if plan.ranked() {
                Some(Ranked::new(plan, self.live, space)?)
            } else {
                None
            },
        })
    }
}

impl Order {
    fn charge(n: usize, plan: Plan) -> u64 {
        let overhead = if plan.ranked() || plan == Plan::Double {
            1024
        } else {
            512
        };
        overhead
            + (size_of::<Slot>() * n
                + Layer::charge(n)
                + Witnesses::charge(plan, n)
                + Ranked::charge(plan, n)) as u64
    }

    /// Existing credits remain in the caller's row ledger. Here we
    /// only recreate the live roster and its current mass, then prime
    /// reverse evidence from the same retained tapes.
    fn from_links(
        links: &Active,
        n: usize,
        keys: &[TermId],
        weights: &[u64],
        reverse: bool,
        walks: &Searches<'_>,
        space: &Space<'_>,
    ) -> Option<Self> {
        let mut slots = Vec::new();
        slots.try_reserve_exact(n).ok()?;
        let mut mass = 0u64;
        links.remaining(space, |first, column| {
            if slots.len() >= n {
                return None;
            }
            let j = column as usize;
            mass = mass.checked_add(weights[j])?;
            let cursor = walks.retained(!reverse, keys[j])?;
            slots.push(Slot {
                first,
                cursor,
                column,
                after: END,
            });
            Some(())
        })?;
        if slots.len() != n {
            return None;
        }
        let mut after = n as u32;
        for i in (0..n).rev() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            if i + 1 < n && slots[i].first != slots[i + 1].first {
                after = i as u32 + 1;
            }
            slots[i].after = after;
        }
        let mut live = Layer::default();
        live.prepare(n, space)?;
        Some(Self {
            slots,
            mass,
            live,
            known: Witnesses::new(Plan::Switch),
            rank: Some(Ranked::new(Plan::Switch, n, space)?),
        })
    }

    fn erase(&mut self, k: u32, weight: u64, space: &Space<'_>) -> Option<()> {
        self.mass = self.mass.checked_sub(weight)?;
        self.live.erase(k, space);
        self.known.retire(k, space);
        if let Some(rank) = &mut self.rank {
            rank.retire(k)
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
        if self.rank.as_ref().is_some_and(Ranked::complete) {
            return None;
        }
        let layer = self
            .known
            .overlay(row.cursor, walks)
            .unwrap_or(&mut self.live);
        let hit = |k: u32| walks.arrived(self.slots.get(k as usize)?.cursor, row.first);
        while (start as usize) < self.slots.len() {
            let masked = self.rank.as_mut().and_then(|rank| {
                rank.candidate(
                    start,
                    row.first,
                    |i| hit(i).is_some(),
                    &mut stats.rank,
                    space,
                )
            });
            let k = masked.unwrap_or_else(|| layer.successor(start, hit, stats, space));
            let slot = *self.slots.get(k as usize)?;
            if stats.checks.is_multiple_of(4096) {
                space.check()
            }
            stats.checks += 1;
            if let Some(rank) = &mut self.rank
                && let Some(next) = rank.skip(k, start, row, walks, &mut stats.rank, space)
            {
                start = next;
                continue;
            }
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

    fn prime(&mut self, walks: &Searches<'_>, stats: &mut Stats, space: &mut Space<'_>) {
        if let Some(rank) = &mut self.rank {
            rank.prime(&self.slots, walks, &mut stats.rank, space);
        }
    }

    fn begin(
        &mut self,
        row: Row,
        prepaid: u64,
        walks: &Searches<'_>,
        stats: &mut Stats,
        space: &Space<'_>,
    ) -> Option<u64> {
        if let Some(rank) = &mut self.rank {
            rank.begin(row, walks, &mut stats.rank, space);
        }
        prepaid.checked_add(self.mass)
    }

    fn prepare(
        &mut self,
        row: Role,
        column: Role,
        checkpoint: [u64; 2],
        walks: &Searches<'_>,
        stats: &mut Stats,
        space: &mut Space<'_>,
    ) -> [u32; 2] {
        if self.rank.is_none() {
            return [END; 2];
        }
        let (tips, pages) = walks.checkpoint(row, column);
        Ranked::protect(&mut self.rank, pages, checkpoint, &mut stats.rank, space);
        tips
    }

    fn observe(
        &mut self,
        visit: &Visit,
        walks: &Searches<'_>,
        stats: &mut Stats,
        space: &mut Space<'_>,
    ) -> Option<()> {
        stats.paid += u64::from(visit.paid);
        if let Some(rank) = &mut self.rank {
            rank.observe(&self.slots, visit, walks, stats, space)
        } else {
            self.known.observe(&self.slots, visit, walks, stats, space)
        }
    }
}

impl Product<'_> {
    pub(super) fn frontier_index(
        &mut self,
        walks: &Searches<'_>,
        space: &mut Space<'_>,
    ) -> Option<Option<Order>> {
        let groups = std::mem::take(&mut self.groups);
        let charge = groups.frontier_charge(self.rows.keys.len(), self.plan);
        let retired = groups.payload();
        let order = space.exchange(groups, retired, charge, |g, space| {
            g.frontier(self.columns.keys, self.plan, self.reverse, walks, space)
        })?;
        if order.is_some() {
            self.trial.index_bytes = charge
        }
        Some(order)
    }

    pub(super) fn upgrade(
        &mut self,
        links: Active,
        live: usize,
        walks: &Searches<'_>,
        space: &mut Space<'_>,
    ) -> Option<Result<Order, Active>> {
        let charge = Order::charge(live, Plan::Switch);
        let retained = (self.rows.keys.len() * size_of::<retire::Credit>()) as u64;
        let refund = self.trial.index_bytes.checked_sub(retained)?;
        self.trial.guard.request(charge);
        let order = space.upgrade(links, refund, charge, |old, space| {
            Order::from_links(
                old,
                live,
                self.columns.keys,
                self.columns.mass,
                self.reverse,
                walks,
                space,
            )
        })?;
        if order.is_ok() {
            self.trial.guard.upgrade(refund);
        }
        Some(order)
    }

    pub(super) fn frontier_count(
        &mut self,
        order: Order,
        walks: &mut Searches<'_>,
        calls: &mut usize,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<u64> {
        let start = self.account(walks, space)?;
        self.finish_frontier(order, start, walks, calls, meter, space)
    }

    pub(super) fn finish_frontier(
        &mut self,
        mut order: Order,
        progress: retire::Progress,
        walks: &mut Searches<'_>,
        calls: &mut usize,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<u64> {
        let (rows, columns) = (self.rows, self.columns);
        let (mut ledger, mut sum, next) = progress.resume();
        order.prime(walks, &mut self.trial.frontier, space);
        // A failed unmatched probe may already have exhausted a column.
        for k in 0..order.slots.len() {
            if k.is_multiple_of(4096) {
                space.check()
            }
            let slot = order.slots[k];
            if walks.finished(slot.cursor) {
                let j = slot.column as usize;
                self.close_column(walks, next, j, &mut ledger, space)?;
                order.erase(k as u32, columns.mass[j], space)?;
                self.trial.frontier.preclosed += 1;
            }
        }
        for (i, &key) in rows.keys.iter().enumerate().skip(next) {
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
            let mut mass =
                order.begin(row, ledger[i].mass, walks, &mut self.trial.frontier, space)?;
            let mut start = 0;
            while let Some(k) = order.next(start, row, walks, &mut self.trial.frontier, space) {
                let slot = order.slots[k as usize];
                let j = slot.column as usize;
                let before = meter.contact_work()[0];
                let prior = order.prepare(
                    row.cursor,
                    slot.cursor,
                    [before, *calls as u64],
                    walks,
                    &mut self.trial.frontier,
                    space,
                );
                let answer = self.visit(walks, i, j, calls, meter, space)?;
                let visit = Visit {
                    k,
                    row,
                    prior,
                    yes: answer != 0,
                    paid: meter.contact_work()[0] > before,
                };
                order.observe(&visit, walks, &mut self.trial.frontier, space)?;
                if answer == 0 {
                    self.trial.retired.negative();
                    mass = mass.checked_sub(columns.mass[j])?;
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
