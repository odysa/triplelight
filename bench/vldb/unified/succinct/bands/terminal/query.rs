//! The clipped binary partition changes coordinates only inside its
//! interval. The rest of the terminal order is already complete.
use super::super::super::bits::Span;
use super::{Clip, Tail, Work};

impl Tail {
    fn base(&self) -> usize {
        self.bits.len() - self.bits.ones()
    }

    fn cut(&self, i: usize, digit: usize, w: &mut Work) -> usize {
        let one = self.bits.rank(i - self.start, w);
        if digit == 0 {
            i - one
        } else {
            self.start + self.base() + one
        }
    }

    fn split(&self, r: Span, pair: bool, w: &mut Work) -> [Span; 2] {
        if !pair {
            return [r, 0..0];
        }
        let low = self.bits.rank(r.start - self.start, w);
        let high = self.bits.rank(r.end - self.start, w);
        let base = self.start + self.base();
        [r.start - low..r.end - high, base + low..base + high]
    }

    fn back(&self, terminal: usize, w: &mut Work) -> usize {
        if !(self.start..self.start + self.bits.len()).contains(&terminal) {
            return terminal;
        }
        let j = terminal - self.start;
        let high = j >= self.base();
        self.start
            + self
                .bits
                .select(high, if high { j - self.base() } else { j }, w)
    }
}

impl Clip<'_> {
    fn label(&self, row: usize, w: &mut Work) -> usize {
        let (q, position) = self.high.route(row, w);
        let (x, pair) = self.tail.book.split(q);
        x + usize::from(pair && self.tail.bits.test(position - self.tail.start, w))
    }

    fn lower(&self, range: Span, x: usize, w: &mut Work) -> usize {
        if x == 0 {
            return 0;
        }
        if x >= self.tail.book.sigma {
            return range.len();
        }
        let (q, bit) = self.tail.book.join(x);
        let (n, span) = self.high.lower_span(range, q, w);
        if bit == 0 || span.is_empty() {
            return n;
        }
        n + self.tail.split(span, true, w)[0].len()
    }

    pub(in super::super) fn boundary(&self, i: usize, x: usize, w: &mut Work) -> usize {
        let (q, bit) = self.tail.book.join(x);
        let j = self.high.boundary(i, q, w);
        if self.tail.book.split(q).1 {
            self.tail.cut(j, bit, w)
        } else {
            j
        }
    }

    pub(in super::super) fn map(&self, r: Span, x: usize, w: &mut Work) -> Span {
        let (q, bit) = self.tail.book.join(x);
        let high = self.high.map(r, q, w);
        self.tail.split(high, self.tail.book.split(q).1, w)[bit].clone()
    }

    pub(in super::super) fn owner(&self, i: usize, w: &mut Work) -> usize {
        let j = self.tail.back(i, w);
        let i = self.high.back(j, w).1;
        if self.starts.len() == 0 {
            i
        } else {
            self.starts.owner(i, w)
        }
    }

    pub(in super::super) fn successor(&self, row: Span, x: usize, w: &mut Work) -> Option<usize> {
        let at = row.start + self.lower(row.clone(), x, w);
        (at < row.end).then(|| self.label(at, w))
    }

    /// Source rows are strictly increasing even though high prefixes can repeat.
    pub(in super::super) fn row(
        &self,
        row: Span,
        band: Span,
        w: &mut Work,
        emit: &mut dyn FnMut(usize, &mut Work) -> bool,
    ) -> bool {
        if band.is_empty() {
            return true;
        }
        let low = row.start + self.lower(row.clone(), band.start, w);
        let high = row.start + self.lower(row, band.end, w);
        (low..high).all(|i| emit(self.label(i, w), w))
    }

    pub(in super::super) fn leaves(
        &self,
        r: Span,
        band: &Span,
        w: &mut Work,
        emit: &mut dyn FnMut(usize, Span, &mut Work) -> bool,
    ) -> bool {
        if band.is_empty() {
            return true;
        }
        let first = self.tail.book.join(band.start).0;
        let stop = self.tail.book.join(band.end - 1).0 + 1;
        self.high.leaves(r, &(first..stop), w, &mut |q, span, w| {
            let (x, pair) = self.tail.book.split(q);
            self.tail
                .split(span, pair, w)
                .into_iter()
                .enumerate()
                .all(|(bit, part)| {
                    part.is_empty() || !band.contains(&(x + bit)) || emit(x + bit, part, w)
                })
        })
    }

    pub(in super::super) fn intersect(
        &self,
        a: Span,
        b: Span,
        w: &mut Work,
        mut emit: Option<&mut super::super::query::Sink>,
    ) -> u64 {
        let mut count = 0;
        self.high.matching(a, b, w, &mut |q, x, y, w| {
            let (key, pair) = self.tail.book.split(q);
            let left = self.tail.split(x, pair, w);
            let right = self.tail.split(y, pair, w);
            for bit in 0..=usize::from(pair) {
                if !left[bit].is_empty() && !right[bit].is_empty() {
                    count += 1;
                    if let Some(sink) = emit.as_mut() {
                        if !sink(key + bit, w) {
                            return false;
                        }
                    }
                }
            }
            true
        });
        count
    }
}
