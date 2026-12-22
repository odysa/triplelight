//! Charge key and cursor once. A closed cursor keeps its certificate.
//! Each lookup borrows the maps until both directions finish, so a new
//! slot's actual usable capacity becomes visible at the end of the pivot.
use std::mem::size_of;

#[derive(Debug, Default)]
struct Opening {
    side: usize,
    bodies: usize,
    combined: usize,
}

#[derive(Default, Debug)]
pub struct Residency {
    pub pair_bytes: usize,
    pub body_bytes: usize,
    pub ends: usize,
    pub records_returned: usize,
    pub bytes_returned: usize,
    pub capacity_returned: usize,
    pub present: usize,
    pub active: usize,
    pub closed: usize,
    pub boxed: usize,
    pub boxed_slots: usize,
    pub boxed_growth: usize,
    pub with_tables: usize,
    pub with_slots: usize,
    enabled: bool,
    entries: usize,
    bodies: usize,
    previous: [usize; 2],
    pending: [Opening; 2],
    count: usize,
}

impl Residency {
    pub(in super::super) fn enable(&mut self, occupied: usize, peak: usize) {
        self.enabled = true;
        self.with_tables = occupied;
        self.with_slots = peak;
    }

    pub(super) fn enabled(&self) -> bool {
        self.enabled
    }

    pub(super) fn open<Pair, Body>(&mut self, side: usize, detached: bool) {
        self.pair_bytes = size_of::<Pair>();
        self.body_bytes = if detached { size_of::<Body>() } else { 0 };
        self.entries += 1;
        self.bodies += 1;
        self.present = self.present.max(self.entries);
        self.active = self.active.max(self.bodies);
        self.pending[self.count] = Opening {
            side,
            bodies: self.bodies * self.body_bytes,
            combined: 0,
        };
        self.count += 1;
    }

    pub(super) fn exhaust(&mut self, returned: Option<(usize, [usize; 4])>) {
        self.ends += 1;
        if let Some((records, bytes)) = returned {
            self.records_returned += records;
            self.bytes_returned += bytes[0];
            self.capacity_returned += bytes[1];
            self.bodies -= 1;
            self.closed = self.closed.max(self.entries - self.bodies);
        }
    }

    pub(super) fn retire(&mut self, live: bool) {
        self.entries -= 1;
        self.bodies -= usize::from(live);
    }

    pub(super) fn observe(&mut self, occupied: usize, capacity: usize) {
        let boxes = self.bodies * self.body_bytes;
        let cursors = self.entries * self.pair_bytes + boxes;
        self.boxed = self.boxed.max(cursors);
        self.with_tables = self.with_tables.max(occupied + cursors);
        // While awaiting a map size only the table and body costs can
        // change. Defer the constant map term, preserving the exact max.
        if let Some(opening) = self.pending[..self.count].last_mut() {
            opening.combined = opening.combined.max(capacity + boxes);
        } else {
            let headers = self.previous.iter().sum::<usize>() * self.pair_bytes;
            self.with_slots = self.with_slots.max(headers + capacity + boxes);
        }
    }

    pub(super) fn sample(&mut self, capacity: [usize; 2]) {
        // Each pivot inserts at most one key per direction and never
        // removes another. Replay the observed growths in insertion order.
        // A retirement only lowers occupancy and can leave tombstones.
        for opening in &self.pending[..self.count] {
            let d = opening.side;
            let old = self.previous[d];
            self.previous[d] = capacity[d];
            let headers = self.previous.iter().sum::<usize>() * self.pair_bytes;
            let moved = if capacity[d] > old {
                old * self.pair_bytes
            } else {
                0
            };
            self.boxed_slots = self.boxed_slots.max(headers + opening.bodies);
            self.boxed_growth = self.boxed_growth.max(headers + opening.bodies + moved);
            self.with_slots = self.with_slots.max(headers + opening.combined);
        }
        self.previous = capacity;
        self.count = 0;
    }
}
