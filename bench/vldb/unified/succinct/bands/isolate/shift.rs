//! A lane with defects is a piecewise translation of the common owner
//! axis. Only rows with zero or multiple symbols need a breakpoint.
use super::{malformed, price, Decoder, Encoder, Sink, Span, Vertical, Work};
use std::io;
use std::ptr;

struct Chart {
    d: usize,
    count: usize,
    edits: Vec<u64>,
}

/// Keep the symbol stream for a single lane in increasing (owner,
/// symbol) order. The image carries its chart and no second incidence.
pub(super) struct Shifted {
    chart: Chart,
    data: Vertical,
}

pub(super) struct Plan {
    axes: Vec<Chart>,
    saved: usize,
}

fn unpack(v: u64) -> (usize, usize) {
    (v as u32 as usize, (v >> 32) as usize)
}

impl Plan {
    /// Evaluate only the mean-degree assignment. Abort as soon as
    /// prefix overhead exhausts the space saved on independent masks.
    pub(super) fn price(d: usize, columns: &[Vec<u32>]) -> Option<Self> {
        let k = columns.len();
        let total: usize = columns.iter().map(Vec::len).sum();
        let g = ((total + d / 2) / d).max(1);
        if g > super::lanes::LIMIT
            || g * 2 > k
            || columns.iter().any(|c| c.len() > u16::MAX as usize)
        {
            return None;
        }
        let mut cost = 8 * (k.div_ceil(2) + g);
        for i in 0..g {
            let lane = columns[i..].iter().step_by(g);
            let n = lane.clone().map(Vec::len).sum();
            cost += Vertical::price(n, lane.len())?;
        }
        let before = columns.iter().map(|v| price(d, v.len())).sum::<usize>();
        if cost >= before {
            return None;
        }
        let mut count = vec![0u16; d];
        let mut axes = Vec::with_capacity(g);
        for i in 0..g {
            count.fill(0);
            for &r in columns[i..].iter().step_by(g).flatten() {
                count[r as usize] += 1;
            }
            let mut edits = Vec::new();
            let mut used = 0usize;
            for (r, &v) in count.iter().enumerate() {
                used += v as usize;
                if v != 1 {
                    cost += 8;
                    if cost >= before {
                        return None;
                    }
                    edits.push((r as u64) | ((used as u64) << 32));
                }
            }
            axes.push(Chart {
                d,
                count: used,
                edits,
            });
        }
        axes.iter().any(|a| !a.edits.is_empty()).then_some(Self {
            axes,
            saved: before - cost,
        })
    }
    pub(super) fn stats(&self) -> (usize, usize) {
        (self.axes.len(), self.saved)
    }

    pub(super) fn build(self, columns: &mut [Vec<u32>]) -> Vec<Shifted> {
        let g = self.axes.len();
        let mut pos = vec![0u32; self.axes[0].d];
        let mut out = Vec::with_capacity(g);
        for (i, chart) in self.axes.into_iter().enumerate() {
            let mut scan = chart.cursor(0, &mut Work::default());
            let mut w = Work::default();
            for (r, dst) in pos.iter_mut().enumerate() {
                *dst = scan.take(r, &mut w).start as u32;
            }
            for p in columns[i..].iter_mut().step_by(g).flatten() {
                let cursor = &mut pos[*p as usize];
                *p = *cursor;
                *cursor += 1;
            }
            let lane = columns[i..].iter().step_by(g);
            let data = Vertical::build(chart.count, lane.len(), lane);
            out.push(Shifted { chart, data });
        }
        out
    }
}

/// Next displacement change and the physical position of the current
/// row. A scan inspects each following breakpoint at most once.
struct Cursor<'a> {
    rest: &'a [u64],
    next: usize,
    end: usize,
    pos: usize,
}

