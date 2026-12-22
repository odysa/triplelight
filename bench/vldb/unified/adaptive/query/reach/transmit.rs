//! Evaluate both Boolean products in the physical event order. A run
//! keeps one input mask and accumulates arrivals for the opposite side.
mod table;
#[cfg(test)]
mod tests;
use super::{insert, Frontier, Part, Relation};
use crate::{
    adaptive::{
        matrix::{FactorCost, Matrix, Partition},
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
    Classes,
    Lanes,
    Cover,
}

impl Delivery {
    fn partition(self) -> Option<Partition> {
        match self {
            Self::Classes => Some(Partition::Classes),
            Self::Lanes => Some(Partition::Lanes),
            Self::Cover => Some(Partition::Cover),
            _ => None,
        }
    }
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
    pub(crate) matrix: FactorCost,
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
    /// Gather local frontier labels once per distinct endpoint.
    /// Matrix output belongs to the source direction on the opposite axis.
    fn project(&mut self, part: &Part, mode: Partition, w: &mut Work) -> bool {
        let Matrix::Positions(grid) = &part.grid else {
            return false;
        };
        let ids = part
            .axes
            .both()
            .each_ref()
            .map(|a| a.sweep(w).collect::<Vec<_>>());
        let input: [Vec<u64>; 2] = std::array::from_fn(|side| {
            ids[side]
                .iter()
                .map(|x| self.front[side].get(x).copied().unwrap_or(0))
                .collect()
        });
        let held = 8 * ids.iter().chain(&input).map(Vec::capacity).sum::<usize>();
        let ranks = (ids[0].len() + ids[1].len()) as u64;
        w.buffered += 2 * ranks;
        // One map probe and one output vector read per rank.
        w.read_bytes += 24 * ranks;
        let cost = &mut self.bill.matrix;
        let masks = grid.project(input.each_ref().map(Vec::as_slice), mode, held, cost, w);
        for (target, row) in masks.into_iter().enumerate() {
            for (&id, arrival) in ids[target].iter().zip(row) {
                if arrival != 0 {
                    cost.updates += 1;
                    w.read_bytes += 16;
                    insert(&mut self.out[1 - target], id, arrival, w);
                }
            }
        }
        true
    }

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
        let partition = plan.partition();
        let mut product = Product {
            plan: if partition.is_some() {
                Delivery::Funded
            } else {
                plan
            },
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
                if partition.is_some_and(|mode| product.project(&part, mode, w)) {
                    return Ok(());
                }
                for side in 0..2 {
                    part.advance(side, &product.front[side], &mut product.out[side], w);
                }
                product.bill.ordinary += w.decoded - before;
            }
            Ok(())
        })
    }
}
