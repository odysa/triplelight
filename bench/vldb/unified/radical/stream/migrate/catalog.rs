//! POS produces maximal owner runs directly in final posting order.
//! A boundary bitmap delays packing the offsets until D is known.
use super::{
    distinct, mismatch, serial::Outline, Bounds, Column, Label, MigrationWork, PostingOrder,
    Triple, Work, Writer,
};
use std::{io, ops::Range};

pub(super) struct Encoded {
    pub p: Column,
    pub o: Column,
    pub by_label: Column,
    pub mapping: super::super::super::incidence::Map,
}

pub(super) struct Catalog {
    bounds: Bounds,
    observed: Bounds,
    previous: Option<Label>,
    marks: Vec<u64>,
    slots: PostingOrder,
    p: Writer,
    o: Writer,
    labels: usize,
    expected: Option<usize>,
    posted: usize,
    tokens: usize,
}

impl Catalog {
    pub(super) fn new(bounds: Bounds, tokens: usize) -> Self {
        let [p, o] = bounds.writers();
        Self {
            bounds,
            observed: Bounds::default(),
            previous: None,
            marks: vec![0; tokens.div_ceil(64)],
            slots: PostingOrder::new(tokens, false),
            p,
            o,
            labels: 0,
            expected: None,
            posted: 0,
            tokens,
        }
    }
    fn wrong_count() -> io::Error {
        io::Error::new(io::ErrorKind::InvalidData, "incorrect POS label count")
    }
    fn sized(bounds: Bounds, tokens: usize, expected: Option<usize>) -> io::Result<Self> {
        if expected.is_some_and(|n| n > tokens || (n == 0) != (tokens == 0)) {
            return Err(Self::wrong_count());
        }
        let mut catalog = Self::new(bounds, tokens);
        if let Some(n) = expected {
            catalog.p.try_reserve_exact(n)?;
            catalog.o.try_reserve_exact(n)?;
            catalog.expected = Some(n);
        }
        Ok(catalog)
    }
    pub(super) fn emit(&mut self, key: Label, slot: usize) -> io::Result<()> {
        if self.posted >= self.tokens {
            return Err(mismatch());
        }
        if self.previous != Some(key) {
            // Multiple runs of the final label are legal. Only a new
            // key could grow the writers beyond their reservations.
            if self.expected == Some(self.labels) {
                return Err(Self::wrong_count());
            }
            if !self.bounds.contains(key) {
                return Err(mismatch());
            }
            self.observed.add(key);
            self.previous = Some(key);
            self.p.push(key[0]);
            self.o.push(key[1]);
            self.marks[self.posted / 64] |= 1 << (self.posted % 64);
            self.labels += 1;
        }
        self.slots.push(slot);
        self.posted += 1;
        Ok(())
    }
    pub fn finish(
        self,
        counts: &mut super::BuildWork,
        label_mask_bytes: &mut usize,
    ) -> io::Result<Encoded> {
        if self.observed != self.bounds || self.tokens != self.posted {
            return Err(mismatch());
        }
        if self.expected.is_some_and(|n| self.labels != n) {
            return Err(Self::wrong_count());
        }
        counts.labels = self.labels;
        *label_mask_bytes = self.marks.len() * 8;
        let by_label = offsets(self.marks, self.tokens, self.labels);
        let mapping = self.slots.finish()?;
        let (p, o) = (self.p.finish(), self.o.finish());
        Ok(Encoded {
            p,
            o,
            by_label,
            mapping,
        })
    }
}

fn offsets(marks: Vec<u64>, tokens: usize, labels: usize) -> Column {
    let last = (tokens - labels) as u64;
    let mut writer = Writer::new(0, last);
    writer.reserve(labels + 1);
    let mut seen = 0;
    for (i, mut word) in marks.into_iter().enumerate() {
        while word != 0 {
            let first = 64 * i + word.trailing_zeros() as usize;
            word &= word - 1;
            writer.push((first - seen) as u64);
            seen += 1;
        }
    }
    assert_eq!(seen, labels);
    writer.push(last);
    writer.finish()
}

pub(super) fn fill(
    input: impl IntoIterator<Item = io::Result<Triple>>,
    outline: &mut Outline,
    bounds: Bounds,
    report: &mut MigrationWork,
    expected: Option<usize>,
) -> io::Result<Catalog> {
    let mut catalog = Catalog::sized(bounds, report.counts.tokens, expected)?;
    let mut pending: Option<(Label, Range<usize>, bool)> = None;
    let mut work = Work::default();
    let (source, n) = distinct(input, [1, 2, 0], |[p, o, s]| {
        let (rank, giant) = outline.rank(s, &mut work)?;
        let key = [p, o];
        if let Some((label, mut run, cut)) = pending.take() {
            if label == key && rank == run.end && !cut && !giant {
                run.end += 1;
                pending = Some((key, run, false));
                return Ok(());
            }
            catalog.emit(label, outline.slot(run, &mut work)?)?;
        }
        pending = Some((key, rank..rank + 1, giant));
        Ok(())
    })?;
    if let Some((label, run, _)) = pending {
        catalog.emit(label, outline.slot(run, &mut work)?)?;
    }
    if u64::from(n) != report.counts.distinct {
        return Err(mismatch());
    }
    report.pos_source = source;
    report.lookup_bytes = work.read_bytes;
    Ok(catalog)
}
