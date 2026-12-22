//! SOP. For one subject the set of labels is unique. Small rows
//! can order (object,PO rank) pairs directly. A large row filters
//! the existing object-major label order through a membership mask.
use super::{Driver, Range, Work};
use std::io;

impl Driver<'_> {
    pub(super) fn subject(
        &mut self,
        x: usize,
        slots: Range<usize>,
        w: &mut Work,
    ) -> io::Result<()> {
        let subject = self.catalog.subject(x, w);
        let n = slots.len();
        if n == 1 {
            self.bill.inline_keys += 1;
            self.bill.inline_rows += 1;
            let y = self.map.value(0, slots.start, w);
            let [p, o] = self.catalog.pair(y, w);
            (self.emit)([subject, p, o])?;
            w.decoded += 1;
            return Ok(());
        }

        w.buffered += n as u64;
        w.sorted += n as u64;
        if self.space.fits(n) {
            self.bill.heap_keys += 1;
            self.bill.heap_rows += n as u64;
            self.bill.peak_runs = self.bill.peak_runs.max(n);
            self.space.order(
                slots,
                w,
                |i, w| {
                    let y = self.map.value(0, i, w);
                    (self.catalog.object(y, w), y)
                },
                |object, y, w| {
                    let p = self.catalog.first(1, y, w);
                    (self.emit)([subject, p, object])?;
                    w.decoded += 1;
                    Ok(())
                },
            )
        } else {
            self.bill.bitmap_keys += 1;
            self.bill.bitmap_rows += n as u64;
            let d = self.catalog.degree();
            self.space.clear(d)?;
            for i in slots {
                self.space.mark(self.map.value(0, i, w));
            }
            for z in 0..d {
                let y = self.catalog.label(2, z, w);
                if self.space.contains(y) {
                    let [p, o] = self.catalog.pair(y, w);
                    (self.emit)([subject, p, o])?;
                    w.decoded += 1;
                }
            }
            Ok(())
        }
    }
}
