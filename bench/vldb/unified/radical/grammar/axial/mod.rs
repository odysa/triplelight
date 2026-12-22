//! Isolated single-payload axial-run grammar.
mod check;
mod compiler;
mod geometry;
mod group;
mod query;
mod read;
#[cfg(test)]
mod tests;
mod tiles;
mod wire;
mod word;

pub use compiler::{Construction, Policy};

fn invalid() -> std::io::Error {
    std::io::Error::new(std::io::ErrorKind::InvalidData, "invalid axial image")
}

use crate::contract::{Index, Order, Size, Triple, Work};
use geometry::Geometry;
use std::io;
use tiles::Tiles;

pub struct Relation {
    rows: u64,
    geometry: Geometry,
    tiles: Tiles,
}

impl Relation {
    pub fn construct(source: &[Triple], policy: Policy) -> (Self, Construction) {
        assert_eq!(usize::BITS, 64);
        assert!(source.windows(2).all(|w| w[0] <= w[1]));
        let geometry = Geometry::discover(source);
        let mut stats = Construction::default();
        let tiles = Tiles::build(source, &geometry, policy, &mut stats);
        let rows = tiles.totals()[0];
        (
            Self {
                rows,
                geometry,
                tiles,
            },
            stats,
        )
    }
    pub fn describe(&self) {
        let [rows, pages, fences] = self.tiles.totals();
        let sparse = u8::from(matches!(self.geometry, Geometry::Sparse(_)));
        println!(
            "geometry rows={rows} tiles={} pages={pages} fences={fences} sparse={sparse} bases={} body={}",
            self.geometry.count(),
            self.geometry.payload(),
            self.tiles.body.len()
        );
    }
}

impl Index for Relation {
    const NAME: &'static str = "axial";
    const METERED: bool = true;
    fn build(source: &[Triple]) -> Self {
        Self::construct(source, Policy::Universal).0
    }
    fn size(&self) -> Size {
        self.footprint()
    }
    fn write(&self, out: &mut dyn io::Write) -> io::Result<()> {
        self.encode(out)
    }
    fn open(bytes: &[u8]) -> io::Result<Self> {
        Self::decode(bytes)
    }
    fn visit(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        hi: Option<u64>,
        work: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        self.request(order, prefix, lo, hi, work, Some(emit));
    }
    fn count(&self, order: Order, prefix: &[u64], work: &mut Work) -> u64 {
        self.request(order, prefix, 0, None, work, None)
    }
}
