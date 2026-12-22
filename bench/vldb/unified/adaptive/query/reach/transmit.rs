//! Evaluate both Boolean products in the physical event order. A run
//! keeps one input mask and accumulates arrivals for the opposite side.
mod table;
#[cfg(test)]
mod tests;
use super::{insert, Frontier, Part, Relation};
use crate::{
    adaptive::{
        matrix::Matrix,
        packed::{Axis, Endpoints, Receiver},
    },
    contract::Work,
};
use std::io;
use table::Table;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(crate) enum Delivery {
    Events,
    Segments,
    Compact,
    Funded,
}

#[derive(Default)]
pub(crate) struct Totals {
    pub(crate) event_parts: u64,
    pub(crate) selected: u64,
    pub(crate) ignored: u64,
    pub(crate) ordinary: u64,
    pub(crate) contacts: u64,
    pub(crate) emitted: u64,
    pub(crate) probes: u64,
    pub(crate) groups: [u64; 2],
    pub(crate) tables: u64,
    pub(crate) cached: u64,
    pub(crate) hits: u64,
    pub(crate) reads: u64,
    pub(crate) writes: u64,
    pub(crate) peak: usize,
}

#[derive(Default)]
struct Run {
    id: Option<u64>,
    active: u64,
    arrivals: u64,
}

struct Product<'a> {
    plan: Delivery,
    active: [u64; 2],
    front: &'a [Frontier; 2],
    out: &'a mut [Frontier; 2],
    bill: &'a mut Totals,
    runs: [Run; 2],
    major: usize,
    table: Table,
}

impl Product<'_> {
    fn flush(&mut self, side: usize, w: &mut Work) {
        let run = std::mem::take(&mut self.runs[side]);
        if run.arrivals != 0 {
            self.bill.emitted += 1;
            w.read_bytes += 16;
            insert(&mut self.out[1 - side], run.id.unwrap(), run.arrivals, w);
        }
    }

    fn begin(&mut self, side: usize, id: u64, code: u64, w: &mut Work) {
        if self.plan != Delivery::Events && self.runs[side].id == Some(id) {
            return;
        }
        self.flush(side, w);
        let carrier = side != self.major;
        self.bill.groups[usize::from(carrier)] += 1;
        let lookup = || self.front[side].get(&id).copied().unwrap_or(0);
        let mask = if carrier {
            self.table.fetch(code, lookup, self.bill, w)
        } else {
            self.bill.probes += 1;
            w.read_bytes += 16;
            lookup()
        };
        self.runs[side].id = Some(id);
        self.runs[side].active = mask;
    }
}

impl Receiver for Product<'_> {
    fn start(&mut self, major: usize, bounds: Option<(usize, usize)>, w: &mut Work) {
        self.major = major;
        self.table = Table::prepare(self.plan, bounds, self.active[1 - major], self.bill, w);
    }

    fn visit(&mut self, owner: u64, code: u64, carrier: u64, w: &mut Work) {
        self.begin(self.major, owner, 0, w);
        self.begin(1 - self.major, carrier, code, w);
        // Each active mask belongs to the opposite endpoint's result.
        for side in 0..2 {
            let mask = self.runs[side].active;
            self.bill.contacts += u64::from(mask != 0);
            self.runs[1 - side].arrivals |= mask;
        }
        self.bill.selected += 1;
        w.decoded += 1;
    }

    fn finish(&mut self, w: &mut Work) {
        self.flush(0, w);
        self.flush(1, w);
    }
}

pub(crate) struct Exchange<'a> {
    pub(crate) predicate: u64,
    pub(crate) front: &'a [Frontier; 2],
    pub(crate) active: [u64; 2],
    pub(crate) out: &'a mut [Frontier; 2],
    pub(crate) plan: Delivery,
}

impl Relation {
    /// The caller owns the output maps and discards them on any error.
    /// All skipped fragments pass the same format checks as selected ones.
    pub(crate) fn transmit(
        image: &[u8],
        request: Exchange<'_>,
        w: &mut Work,
        bill: &mut Totals,
    ) -> io::Result<()> {
        let Exchange {
            predicate,
            front,
            active,
            out,
            plan,
        } = request;
        let mut product = Product {
            plan,
            active,
            front,
            out,
            bill,
            runs: Default::default(),
            major: 0,
            table: Table::default(),
        };
        super::super::read_parts(image, w, |src, p, n, w| {
            let selected = p == predicate;
            let receiver = selected.then_some(&mut product);
            let Some(axes) = Endpoints::messages(src, n, receiver, w, |src, major, labels, w| {
                Matrix::boundaries(src, n, major, labels, w)
            })?
            else {
                product.bill.event_parts += 1;
                if !selected {
                    product.bill.ignored += n as u64;
                }
                return Ok(());
            };
            let grid = Matrix::open(src, axes.both().each_ref().map(Axis::len), n, None)?;
            if selected {
                let before = w.decoded;
                let part = Part {
                    predicate: p,
                    count: n,
                    axes,
                    grid,
                };
                for side in 0..2 {
                    part.advance(side, &product.front[side], &mut product.out[side], w);
                }
                product.bill.ordinary += w.decoded - before;
            }
            Ok(())
        })
    }
}
