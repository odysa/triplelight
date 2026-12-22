//! A page is a forest of simultaneous interval trees. Each packet stores
//! just three role columns, their run starts, and the common grammar.
mod column;
mod compile;
mod query;
#[cfg(test)]
mod tests;
mod translation;
mod tree;
mod wire;

use crate::contract::{Index, Order, Size, Triple, Work};
use query::{Box3, Tail};
use std::io;
pub use wire::{write_sorted, Report};

const PAGE: usize = 64;
fn invalid() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "invalid separable block image")
}
fn prefix(n: usize) -> u64 {
    if n == 64 {
        u64::MAX
    } else {
        (1u64 << n) - 1
    }
}

#[derive(Clone, Copy, Debug)]
pub enum Policy {
    Points,
    Pairs,
    Greedy,
    Projected(Encoding),
    Leading(Encoding),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Encoding {
    Frame,
    Anchors,
    Optimal,
}

impl Policy {
    fn leading(self) -> bool {
        matches!(self, Self::Leading(_))
    }
    fn encoding(self) -> Encoding {
        match self {
            Self::Projected(k) | Self::Leading(k) => k,
            _ => Encoding::Frame,
        }
    }
}

pub struct Relation {
    data: Vec<u8>,
    rows: usize,
    size: Size,
    stable: bool,
}

impl Index for Relation {
    const NAME: &'static str = "separable";
    const METERED: bool = true;
    fn build(sorted: &[Triple]) -> Self {
        Self::construct(sorted, Policy::Greedy).0
    }
    fn size(&self) -> Size {
        self.size
    }
    fn write(&self, out: &mut dyn io::Write) -> io::Result<()> {
        out.write_all(&self.data)
    }
    fn open(bytes: &[u8]) -> io::Result<Self> {
        Self::audited(bytes).map(|r| r.0)
    }

    fn visit(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        hi: Option<u64>,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        if let Some(bounds) = Box3::bounds(order, prefix, lo, hi) {
            self.emit(order, bounds, w, emit);
        }
    }

    fn count(&self, order: Order, prefix: &[u64], w: &mut Work) -> u64 {
        self.cardinality(Box3::bounds(order, prefix, 0, None).unwrap(), w)
    }

    fn intersect(&self, left: Tail, right: Tail, w: &mut Work, emit: &mut dyn FnMut(u64) -> bool) {
        self.common(left, right, w, Some(emit));
    }

    fn intersect_count(&self, left: Tail, right: Tail, w: &mut Work) -> u64 {
        self.common(left, right, w, None)
    }
}
