//! Pack the same reverse-oriented image from one sorted input pass.
//! Only local slots, not triples, accompany labels through the global sort.
mod boundary;
mod migrate;
pub use migrate::{MigrationWork, PageWork, PointPlan, WirePlan, WireWork};
mod spool;
#[cfg(feature = "footprint")]
pub mod traffic;
use super::{
    grammar, incidence,
    packed::{Column, Writer},
    Relation, Shape,
};
use crate::contract::{Triple, Work};
use boundary::Registry;
use spool::Spool;
use std::cmp::Reverse;
use std::collections::BinaryHeap;
use std::fs::File;
use std::io;

#[derive(Default, Debug)]
pub struct BuildWork {
    pub source: u64,
    pub distinct: u64,
    pub subjects: usize,
    pub batches: usize,
    pub giant_stars: usize,
    pub tokens: usize,
    pub extensions: usize,
    pub patched_slots: usize,
    pub heads: usize,
    pub labels: usize,
    pub predicates: usize,
    pub sorted_runs: usize,
    pub spill_bytes: u64,
    #[cfg(feature = "footprint")]
    pub replay: [traffic::Counts; 2],
}

struct Batches<'a> {
    registry: Registry,
    subjects: Vec<u64>,
    active: Vec<([u64; 2], usize)>,
    lo: [u64; 2],
    hi: [u64; 2],
    spool: Spool<'a>,
    report: BuildWork,
    stitch: bool,
}

impl Batches<'_> {
    fn token(&mut self, label: [u64; 2]) -> io::Result<usize> {
        let slot = self.report.tokens;
        for (i, &x) in label.iter().enumerate() {
            self.lo[i] = self.lo[i].min(x);
            self.hi[i] = self.hi[i].max(x);
        }
        self.spool.put([label[0], label[1], slot as u64])?;
        self.report.tokens += 1;
        Ok(slot)
    }
    fn commit(&mut self, block: &mut Vec<Triple>) -> io::Result<()> {
        if block.is_empty() {
            return Ok(());
        }
        let (subjects, rules) = grammar::factorize(block, Shape::Runs);
        let offset = self.subjects.len();
        self.report.batches += 1;
        self.subjects.extend_from_slice(&subjects);
        let previous = std::mem::take(&mut self.active);
        for (span, labels) in rules {
            let first = self.report.tokens;
            let end = offset + span.end;
            for key in labels {
                let found = if span.start == 0 {
                    previous.binary_search_by_key(&key, |v| v.0).ok()
                } else {
                    None
                };
                let slot = if let Some(i) = found {
                    let old = previous[i].1;
                    self.registry.extend(old, end);
                    self.report.extensions += 1;
                    old
                } else {
                    self.token(key)?
                };
                if self.stitch && span.end == subjects.len() {
                    self.active.push((key, slot));
                }
            }
            if self.report.tokens != first {
                self.registry.head(offset + span.start..end, first);
            }
        }
        self.active.sort_unstable();
        block.clear();
        Ok(())
    }

    /// A subject exceeding the normal block cap is streamed into a
    /// standalone singleton. Neither neighbor shares across that cut.
    fn giant(&mut self, subject: u64, star: &mut Vec<Triple>) -> io::Result<()> {
        self.active.clear();
        self.report.giant_stars += 1;
        let id = self.subjects.len();
        self.subjects.push(subject);
        self.registry.head(id..id + 1, self.report.tokens);
        for [_, p, o] in star.drain(..) {
            self.token([p, o])?;
        }
        Ok(())
    }

    fn consume(
        &mut self,
        input: impl IntoIterator<Item = io::Result<Triple>>,
        cap: usize,
    ) -> io::Result<()> {
        let mut block = Vec::with_capacity(cap);
        let mut star = Vec::with_capacity(cap);
        let mut prior = None;
        let mut giant = false;
        for entry in input {
            let row = entry?;
            self.report.source += 1;
            if let Some(last) = prior {
                if row < last {
                    return Err(io::Error::new(
                        io::ErrorKind::InvalidData,
                        "SPO source is not ordered",
                    ));
                }
                if row == last {
                    continue;
                }
                if row[0] != last[0] {
                    if block.len() + star.len() > cap {
                        self.commit(&mut block)?;
                    }
                    block.append(&mut star);
                    giant = false;
                }
            }
            self.report.distinct += 1;
            if star.len() == cap {
                self.commit(&mut block)?;
                self.giant(row[0], &mut star)?;
                giant = true;
            }
            if giant {
                self.token([row[1], row[2]])?;
            } else {
                star.push(row);
            }
            prior = Some(row);
        }
        if block.len() + star.len() > cap {
            self.commit(&mut block)?;
        }
        block.append(&mut star);
        self.commit(&mut block)
    }
}

