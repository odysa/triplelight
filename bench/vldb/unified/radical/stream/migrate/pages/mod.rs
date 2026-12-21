//! Expiration positions are sufficient to generate sequential posting
//! order. Equal labels need no final head ID, only their stable time order.
mod runs;
mod translate;
mod wire;
use super::{
    catalog::Catalog,
    record::{self, Extent},
    serial, BuildWork, Label, MigrationWork, Relation, Triple,
};
use std::{fs::File, io};

const RUN: usize = 1 << 19;
type Row = (Label, u32);

fn invalid() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "invalid expiration page stream")
}

#[derive(Debug, Default)]
pub struct PageWork {
    pub counts: BuildWork,
    pub sections: usize,
    pub mixed: usize,
    pub blocks: usize,
    pub indirect: usize,
    pub shifts: usize,
    pub pages: usize,
    pub windows: usize,
    pub decoded: usize,
    pub refills: usize,
    pub label_mask_bytes: usize,
    #[cfg(feature = "footprint")]
    pub lookups: [super::super::traffic::Counts; 2],
}

impl Relation {
    /// Consume sorted SPO in one pass. The scratch file must be empty and
    /// private to the caller. It can contain partial runs after an error.
    pub fn paged(
        spo: impl IntoIterator<Item = io::Result<Triple>>,
        scratch: &mut File,
        cap: usize,
    ) -> io::Result<(Self, PageWork)> {
        Self::paged_runs(spo, scratch, cap, RUN)
    }

    fn paged_runs(
        spo: impl IntoIterator<Item = io::Result<Triple>>,
        scratch: &mut File,
        cap: usize,
        limit: usize,
    ) -> io::Result<(Self, PageWork)> {
        let mut record = record::Delivery::new(runs::Accumulator::new(scratch, limit)?);
        let mut report = MigrationWork::default();
        let (outline, bounds) = serial::outline(spo, cap, &mut report, &mut record)?;
        let columns = outline.finish();
        let (buffer, heads) = record.finish();
        let mut work = PageWork {
            counts: report.counts,
            ..PageWork::default()
        };
        let runs = buffer.finish(&mut work)?;
        let mut slots = translate::Translation::new(heads, work.counts.tokens, &mut work).observe();
        let mut catalog = Catalog::new(bounds, work.counts.tokens);
        runs.merge(&mut work, |label, expiry| {
            catalog.emit(label, slots.slot(expiry))
        })?;
        slots.finish(&mut work);
        let encoded = catalog.finish(&mut work.counts, &mut work.label_mask_bytes)?;
        let db = Self::compose(columns, encoded, &mut work.counts);
        Ok((db, work))
    }
}

#[cfg(test)]
mod tests;
