//! Decode one posting at a time, yielding only positive block counts.
//! No per-object histogram, permutation or occurrence list is expanded.
use crate::{
    Result, ensure,
    stream::Register,
    wire::{Frame, Reads, bits},
};

pub(crate) struct Histogram<'a> {
    words: &'a [u64],
    pos: usize,
    limit: usize,
    q: usize,
    register: Register,
    last_end: usize,
}

impl<'a> Histogram<'a> {
    pub(crate) fn new(f: &Frame<'a>) -> Self {
        Self {
            words: f.histogram,
            pos: 0,
            limit: f.histogram_bits,
            q: f.q,
            register: Register::empty(),
            last_end: 0,
        }
    }

    /// Every skipped object is certified to have degree one by E.
    /// The caller also reconciles all lane advances at the target cut.
    pub(crate) fn jump(&mut self, count: usize, expected: usize) -> Result<()> {
        ensure(self.q > 1 && count > 0, "invalid singleton span")?;
        let code = (self.q - 1).ilog2() as usize + 2;
        let end = self.pos + count * code;
        ensure(end == expected && end <= self.limit, "bad histogram walk")?;
        self.pos = end;
        Ok(())
    }

    #[inline(always)]
    fn load<const TRACE: bool, const PACKED: bool>(
        &mut self,
        at: usize,
        width: usize,
        reads: &mut Reads,
    ) -> u64 {
        if PACKED {
            self.register
                .bits::<TRACE>(self.words, at, width, &mut reads.fetches)
        } else {
            bits::<TRACE>(self.words, at, width, reads)
        }
    }

    #[inline]
    pub(crate) fn visit<const TRACE: bool, const PACKED: bool>(
        &mut self,
        degree: usize,
        reads: &mut Reads,
        mut emit: impl FnMut(usize, usize) -> Result<()>,
    ) -> Result<()> {
        let q = self.q;
        if q == 1 {
            return emit(0, degree);
        }
        let low = self.pos;
        let size = degree.min(q - 1);
        let max = degree.max(q - 1);
        let width = (max / size).ilog2() as usize;
        let high = low + size * width;
        let end = high + size + (max >> width);
        ensure(end <= self.limit, "histogram extent")?;
        self.pos = end;
        if TRACE {
            reads.values += size as u64;
            let after = end.div_ceil(64);
            reads.span += (after - self.last_end.max(low / 64)) as u64;
            self.last_end = after;
        }
        if degree == 1 {
            // For m = 1 there are two high bits including exactly one set
            // bit. Read the entire record together, even across a word edge.
            let raw = self.load::<TRACE, PACKED>(low, width + 2, reads) as usize;
            let tag = raw >> width;
            ensure(tag == 1 || tag == 2, "bad singleton code")?;
            let j = ((tag - 1) << width) | (raw & ((1 << width) - 1));
            ensure(j < q, "bad singleton block")?;
            return emit(j, 1);
        }
        let mut pos = high;
        let (mut previous, mut idx, mut run) = (0usize, 0usize, 0usize);
        while pos < end {
            let width_high = (end - pos).min(64 - pos % 64);
            let mut mask = self.load::<TRACE, PACKED>(pos, width_high, reads);
            while mask != 0 {
                ensure(idx < size, "excess histogram values")?;
                let rank = pos - high + mask.trailing_zeros() as usize;
                let lower = self.load::<TRACE, PACKED>(low + idx * width, width, reads) as usize;
                let value = ((rank - idx) << width) | lower;
                ensure(value >= previous && value <= max, "bad histogram value")?;
                if degree < q {
                    // Sparse records hold block IDs in posting order.
                    if previous != value && run != 0 {
                        emit(previous, run)?;
                        run = 0;
                    }
                    run += 1;
                } else if value != previous {
                    // Dense records hold cumulative counts excluding
                    // the final end. Equal boundaries denote empty cells.
                    emit(idx, value - previous)?;
                }
                previous = value;
                idx += 1;
                mask &= mask - 1;
            }
            pos += width_high;
        }
        ensure(idx == size, "missing histogram values")?;
        if degree < q {
            emit(previous, run)?;
        } else if previous < degree {
            emit(q - 1, degree - previous)?;
        }
        Ok(())
    }

    pub(crate) fn finish(self) -> Result<()> {
        ensure(self.pos == self.limit, "trailing histogram bits")
    }
}