/// The label catalog is already a set of increasing object streams,
/// one per predicate. Only their heads participate in the merge.
fn opposite(p: &Column, o: &Column) -> (Column, usize) {
    let n = p.len();
    let mut w = Work::default();
    let mut heap = BinaryHeap::new();
    let mut i = 0;
    while i < n {
        let predicate = p.get(i, &mut w);
        let mut end = i + 1;
        while end < n && p.get(end, &mut w) == predicate {
            end += 1;
        }
        heap.push(Reverse((o.get(i, &mut w), predicate, i, end)));
        i = end;
    }
    let predicates = heap.len();
    let mut output = Writer::new(0, n.saturating_sub(1) as u64);
    output.reserve(n);
    while let Some(Reverse((_, predicate, i, end))) = heap.pop() {
        output.push(i as u64);
        if i + 1 < end {
            heap.push(Reverse((o.get(i + 1, &mut w), predicate, i + 1, end)));
        }
    }
    (output.finish(), predicates)
}

impl Relation {
    /// Consume sorted SPO, spilling only sorted label runs to an empty
    /// caller-owned file. The packed output and metadata remain resident.
    pub fn streamed(
        input: impl IntoIterator<Item = io::Result<Triple>>,
        scratch: &mut File,
        cap: usize,
        stitch: bool,
    ) -> io::Result<(Self, BuildWork)> {
        Self::merge_runs(input, scratch, cap, stitch, false)
    }

    /// The same provisional slots and boundary corrections, with
    /// column-at-a-time assembly of two block-local permutations.
    pub fn streamed_grid(
        input: impl IntoIterator<Item = io::Result<Triple>>,
        scratch: &mut File,
        cap: usize,
        stitch: bool,
    ) -> io::Result<(Self, BuildWork)> {
        Self::merge_runs(input, scratch, cap, stitch, true)
    }
    fn merge_runs(
        input: impl IntoIterator<Item = io::Result<Triple>>,
        scratch: &mut File,
        cap: usize,
        stitch: bool,
        grid: bool,
    ) -> io::Result<(Self, BuildWork)> {
        let mut batches = Batches {
            registry: Registry::default(),
            subjects: Vec::new(),
            active: Vec::new(),
            lo: [u64::MAX; 2],
            hi: [0; 2],
            spool: Spool::new(scratch, cap)?,
            report: BuildWork::default(),
            stitch,
        };
        batches.consume(input, cap)?;
        let Batches {
            subjects,
            registry,
            spool,
            mut report,
            mut lo,
            hi,
            ..
        } = batches;
        report.subjects = subjects.len();
        let encoded = Column::increasing(&subjects);
        drop(subjects);
        let boundary::Finished {
            ranges,
            offsets: by_subject,
            positions,
        } = registry.finish(report.tokens);
        report.heads = by_subject.len() - 1;
        report.patched_slots = positions.len();
        if report.tokens == 0 {
            lo = [0; 2];
        }
        let mut p = Writer::new(lo[0], hi[0]);
        let mut o = Writer::new(lo[1], hi[1]);
        let mut slots = incidence::PostingOrder::new(report.tokens, grid);
        let mut offsets = Vec::new();
        let mut last = None;
        let mut posted = 0;
        let (runs, bytes) = spool.merge(|[a, b, i]| {
            if last != Some((a, b)) {
                last = Some((a, b));
                p.push(a);
                o.push(b);
                offsets.push(posted);
            }
            slots.push(positions.translate(i as usize));
            posted += 1;
        })?;
        assert_eq!(posted as usize, report.tokens);
        drop(positions);
        offsets.push(posted);
        report.sorted_runs = runs;
        report.spill_bytes = bytes;
        let by_label = Column::increasing(&offsets);
        drop(offsets);
        let mapping = slots.finish()?;
        let (p, o) = (p.finish(), o.finish());
        report.labels = p.len();
        let (reversed, predicates) = opposite(&p, &o);
        report.predicates = predicates;
        Ok((
            Self {
                layout: Default::default(),
                total: report.distinct,
                subjects: encoded,
                ranges,
                receivers: super::Spans::build(&[], &[]),
                p: p.into(),
                o,
                by_label,
                mapping,
                by_subject,
                reversed,
            },
            report,
        ))
    }
}

#[cfg(test)]
mod tests;
