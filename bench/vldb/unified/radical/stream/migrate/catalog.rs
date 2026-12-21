//! POS produces maximal owner runs directly in final posting order.
//! A boundary bitmap delays packing the offsets until D is known.
use super::{
    distinct, mismatch, serial::Outline, Bounds, Column, Label, MigrationWork, PostingOrder,
    Triple, Work, Writer,
};
use std::{io, ops::Range};

pub(super) struct Encoded<K = [Column; 2]> {
    pub keys: K,
    pub by_label: Column,
    pub mapping: super::super::super::incidence::Map,
}

/// The immutable position order is independent of where label keys live.
pub(super) trait Keys {
    type Output;
    fn push(&mut self, key: Label) -> io::Result<()>;
    fn finish(self) -> io::Result<Self::Output>;
}

impl Keys for [Writer; 2] {
    type Output = [Column; 2];
    fn push(&mut self, key: Label) -> io::Result<()> {
        for (writer, value) in self.iter_mut().zip(key) {
            writer.push(value);
        }
        Ok(())
    }
    fn finish(self) -> io::Result<Self::Output> {
        Ok(self.map(Writer::finish))
    }
}

pub(super) struct Catalog<K = [Writer; 2]> {
    bounds: Bounds,
    observed: Bounds,
    previous: Option<Label>,
    marks: Vec<u64>,
    slots: PostingOrder,
    keys: K,
    labels: usize,
    expected: Option<usize>,
    posted: usize,
    tokens: usize,
}

impl Catalog {
    pub(super) fn new(bounds: Bounds, tokens: usize) -> Self {
        Self::with_keys(bounds, tokens, bounds.writers(), None)
    }
    pub(super) fn sized(
        bounds: Bounds,
        tokens: usize,
        expected: Option<usize>,
    ) -> io::Result<Self> {
        if expected.is_some_and(|n| n > tokens || (n == 0) != (tokens == 0)) {
            return Err(Self::wrong_count());
        }
        let mut catalog = Self::new(bounds, tokens);
        if let Some(n) = expected {
            for writer in &mut catalog.keys {
                writer.try_reserve_exact(n)?;
            }
            catalog.expected = Some(n);
        }
        Ok(catalog)
    }
}

impl<K: Keys> Catalog<K> {
    pub(super) fn with_keys(
        bounds: Bounds,
        tokens: usize,
        keys: K,
        expected: Option<usize>,
    ) -> Self {
        Self {
            bounds,
            observed: Bounds::default(),
            previous: None,
            marks: vec![0; tokens.div_ceil(64)],
            slots: PostingOrder::new(tokens, false),
            keys,
            labels: 0,
            expected,
            posted: 0,
            tokens,
        }
    }
    fn wrong_count() -> io::Error {
        io::Error::new(io::ErrorKind::InvalidData, "incorrect POS label count")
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
            self.keys.push(key)?;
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
    ) -> io::Result<Encoded<K::Output>> {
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
        Ok(Encoded {
            keys: self.keys.finish()?,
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

pub(super) fn fill<K: Keys>(
    input: impl IntoIterator<Item = io::Result<Triple>>,
    outline: &mut Outline,
    report: &mut MigrationWork,
    catalog: &mut Catalog<K>,
) -> io::Result<()> {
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
    Ok(())
}
