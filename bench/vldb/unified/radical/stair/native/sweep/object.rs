//! OSP. A fixed object selects a union of PO postings. Each posting
//! increases by local slot and the resulting merge orders (S,P).
//! One lookahead at the capacity boundary admits a whole object to
//! the bitmap before any distributed postings have been consumed.
use super::{Driver, Labels, Work};
use std::io;

impl Driver<'_> {
    pub(super) fn objects(&mut self, w: &mut Work) -> io::Result<()> {
        let d = self.catalog.degree();
        let cap = self.space.capacity();
        let mut z = 0;
        while z < d {
            let o = self.catalog.first(2, z, w);
            let first = z;
            let single = z + 1 == d || self.catalog.first(2, z + 1, w) != o;
            let bitmap = !single && z + cap < d && self.catalog.first(2, z + cap, w) == o;
            if bitmap {
                self.space.clear(self.map.len())?;
            }
            let mut edges = 0;
            while z < d {
                let y = self.catalog.label(2, z, w);
                if z != first && self.catalog.object(y, w) != o {
                    break;
                }
                let slots = self.map.slots(1, y, w);
                edges += slots.len() as u64;
                if single {
                    let p = self.catalog.first(1, y, w);
                    for j in slots {
                        let x = self.map.value(1, j, w);
                        (self.emit)([self.catalog.subject(x, w), p, o])?;
                        w.decoded += 1;
                    }
                    z += 1;
                    break;
                }
                if bitmap {
                    for j in slots {
                        self.space.mark(self.map.local(j, w));
                    }
                } else {
                    self.space.stage_opposite(z - first, y, slots);
                    self.bill.staged += 1;
                    w.buffered += 1;
                }
                z += 1;
            }
            if single {
                self.bill.inline_keys += 1;
                self.bill.inline_rows += edges;
                continue;
            }
            w.buffered += edges;
            w.sorted += edges;
            let row = |i, y, w: &mut Work| {
                let x = self.map.owner(i, w);
                let p = self.catalog.first(1, y, w);
                (self.emit)([self.catalog.subject(x, w), p, o])?;
                w.decoded += 1;
                Ok(())
            };
            if bitmap {
                self.bill.bitmap_keys += 1;
                self.bill.bitmap_rows += edges;
                self.space.drain(self.map, w, row)?;
            } else {
                self.bill.heap_keys += 1;
                self.bill.heap_rows += edges;
                self.bill.peak_runs = self.bill.peak_runs.max(z - first);
                self.space
                    .merge(self.map, Labels::Stored(z - first), w, row)?;
            }
        }
        Ok(())
    }
}
