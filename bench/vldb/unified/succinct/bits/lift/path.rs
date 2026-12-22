//! Optional row predicates before the owner boundary. A unary
//! predicate consumes one stream. A ternary predicate reads a second
//! stream only at exception positions. Empty and all-pass cuts cost no
//! cursor. The final digit can also live on a proper subinterval.
use super::stream::{future, Gate};
use super::{low, scatter, Bits, Span, Work};

type Reader<'a> = (&'a Bits, Gate);

#[derive(Clone, Copy)]
struct Cell<'a> {
    primary: Reader<'a>,
    omit: Option<Reader<'a>>,
}

impl Cell<'_> {
    fn take(&mut self, n: usize, w: &mut Work) -> u64 {
        let (plane, gate) = &mut self.primary;
        let x = gate.read(plane, n, w);
        let Some((residual, exceptions)) = &mut self.omit else {
            return x;
        };
        if x == 0 {
            return low(n);
        }
        let reject = exceptions.read(residual, x.count_ones() as usize, w);
        low(n) ^ scatter(reject, x)
    }
}

#[derive(Default)]
pub(in super::super::super) struct RowPath<'a> {
    cells: [Option<Cell<'a>>; 32],
    depth: usize,
    pending: u64,
    residue: Option<(&'a Bits, usize, bool)>,
}

impl<'a> RowPath<'a> {
    fn seed(&mut self, bits: &'a Bits, span: &Span, one: bool, w: &mut Work) -> Reader<'a> {
        debug_assert!(!span.is_empty());
        self.pending += future(span);
        w.buffered += 1;
        (bits, Gate::binary(bits, span.start, one, w))
    }

    pub(in super::super::super) fn push(
        &mut self,
        bits: &'a Bits,
        span: &Span,
        keep_one: bool,
        w: &mut Work,
    ) {
        self.cells[self.depth] = Some(Cell {
            primary: self.seed(bits, span, keep_one, w),
            omit: None,
        });
        self.depth += 1;
    }

    /// Nonexceptions always survive. The selected residual digit
    /// denotes a missing child at the corresponding exception position.
    pub(in super::super::super) fn reject(
        &mut self,
        exceptions: &'a Bits,
        residual: &'a Bits,
        span: &Span,
        omit_one: bool,
        w: &mut Work,
    ) {
        let local = exceptions.rank(span.start, w)..exceptions.rank(span.end, w);
        self.cells[self.depth] = Some(Cell {
            primary: self.seed(exceptions, span, true, w),
            omit: Some(self.seed(residual, &local, omit_one, w)),
        });
        self.depth += 1;
    }

    pub(in super::super::super) fn residue(&mut self, bits: &'a Bits, base: usize, one: bool) {
        self.residue = Some((bits, base, one));
    }

    /// Only after the suffix matrix is open do we know the exact
    /// interval of the terminal plane. An all-pass cut still shifts
    /// the terminal coordinate by its preceding population.
    pub(super) fn finish(
        &mut self,
        terminal: &mut Span,
        pending: &mut u64,
        w: &mut Work,
    ) -> Option<Reader<'a>> {
        let mut last = None;
        if let Some((bits, base, one)) = self.residue.take() {
            let local = terminal.start - base..terminal.end - base;
            let selected = &bits.split(local.clone(), w)[one as usize];
            debug_assert!(!selected.is_empty());
            if selected.len() != local.len() {
                last = Some(self.seed(bits, &local, one, w));
            }
            *terminal = base + selected.start..base + selected.end;
        }
        *pending += self.pending;
        last
    }

    /// Each surviving child is unique within its source row. Descend
    /// on counts and scatter in reverse through the same masks. Empty
    /// words leave all deeper readers at the next owed child.
    pub(super) fn pull(
        &mut self,
        mut n: usize,
        w: &mut Work,
        read: impl FnOnce(usize, &mut Work) -> u64,
    ) -> u64 {
        if n == 0 {
            return 0;
        }
        if self.depth == 0 {
            return read(n, w);
        }
        let mut masks = [0u64; 32];
        for (mask, cell) in masks.iter_mut().zip(&mut self.cells[..self.depth]) {
            *mask = cell.as_mut().unwrap().take(n, w);
            n = mask.count_ones() as usize;
            if n == 0 {
                return 0;
            }
        }
        let mut kept = read(n, w);
        for &mask in masks[..self.depth].iter().rev() {
            if kept == 0 {
                return 0;
            }
            kept = scatter(kept, mask);
        }
        kept
    }
}
