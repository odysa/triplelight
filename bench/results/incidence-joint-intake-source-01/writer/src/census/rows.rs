//! One bit per incidence records whether its successor has the same subject.
//! A run of k one bits encodes k+1 edges. Isolated zero positions form
//! singleton lists. Runs are not cut at word boundaries.
use crate::{bytes, fill};
use std::{io, ops::Range};

pub(crate) struct Rows {
    equal: Vec<u64>,
    length: usize,
}

impl Rows {
    pub(crate) fn capture(subjects: &[u32]) -> io::Result<Self> {
        let mut equal = fill(bytes(subjects.len()) / 8, 0u64)?;
        for (word, block) in equal
            .iter_mut()
            .zip(subjects[..subjects.len() - 1].chunks(64).enumerate())
        {
            let (i, values) = block;
            let after = &subjects[64 * i + 1..];
            let mut same = 0u64;
            for (j, (a, b)) in values.iter().zip(after).enumerate() {
                same |= u64::from(a == b) << j;
            }
            *word = same;
        }
        Ok(Self {
            equal,
            length: subjects.len(),
        })
    }

    // Emit a contiguous sequence of ranges, each with a common degree.
    // For a singleton gap one callback covers all of its degree-one rows.
    pub(super) fn visit(&self, mut yield_rows: impl FnMut(u32, Range<usize>)) {
        let mut next = 0usize;
        let mut base = 0;
        while base < self.equal.len() {
            let mut bits = self.equal[base];
            while bits != 0 {
                let lo = bits.trailing_zeros() as usize;
                let start = 64 * base + lo;
                if next < start {
                    yield_rows(1, next..start);
                }
                let mut stop = lo + (bits >> lo).trailing_ones() as usize;
                while stop == 64 {
                    // The final occupied slot is always zero.
                    base += 1;
                    bits = self.equal[base];
                    stop = bits.trailing_ones() as usize;
                }
                next = 64 * base + stop + 1;
                yield_rows((next - start) as u32, start..next);
                bits &= u64::MAX << stop;
            }
            base += 1;
        }
        if next < self.length {
            yield_rows(1, next..self.length);
        }
    }
}
