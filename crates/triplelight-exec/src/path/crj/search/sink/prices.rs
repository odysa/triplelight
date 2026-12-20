//! A sink round prices two different resources. Each role has a private
//! next BFS event. The adjacency cell behind it may be common to many
//! roles. Snapshot the offers before deciding which cursors can move.
use super::{Meter, Pair, Side, Space, Table, Verdict, reserve};
use super::super::{Record, TermId};
use super::super::super::protocol::Tariff;

struct Posting(bool, Pair);

impl Record for Posting {
    type Key = (bool, Pair);
    fn key(&self) -> Self::Key { (self.0, self.1) }
}

struct Offer {
    root: u32,
    ordinal: u32,
    reverse: bool,
    first: bool,
    owed: u32,
}

/// Reuse the workspace across changes to the dependency graph. A
/// role's private token costs zero or one. Integral rounds therefore
/// leave only *posting* debt, saved by the side that owns the cursor.
pub(super) struct Round {
    alpha: u32,
    beta: u32,
    delta: u32,
    roles: Vec<Offer>,
    cells: Table<Posting>,
}

impl Round {
    pub(super) fn new(tariff: Tariff) -> Self {
        let (alpha, beta) = tariff.prices();
        Self { alpha, beta, delta: alpha + beta, roles: Vec::new(), cells: Table::new() }
    }

    pub(super) fn offer(&mut self, side: &Side<'_>, root: u32, ordinal: u32, reverse: bool, space: &mut Space<'_>) -> Option<()> {
        let (cell, owed) = side.posting_quote(root, self.alpha);
        let (_, first) = self.cells.intern(Posting(reverse, cell), space)?;
        self.delta = self.delta.min(owed + self.beta);
        reserve(&mut self.roles, 1, space)?;
        self.roles.push(Offer { root, ordinal, reverse, first, owed });
        Some(())
    }

    pub(super) fn settle(&mut self, sides: [&mut Side<'_>; 2], posting: (TermId, usize),
        table: &Table<Verdict>, meter: &mut Meter, space: &mut Space<'_>) -> Option<()> {
        let count = self.roles.len();
        let mut discount = 0u64;
        let mut delivered = false;
        for (i, role) in self.roles.drain(..).enumerate() {
            if i.is_multiple_of(256) { space.check() }
            let side = &mut *sides[usize::from(role.reverse)];
            // All buyers of the same posting see the same debt. Even
            // with no posting debt left, every delivery remains private.
            if !role.first { discount += u64::from(self.delta.min(role.owed)) }
            if role.owed + self.beta == self.delta {
                let pair = table.demand(role.ordinal);
                side.buy_seed(role.root, posting, pair, role.reverse, meter, space)?;
                delivered = true;
            } else if role.first && self.delta != 0 {
                // Integral private cost <= 1 implies delta <= owed.
                side.hold(role.root, self.alpha, role.owed - self.delta, space)?;
            }
        }
        // Zero-price rounds still advance at least one private cursor.
        debug_assert!(delivered);
        meter.bid(self.delta, count, self.cells.len(), discount);
        self.cells.clear(space);
        self.delta = self.alpha + self.beta;
        Some(())
    }
}
