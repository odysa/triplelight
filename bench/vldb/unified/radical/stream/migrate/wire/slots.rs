//! An independent native builder for the all-point layout. The
//! subject feed determines only sorted ranks, bucket sizes and
//! extrema. Label postings supply the authoritative incidence.
mod budget;
mod subjects;
use super::super::{distinct, Bounds};
use super::{
    catalog::Keys, exceeded, labels, mismatch, Bounded, Output, Triple, WireWork, SECTION,
};
use crate::contract::Work;
use crate::radical::{
    packed::{Body, Writer},
    stair::PointSections,
    PredicateMode,
};
use std::{
    fs::File,
    io::{self, BufWriter, Seek, SeekFrom, Write},
};
use subjects::Subjects;

#[derive(Debug, Clone, Copy)]
pub struct PointPlan {
    limits: [usize; 3],
}
impl PointPlan {
    /// Both inputs supply canonical [S,P,O] fields in their respective
    /// sorted orders. The caller must provide a fresh non-append file.
    pub fn migrate(
        self,
        spo: impl IntoIterator<Item = io::Result<Triple>>,
        pos: impl IntoIterator<Item = io::Result<Triple>>,
        file: &mut File,
        available: [u64; 2],
    ) -> io::Result<WireWork> {
        let [vectors, bytes] = self.required();
        if vectors > available[0] || bytes > available[1] {
            return Err(exceeded("insufficient point migration allowance"));
        }
        if file.metadata()?.len() != 0 {
            return Err(io::Error::new(
                io::ErrorKind::AlreadyExists,
                "nonempty output",
            ));
        }
        file.rewind()?;
        self.write(spo, pos, &mut Bounded::new(file, bytes))
    }
    fn write(
        self,
        spo: impl IntoIterator<Item = io::Result<Triple>>,
        pos: impl IntoIterator<Item = io::Result<Triple>>,
        file: &mut impl Output,
    ) -> io::Result<WireWork> {
        let mut receipt = WireWork::default();
        let (mut subjects, bounds, row_marks) =
            Subjects::scan(spo, self.limits, &mut receipt.build)?;
        let n = receipt.build.counts.tokens;
        let mut slots = Writer::new(0, n.saturating_sub(1) as u64);
        slots.try_reserve_exact(n)?;
        let mut marks = vec![0u64; n.div_ceil(64)];
        let mut labels = labels::Stream::new(file, bounds, self.limits[2], PredicateMode::Guarded);
        let mut prior = None;
        let (mut i, mut d) = (0, 0);
        let mut work = Work::default();
        let mut observed = Bounds::default();
        let (source, distinct) = distinct(pos, [1, 2, 0], |[p, o, s]| {
            if i >= n {
                return Err(mismatch());
            }
            if prior != Some([p, o]) {
                if !bounds.contains([p, o]) {
                    return Err(mismatch());
                }
                observed.add([p, o]);
                labels.push([p, o])?;
                prior = Some([p, o]);
                marks[i / 64] |= 1 << (i % 64);
                d += 1;
            }
            slots.push(subjects.claim(s, &mut work)?);
            i += 1;
            Ok(())
        })?;
        if distinct as usize != n || bounds != observed {
            return Err(mismatch());
        }
        let keys = labels.finish()?;
        let ids = subjects.finish()?;
        receipt.predicate_mode = keys.mode();
        receipt.build.pos_source = source;
        receipt.build.lookup_bytes = work.read_bytes;
        receipt.build.label_mask_bytes = marks.len() * 8;
        receipt.build.counts.labels = d;
        receipt.build.counts.predicates = keys.predicates();
        let frame = PointSections::new(slots.finish(), [ids.len(), d], [row_marks, marks])?;
        let mut prefix = Body::default();
        prefix.payload([&ids]);
        let size = prefix.size();
        let start = keys.relocate(file, 16 + size.framing + size.payload, &mut receipt)?;
        {
            let mut out = BufWriter::with_capacity(SECTION, &mut *file);
            frame.begin(&mut out, keys.mode())?;
            prefix.write(&mut out)?;
            keys.write_front(&mut out)?;
            out.flush()?;
        }
        if file.stream_position()? != start {
            return Err(mismatch());
        }
        file.seek(SeekFrom::Start(start + receipt.moved))?;
        keys.opposite(file, start, &mut receipt)?;
        file.seek(SeekFrom::End(0))?;
        {
            let mut out = BufWriter::with_capacity(SECTION, &mut *file);
            frame.finish(&mut out)?;
            out.flush()?;
        }
        receipt.bytes = file.length()?;
        if receipt.bytes > self.required()[1] {
            return Err(mismatch());
        }
        Ok(receipt)
    }
}

#[cfg(test)]
mod tests;
