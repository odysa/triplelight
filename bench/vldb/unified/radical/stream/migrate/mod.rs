//! A native POS scan orders the terminal slots of every owner interval.
//! SPO supplies only the subject domain, head sizes and label extrema.
//! All emitted incidences come from the authoritative POS stream.
mod catalog;
mod domain;
mod serial;

use super::super::{
    incidence::PostingOrder,
    packed::{Column, Writer},
    Spans,
};
use super::{BuildWork, Relation};
use crate::contract::{Triple, Work};
use std::io;

type Label = [u64; 2];

fn mismatch() -> io::Error {
    io::Error::new(
        io::ErrorKind::InvalidData,
        "incompatible migration geometry",
    )
}

/// Verify order before delivery. Ordinals are u32 in the temporary
/// tables. IDs retain all 64 bits, including both endpoints.
fn distinct(
    input: impl IntoIterator<Item = io::Result<Triple>>,
    order: [usize; 3],
    mut accept: impl FnMut(Triple) -> io::Result<()>,
) -> io::Result<(u64, u32)> {
    let mut previous = None;
    let mut source = 0u64;
    let mut count = 0u32;
    for row in input {
        let row = row?;
        let key = order.map(|i| row[i]);
        if previous.is_some_and(|prior| key < prior) {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "decreasing migration key",
            ));
        }
        source = source.checked_add(1).ok_or_else(mismatch)?;
        if previous != Some(key) {
            count = count.checked_add(1).ok_or_else(|| {
                io::Error::new(
                    io::ErrorKind::Unsupported,
                    "migration requires at most 2^32-1 distinct triples",
                )
            })?;
            accept(key)?;
            previous = Some(key);
        }
    }
    Ok((source, count))
}

#[derive(Clone, Copy, PartialEq, Eq)]
struct Bounds {
    low: Label,
    high: Label,
}

impl Default for Bounds {
    fn default() -> Self {
        Self {
            low: [u64::MAX; 2],
            high: [0; 2],
        }
    }
}
impl Bounds {
    fn add(&mut self, key: Label) {
        for (i, x) in key.into_iter().enumerate() {
            self.low[i] = self.low[i].min(x);
            self.high[i] = self.high[i].max(x);
        }
    }
    fn contains(self, key: Label) -> bool {
        (0..2).all(|i| self.low[i] <= key[i] && key[i] <= self.high[i])
    }
    fn writers(self) -> [Writer; 2] {
        std::array::from_fn(|i| Writer::new(self.low[i].min(self.high[i]), self.high[i]))
    }
}

#[derive(Debug, Default)]
pub struct MigrationWork {
    pub counts: BuildWork,
    pub pos_source: u64,
    pub rank_bytes: usize,
    pub lookup_bytes: u64,
    pub label_mask_bytes: usize,
    pub largest_star: u32,
    pub largest_bucket: usize,
}

impl Relation {
    /// Convert an existing pair of same-snapshot ordered scans, both
    /// canonical [S,P,O] triples, without a sort of token records. POS
    /// is authoritative. Agreement of the shape is weaker than graph
    /// equality. A giant star is isolated as in the raw SPO builder.
    pub fn migrate(
        spo: impl IntoIterator<Item = io::Result<Triple>>,
        pos: impl IntoIterator<Item = io::Result<Triple>>,
        cap: usize,
    ) -> io::Result<(Self, MigrationWork)> {
        if cap == 0 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "zero star limit",
            ));
        }
        let mut report = MigrationWork::default();
        let (mut outline, bounds) = serial::outline(spo, cap, &mut report)?;
        let catalog = catalog::fill(pos, &mut outline, bounds, &mut report)?;
        let (subjects, ranges, by_subject) = outline.finish();
        let catalog::Encoded {
            p,
            o,
            by_label,
            mapping,
        } = catalog.finish(&mut report)?;
        let (reversed, predicates) = super::opposite(&p, &o);
        report.counts.predicates = predicates;
        let db = Self {
            total: report.counts.distinct,
            layout: Default::default(),
            subjects,
            ranges,
            by_subject,
            receivers: Spans::build(&[], &[]),
            p,
            o,
            reversed,
            by_label,
            mapping,
        };
        Ok((db, report))
    }
}
