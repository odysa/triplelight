//! Build the ordinary reverse image without ever owning its packed
//! label pair or reversed-label permutation. The output is private
//! scratch until both construction and independent validation succeed.
mod budget;
mod labels;
mod merge;
mod output;
mod slots;
pub use slots::PointPlan;
mod words;
pub use budget::WirePlan;

use super::{catalog, mismatch, serial, Bounds, Label, MigrationWork, Relation, Triple};
use crate::radical::{packed::Body, write_header, Column, Spans};
use output::{Bounded, Output};
use std::fs::File;
use std::io::{self, BufWriter, Seek, SeekFrom, Write};

const SECTION: usize = 1 << 20;

fn exceeded(detail: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::Unsupported, detail)
}

#[derive(Debug, Default)]
pub struct WireWork {
    pub build: MigrationWork,
    pub predicate_mode: crate::radical::PredicateMode,
    /// Bytes in the completed file, excluding the extra temporary writes.
    pub bytes: u64,
    /// O payload bytes written once provisionally, then read and moved.
    pub moved: u64,
    /// O payload bytes read separately in the reverse merge.
    pub object_reads: u64,
    pub refills: u64,
}

impl Relation {
    /// Both inputs contain [S,P,O] rows in SPO and POS order respectively.
    /// The file must be a fresh, non-appending, seekable read/write file.
    /// Resource rejection precedes input. Later failure may leave partial bytes.
    pub fn migrate_wire(
        spo: impl IntoIterator<Item = io::Result<Triple>>,
        pos: impl IntoIterator<Item = io::Result<Triple>>,
        file: &mut File,
        plan: WirePlan,
        available: [u64; 2],
    ) -> io::Result<WireWork> {
        let [vectors, disk] = plan.required();
        if vectors > available[0] || disk > available[1] {
            return Err(exceeded("insufficient native migration budget"));
        }
        if file.metadata()?.len() != 0 {
            return Err(io::Error::new(
                io::ErrorKind::AlreadyExists,
                "nonempty output",
            ));
        }
        file.rewind()?;
        let work = if plan.measured() || plan.mode() != crate::radical::PredicateMode::Flat {
            construct(spo, pos, &mut Bounded::new(file, disk), plan)?
        } else {
            construct(spo, pos, file, plan)?
        };
        if work.bytes > disk {
            return Err(mismatch());
        }
        Ok(work)
    }
}

fn construct(
    spo: impl IntoIterator<Item = io::Result<Triple>>,
    pos: impl IntoIterator<Item = io::Result<Triple>>,
    file: &mut impl Output,
    plan: WirePlan,
) -> io::Result<WireWork> {
    let mut work = WireWork::default();
    let (cap, predicates) = plan.degrees();
    let (mut outline, bounds) =
        serial::outline(plan.guard(spo), cap, &mut work.build, &mut serial::Counts)?;
    let expected = plan.check_outline(&work.build, bounds)?;
    let keys = labels::Stream::new(file, bounds, predicates, plan.mode());
    let mut catalog = catalog::Catalog::with_keys(bounds, work.build.counts.tokens, keys, expected);
    catalog::fill(pos, &mut outline, &mut work.build, &mut catalog)?;
    let columns = outline.finish();
    let encoded = catalog.finish(&mut work.build.counts, &mut work.build.label_mask_bytes)?;
    work.build.counts.predicates = encoded.keys.predicates();
    plan.check_postings(&work.build)?;
    publish(file, columns, encoded, &mut work)?;
    Ok(work)
}

fn publish(
    file: &mut impl Output,
    (subjects, ranges, by_subject): (Column, Spans, Column),
    encoded: catalog::Encoded<labels::Labels>,
    work: &mut WireWork,
) -> io::Result<()> {
    let catalog::Encoded {
        keys,
        by_label,
        mapping,
    } = encoded;
    let mut prefix = Body::default();
    prefix.payload([&subjects]);
    ranges.payload(&mut prefix);
    let size = prefix.size();
    work.predicate_mode = keys.mode();
    let start = keys.relocate(file, 16 + size.framing + size.payload, work)?;
    {
        let mut out = BufWriter::with_capacity(SECTION, &mut *file);
        write_header(
            &mut out,
            work.build.counts.distinct,
            &ranges,
            &Spans::build(&[], &[]),
            Default::default(),
            mapping.routing(),
            work.predicate_mode,
        )?;
        prefix.write(&mut out)?;
        keys.write_front(&mut out)?;
        out.flush()?;
    }
    if file.stream_position()? != start {
        return Err(mismatch());
    }
    file.seek(SeekFrom::Start(start + work.moved))?;
    {
        let mut middle = Body::default();
        middle.payload([&by_label]);
        mapping.payload(&mut middle);
        ranges.links(&mut middle);
        let mut out = BufWriter::with_capacity(SECTION, &mut *file);
        middle.write(&mut out)?;
        out.flush()?;
    }
    keys.opposite(file, start, work)?;
    let mut tail = Body::default();
    mapping.lookup(&mut tail, &by_subject);
    let mut out = BufWriter::with_capacity(SECTION, &mut *file);
    tail.write(&mut out)?;
    out.flush()?;
    work.bytes = out.get_ref().length()?;
    Ok(())
}

#[cfg(test)]
mod tests;
