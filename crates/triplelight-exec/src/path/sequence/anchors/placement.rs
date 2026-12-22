//! Fill one component's columns without allocating its projected rows.
//! Rank is local to this component. An interval of w witnesses expands
//! to w * stride positions in every repetition of its component.
use super::{TermId, invalid};

pub(super) struct Columns<'a> {
    ids: &'a mut [TermId],
    width: usize,
    stride: usize,
    period: usize,
    check: &'a dyn Fn(),
}

impl<'a> Columns<'a> {
    pub(super) fn new(
        ids: &'a mut [TermId],
        width: usize,
        rows: usize,
        stride: usize,
        check: &'a dyn Fn(),
    ) -> Self {
        // Products are nonzero factors of the already allocated row
        // count. The caller has checked rows * width before allocation.
        Self {
            ids,
            width,
            stride,
            period: rows * stride,
            check,
        }
    }

    pub(super) fn witness(&mut self, start: u128, size: u128) -> Interval<'_, 'a> {
        let end = start.checked_add(size).unwrap_or_else(|| invalid());
        if size == 0 || end > (self.period / self.stride) as u128 {
            invalid();
        }
        let begin = start as usize * self.stride;
        let length = size as usize * self.stride;
        Interval {
            columns: self,
            begin,
            length,
            run: length,
            step: length,
        }
    }
}

pub(super) struct Interval<'c, 'a> {
    columns: &'c mut Columns<'a>,
    begin: usize,
    length: usize,
    run: usize,
    step: usize,
}

impl Interval<'_, '_> {
    /// Each later leaf divides the current run into equal sub-runs,
    /// repeated for every choice of the earlier leaves.
    pub(super) fn split(&mut self, degree: u64) {
        if degree == 0 || degree > self.run as u64 || !self.run.is_multiple_of(degree as usize) {
            invalid();
        }
        self.step = self.run;
        self.run /= degree as usize;
    }

    /// Posting j fills sub-run j. Starting with a single run also
    /// handles the root assignment, repeated for every leaf choice.
    pub(super) fn bind(&mut self, column: usize, j: u64, value: TermId) -> usize {
        if j >= (self.step / self.run) as u64 || value == crate::UNBOUND {
            invalid();
        }
        let c = &mut *self.columns;
        let rows = c.ids.len() / c.width;
        let offset = self.begin + j as usize * self.run;
        let mut assigned = 0usize;
        for base in (0..rows).step_by(c.period) {
            for local in (0..self.length).step_by(self.step) {
                let first = base + local + offset;
                for row in first..first + self.run {
                    if assigned.is_multiple_of(1024) {
                        (c.check)();
                    }
                    c.ids[row * c.width + column] = value;
                    assigned += 1;
                }
            }
        }
        assigned
    }
}
