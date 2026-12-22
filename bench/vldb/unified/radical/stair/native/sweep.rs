//! Native PSO using the same scratch ceiling as structural opening.
//! Read the PO boundaries once. A closed predicate is a union of
//! disjoint increasing lists of local slots or a subset of all slots.
mod object;
mod subject;
mod workspace;
use super::super::{points::Points, Terms};
use super::{invalid, PointIndex, Work};
use crate::contract::Triple;
use std::{io, ops::Range};
use workspace::{Labels, Workspace};

/// Counts exclude stack variables and the output sink. Loads and
/// stores count individual u64 accesses to the workspace alone.
#[derive(Default, Debug)]
pub struct Sweep {
    pub scratch: usize,
    pub loads: u64,
    pub stores: u64,
    pub comparisons: u64,
    pub staged: u64,
    pub peak_runs: usize,
    pub inline_keys: u64,
    pub inline_rows: u64,
    pub local_rows: u64,
    pub heap_keys: u64,
    pub heap_rows: u64,
    pub bitmap_keys: u64,
    pub bitmap_rows: u64,
}

struct Key {
    p: u64,
    labels: Range<usize>,
    slots: Range<usize>,
}
struct Driver<'a> {
    map: &'a Points,
    catalog: &'a Terms,
    active: Option<Key>,
    space: Workspace,
    bill: Sweep,
    emit: &'a mut dyn FnMut(Triple) -> io::Result<()>,
}
impl Driver<'_> {
    fn add(&mut self, y: usize, slots: Range<usize>, w: &mut Work) -> io::Result<()> {
        let p = self.catalog.first(1, y, w);
        if self.active.as_ref().is_some_and(|a| a.p != p) {
            self.flush(w)?;
        }
        let key = self.active.get_or_insert_with(|| Key {
            p,
            labels: y..y,
            slots: slots.start..slots.start,
        });
        let k = key.labels.len();
        key.labels.end = y + 1;
        key.slots.end = slots.end;
        if self.space.fits(k + 1) {
            self.space.stage(k, slots);
            self.bill.peak_runs = self.bill.peak_runs.max(k + 1);
            self.bill.staged += 1;
            w.buffered += 1;
        }
        Ok(())
    }
    fn flush(&mut self, w: &mut Work) -> io::Result<()> {
        let Some(Key { p, labels, slots }) = self.active.take() else {
            return Ok(());
        };
        let edges = slots.len() as u64;
        if labels.len() == 1 {
            self.bill.inline_keys += 1;
            self.bill.inline_rows += edges;
            let object = self.catalog.object(labels.start, w);
            for j in slots {
                let x = self.map.value(1, j, w);
                (self.emit)([self.catalog.subject(x, w), p, object])?;
                w.decoded += 1;
            }
            return Ok(());
        }

        let row = |local: usize, y: usize, w: &mut Work| {
            let x = self.map.owner(local, w);
            let object = self.catalog.object(y, w);
            (self.emit)([self.catalog.subject(x, w), p, object])?;
            w.decoded += 1;
            Ok(())
        };
        w.sorted += edges;
        w.buffered += edges;
        if self.space.fits(labels.len()) {
            self.bill.heap_keys += 1;
            self.bill.heap_rows += edges;
            self.space
                .merge(self.map, Labels::Consecutive(labels), w, row)
        } else {
            self.bill.bitmap_keys += 1;
            self.bill.bitmap_rows += edges;
            self.space.clear(self.map.len())?;
            for j in slots {
                self.space.mark(self.map.local(j, w));
            }
            self.space.drain(self.map, w, row)
        }
    }
}

impl PointIndex {
    /// All three derived orders use no more scratch than validation.
    pub fn sweep(
        &self,
        order: crate::contract::Order,
        mut emit: impl FnMut(Triple) -> io::Result<()>,
    ) -> io::Result<(Work, Sweep)> {
        let by_subject = match order {
            [1, 0, 2] => return self.sweep_pso(emit),
            [0, 2, 1] => true,
            [2, 0, 1] => false,
            _ => return Err(invalid()),
        };
        let [n, s, d] = self.dimensions();
        let mut w = Work::default();
        if n == 0 {
            return Ok((w, Sweep::default()));
        }
        let map = self.points()?;
        let catalog = &self.table.terms;
        // With one constant coordinate the requested order can
        // already agree with one of the three direct scans.
        let existing = if s == 1 {
            Some([2, 1, 0])
        } else if d == 1 {
            Some([1, 2, 0])
        } else if catalog.first(1, 0, &mut w) == catalog.first(1, d - 1, &mut w) {
            Some(if by_subject { [0, 1, 2] } else { [1, 2, 0] })
        } else if catalog.first(2, 0, &mut w) == catalog.first(2, d - 1, &mut w) {
            Some([0, 1, 2])
        } else {
            None
        };
        if let Some(key) = existing {
            let mut direct = self.scan(key, emit)?;
            direct.read_bytes += w.read_bytes;
            return Ok((
                direct,
                Sweep {
                    local_rows: direct.decoded,
                    ..Sweep::default()
                },
            ));
        }
        let limit = if by_subject { d } else { d.min(self.key_limit) };
        let mut driver = Driver {
            map,
            catalog,
            active: None,
            space: Workspace::new(n, limit),
            bill: Sweep::default(),
            emit: &mut emit,
        };
        if by_subject {
            map.runs(0, &mut w, |x, slots, w| driver.subject(x, slots, w))?;
        } else {
            driver.objects(&mut w)?;
        }
        driver.space.finish(&mut driver.bill);
        if w.decoded != n as u64 {
            return Err(invalid());
        }
        Ok((w, driver.bill))
    }
    pub fn sweep_pso(
        &self,
        mut emit: impl FnMut(Triple) -> io::Result<()>,
    ) -> io::Result<(Work, Sweep)> {
        let mut w = Work::default();
        let [n, _, d] = self.dimensions();
        if n == 0 {
            return Ok((w, Sweep::default()));
        }
        let map = self.points()?;
        let catalog = &self.table.terms;
        // A single predicate makes the local order exact already.
        // For a single label, direct postings are cheaper still.
        if d > 1 {
            let p = catalog.first(1, 0, &mut w);
            if p == catalog.first(1, d - 1, &mut w) {
                map.runs(0, &mut w, |x, slots, w| {
                    let subject = catalog.subject(x, w);
                    for i in slots {
                        let y = map.value(0, i, w);
                        emit([subject, p, catalog.object(y, w)])?;
                        w.decoded += 1;
                    }
                    Ok(())
                })?;
                if w.decoded != n as u64 {
                    return Err(invalid());
                }
                return Ok((
                    w,
                    Sweep {
                        local_rows: w.decoded,
                        ..Sweep::default()
                    },
                ));
            }
        }
        let mut driver = Driver {
            map,
            catalog,
            active: None,
            space: Workspace::new(n, d),
            bill: Sweep::default(),
            emit: &mut emit,
        };
        map.runs(1, &mut w, |y, slots, w| driver.add(y, slots, w))?;
        driver.flush(&mut w)?;
        driver.space.finish(&mut driver.bill);
        if w.decoded != n as u64 {
            return Err(invalid());
        }
        Ok((w, driver.bill))
    }
}

#[cfg(test)]
mod tests;
