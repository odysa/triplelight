//! Read one unfragmented leaf after a strict local continuation.
//! While a predicate is fixed only two endpoint coordinates remain.
//! Their clipping rules are shared by both physical representations.
use super::{cuts, visit_streams, Part, RangeIds, Rows};
use crate::{
    adaptive::{
        image::guard,
        matrix::Matrix,
        packed::{Axis, Cursor, Ordered, Traversal, Window},
    },
    contract::{Order, Triple, Work, ORDERS},
};
use std::io;

#[cfg(test)]
mod tests;

type Lower = Option<(u64, u64, bool)>;

pub(crate) struct OrderedRequest {
    order: Order,
    prefix: usize,
    bounds: [RangeIds; 3],
    predicate: usize,
    leading: usize,
    after: Option<Triple>,
}

impl OrderedRequest {
    /// 'after' is in requested key order, on this leaf's local IDs.
    pub(crate) fn new(
        order: Order,
        prefix: &[u64],
        lo: u64,
        hi: Option<u64>,
        after: Option<Triple>,
    ) -> io::Result<Self> {
        guard(ORDERS.contains(&order) && prefix.len() <= 3)?;
        let (bounds, predicate, leading) = cuts(order, prefix, lo, hi);
        Ok(Self {
            order,
            prefix: prefix.len(),
            bounds,
            predicate,
            leading,
            after,
        })
    }

    /// Remove the predicate from the comparison without ignoring
    /// its position relative to either remaining coordinate.
    fn window(&self, p: u64) -> Option<Window> {
        let filter = self.bounds[1];
        if p < filter.lo || filter.hi.is_some_and(|hi| p >= hi) {
            return None;
        }
        let after = if let Some(key) = self.after {
            match self.predicate {
                0 if p < key[0] => return None,
                0 if p > key[0] => None,
                0 => Some((key[1], key[2], true)),
                1 if p < key[1] => Some((key[0], u64::MAX, true)),
                1 if p > key[1] => Some((key[0], 0, false)),
                1 => Some((key[0], key[2], true)),
                _ => Some((key[0], key[1], p <= key[2])),
            }
        } else {
            None
        };
        let limits = [0, 2].map(|j| (self.bounds[j].lo, self.bounds[j].hi));
        Some(Window {
            leading: self.leading,
            limits,
            after,
        })
    }

    /// Validate and prepare all parts before emitting the first row.
    /// False means the consumer stopped, true means the range drained.
    pub(crate) fn visit(
        &self,
        image: &[u8],
        work: &mut Work,
        t: &mut Traversal,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> io::Result<bool> {
        let before = t.cursor_bytes;
        // Separate arenas avoid padding a direct cursor to the size
        // of the largest ordinary matrix. Flags preserve predicate order.
        let mut ranked = Vec::new();
        let mut direct = Vec::new();
        let mut kinds = Vec::new();
        super::super::read_parts(image, work, |src, predicate, n, w| {
            let window = self.window(predicate);
            let columns = Ordered::read(src, n, window, w, t, |src, major, d, w| {
                Matrix::boundaries(src, n, major, d, w)
            })?;
            match columns {
                Ordered::Ranked(axes) => {
                    let grid = Matrix::open(src, axes.both().each_ref().map(Axis::len), n, None)?;
                    if let Some(q) = window {
                        ranked.push((
                            Part {
                                predicate,
                                count: n,
                                axes,
                                grid,
                            },
                            q.after,
                        ));
                        kinds.push(false);
                    }
                }
                Ordered::Events(Some(cursor)) => {
                    direct.push((predicate, cursor));
                    kinds.push(true);
                }
                Ordered::Events(None) => {}
            }
            Ok(())
        })?;
        let cursors = t.cursor_bytes - before;
        let parts = (ranked.capacity() * size_of::<(Part, Lower)>()
            + direct.capacity() * size_of::<(u64, Cursor)>()
            + kinds.capacity() * size_of::<bool>()) as u64;
        let mut ordinary = ranked.iter();
        let mut events = direct.into_iter();
        let mut streams = 0;
        let done = visit_streams(
            (self.predicate > self.prefix).then_some(self.order),
            kinds.into_iter(),
            work,
            emit,
            |is_direct, w| {
                if is_direct {
                    let (p, cursor) = events.next().unwrap();
                    Stream::Events(p, cursor)
                } else {
                    let (part, after) = ordinary.next().unwrap();
                    let mut rows = Rows::new(part, self.leading, &self.bounds, w);
                    if let Some((x, y, strict)) = *after {
                        rows.advance(x, y, strict, w);
                    }
                    Stream::Ranked(rows)
                }
            },
            |stream, w| stream.next(w, t),
            &mut streams,
        );
        t.peak_cursor_bytes = t.peak_cursor_bytes.max(cursors);
        t.peak_parts_bytes = t.peak_parts_bytes.max(parts);
        t.peak_stream_bytes = t.peak_stream_bytes.max(streams as u64);
        t.peak_control_bytes = t.peak_control_bytes.max(cursors + parts + streams as u64);
        Ok(done)
    }
}

enum Stream<'a> {
    Ranked(Rows<'a>),
    Events(u64, Cursor),
}

impl Stream<'_> {
    fn next(&mut self, w: &mut Work, t: &mut Traversal) -> Option<Triple> {
        match self {
            Self::Ranked(rows) => rows.next(w),
            Self::Events(p, cursor) => {
                let [s, o] = cursor.next(w, t)?;
                w.decoded += 1;
                w.read_bytes += 8;
                Some([s, *p, o])
            }
        }
    }
}

impl Rows<'_> {
    /// Only the first surviving stripe can require a suffix cut.
    /// Following stripes use the original interval unchanged.
    fn advance(&mut self, x: u64, y: u64, strict: bool, w: &mut Work) {
        let lead = &self.part.axes[self.side];
        self.outer.start = self.outer.start.max(lead.lower(x, w));
        let Some(first) = self.outer.next() else {
            return;
        };
        self.id = lead.id(first, w);
        let mut limits = self.inner.clone();
        if self.id == x {
            let lo = if strict { y.checked_add(1) } else { Some(y) };
            if let Some(lo) = lo {
                limits.start = limits.start.max(self.part.axes[1 - self.side].lower(lo, w));
            } else {
                limits.start = limits.end;
            }
        }
        if !limits.is_empty() {
            self.stripe = Some(self.part.grid.stripe(self.side, first, limits, w));
        }
    }
}