impl Cursor<'_> {
    fn refresh(&mut self, w: &mut Work) {
        if let Some((&v, tail)) = self.rest.split_first() {
            w.read_bytes += 8;
            (self.next, self.end) = unpack(v);
            self.rest = tail;
        } else {
            self.next = usize::MAX;
        }
    }

    fn take(&mut self, row: usize, w: &mut Work) -> Span {
        let start = self.pos;
        if row == self.next {
            self.pos = self.end;
            self.refresh(w);
        } else {
            debug_assert!(row < self.next);
            self.pos += 1;
        }
        start..self.pos
    }
}

impl Chart {
    fn position(&self, row: usize, w: &mut Work) -> (usize, usize) {
        let i = self.edits.partition_point(|&v| {
            w.read_bytes += 8;
            unpack(v).0 < row
        });
        let pos = if i == 0 {
            row
        } else {
            w.read_bytes += 8;
            let (r, end) = unpack(self.edits[i - 1]);
            (row - r - 1) + end
        };
        (i, pos)
    }

    fn cursor(&self, row: usize, w: &mut Work) -> Cursor<'_> {
        let (i, pos) = self.position(row, w);
        let mut c = Cursor {
            rest: &self.edits[i..],
            pos,
            next: 0,
            end: 0,
        };
        c.refresh(w);
        c
    }

    fn slots(&self, row: usize, w: &mut Work) -> Span {
        self.cursor(row, w).take(row, w)
    }

    fn owner(&self, pos: usize, w: &mut Work) -> usize {
        // Before the first event whose end lies after the position,
        // the stream is affine. Any overshoot belongs to the event row.
        let i = self.edits.partition_point(|&v| {
            w.read_bytes += 8;
            unpack(v).1 <= pos
        });
        let candidate = if i == 0 {
            pos
        } else {
            w.read_bytes += 8;
            let (r, end) = unpack(self.edits[i - 1]);
            r + 1 + (pos - end)
        };
        if let Some(&v) = self.edits.get(i) {
            w.read_bytes += 8;
            candidate.min(unpack(v).0)
        } else {
            candidate
        }
    }

    fn read(input: &mut Decoder, d: usize, sigma: usize, limit: usize) -> io::Result<Self> {
        let (total, k) = unpack(input.word()?);
        if total < sigma || total > limit || k > d {
            return Err(malformed());
        }
        let edits = input.words(k)?;
        let (mut row, mut pos) = (0, 0);
        for &v in &edits {
            let (r, end) = unpack(v);
            if r >= d || r < row || end > total {
                return Err(malformed());
            }
            let start = pos + (r - row);
            if end < start || end == start + 1 || end - start > sigma {
                return Err(malformed());
            }
            row = r + 1;
            pos = end;
        }
        if pos + d - row != total {
            return Err(malformed());
        }
        Ok(Self {
            d,
            count: total,
            edits,
        })
    }
}

impl Shifted {
    pub(super) fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        let a = &self.chart;
        out.header(&[a.count as u64 | ((a.edits.len() as u64) << 32)])?;
        out.directory(&a.edits)?;
        self.data.encode(out)
    }

    pub(super) fn decode(
        input: &mut Decoder,
        d: usize,
        sigma: usize,
        limit: usize,
    ) -> io::Result<Self> {
        let chart = Chart::read(input, d, sigma, limit)?;
        let data = Vertical::decode(input, chart.count, sigma)?;
        // Consecutive positions of one column must have different
        // owners. Check strict symbol order within every long row.
        let mut w = Work::default();
        let (mut row, mut pos) = (0, 0);
        for &v in &chart.edits {
            let (r, end) = unpack(v);
            let start = pos + (r - row);
            if !(start..end)
                .map(|i| data.symbol(i, &mut w))
                .is_sorted_by(|x, y| x < y)
            {
                return Err(malformed());
            }
            row = r + 1;
            pos = end;
        }
        Ok(Self { chart, data })
    }

    pub(super) fn rows(&self) -> usize {
        self.chart.d
    }
    pub(super) fn len(&self) -> usize {
        self.chart.count
    }
    pub(super) fn regular(&self) -> bool {
        self.chart.edits.is_empty()
    }
    pub(super) fn cut(&self, row: usize, w: &mut Work) -> usize {
        self.chart.position(row, w).1
    }
    pub(super) fn rank(&self, row: usize, x: usize, w: &mut Work) -> usize {
        self.data.rank(self.cut(row, w), x, w)
    }
    pub(super) fn owner(&self, x: usize, k: usize, w: &mut Work) -> usize {
        self.chart.owner(self.data.owner(x, k, w), w)
    }
    pub(super) fn hit(&self, row: usize, x: usize, w: &mut Work) -> bool {
        self.has(self.chart.slots(row, w), x, w)
    }
    fn has(&self, slots: Span, x: usize, w: &mut Work) -> bool {
        slots.into_iter().any(|i| self.data.symbol(i, w) == x)
    }

    pub(super) fn single(&self, row: usize, w: &mut Work, mut push: impl FnMut(usize, usize)) {
        for i in self.chart.slots(row, w) {
            let x = self.data.symbol(i, w);
            push(x, self.data.rank(i, x, w));
        }
    }

    /// Merge the two sorted digit slices. Neither side needs a list.
    pub(super) fn common(&self, a: usize, b: usize, w: &mut Work, mut push: impl FnMut(usize)) {
        let mut x = self.chart.slots(a, w);
        let mut y = self.chart.slots(b, w);
        while !x.is_empty() && !y.is_empty() {
            let l = self.data.symbol(x.start, w);
            let r = self.data.symbol(y.start, w);
            if l == r {
                push(l);
            }
            x.start += usize::from(l <= r);
            y.start += usize::from(r <= l);
        }
    }

    pub(super) fn scatter(
        &self,
        rows: Span,
        w: &mut Work,
        mut put: impl FnMut(usize, usize, &mut Work),
    ) {
        let mut c = self.chart.cursor(rows.start, w);
        for row in rows {
            for p in c.take(row, w) {
                put(row, self.data.symbol(p, w), w);
            }
        }
    }

    pub(super) fn corrections(&self, w: &mut Work, mut add: impl FnMut(usize, usize, &mut Work)) {
        let (mut row, mut pos) = (0, 0);
        for &v in &self.chart.edits {
            w.read_bytes += 8;
            let (r, end) = unpack(v);
            add(r, end - (pos + r - row), w);
            row = r + 1;
            pos = end;
        }
    }
}

impl Shifted {
    /// The two ordinal maps have slope one between their combined
    /// breakpoints. Pair physical words after translation in each run.
    /// For different symbols of one lane only changed rows can match.
    pub(super) fn join(
        (left, x): (&Self, usize),
        (right, y): (&Self, usize),
        rows: Span,
        w: &mut Work,
        mut sink: Option<&mut Sink>,
    ) -> u64 {
        let mut row = rows.start;
        let mut a = left.chart.cursor(row, w);
        let mut b = right.chart.cursor(row, w);
        let same = ptr::eq(left, right);
        debug_assert!(!same || x != y);
        let hits_a = left.data.equality(x);
        let hits_b = right.data.equality(y);
        let mut n = 0;
        while row < rows.end {
            let stop = a.next.min(b.next).min(rows.end);
            if same {
                a.pos += stop - row;
                b.pos += stop - row;
                row = stop;
            }
            while row < stop {
                let len = (stop - row).min(64);
                let mut common = hits_a(a.pos, len, w) & hits_b(b.pos, len, w);
                if let Some(emit) = sink.as_mut() {
                    while common != 0 {
                        n += 1;
                        if !emit(row + common.trailing_zeros() as usize, w) {
                            return n;
                        }
                        common &= common - 1;
                    }
                } else {
                    n += common.count_ones() as u64;
                }
                a.pos += len;
                b.pos += len;
                row += len;
            }
            if row == rows.end {
                break;
            }
            let lhs = a.take(row, w);
            let rhs = b.take(row, w);
            if left.has(lhs, x, w) && right.has(rhs, y, w) {
                n += 1;
                if sink.as_mut().is_some_and(|emit| !emit(row, w)) {
                    return n;
                }
            }
            row += 1;
        }
        n
    }
}

#[cfg(test)]
mod tests;
