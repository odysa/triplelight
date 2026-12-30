//! Only a page proven to have zero residual width can be emitted as a
//! multi-value interval. A slope-one first value may repeat the previous
//! subject or begin with an object of degree greater than one.
use crate::{Result, ensure};

#[derive(Clone, Copy)]
pub(crate) struct Span {
    pub first: usize,
    pub len: usize,
    pub head: u64,
    pub rises: bool,
}

impl Span {
    pub(crate) fn tail(self) -> u64 {
        // The producer checks the span's endpoints before dispatch.
        self.head + if self.rises { (self.len - 1) as u64 } else { 0 }
    }
}

/// Pull the next whole word only when the remaining bits run out. Width
/// zero takes no words. Width 64 bypasses shifts at the register width.
pub(crate) fn page(
    span: Span,
    width: usize,
    words: &[u64],
    visit: &mut impl FnMut(Span) -> Result<()>,
) -> Result<()> {
    let step = u64::from(span.rises);
    span.head
        .checked_add(step * (span.len - 1) as u64)
        .ok_or("page slope overflow")?;
    if width == 0 {
        return visit(span);
    }
    let mut stash = 0u64;
    let mut left = 0usize;
    let mut iter = words.iter().copied();
    let mask = u64::MAX >> (64 - width);
    for j in 0..span.len {
        let raw = if width == 64 {
            iter.next().ok_or("short fixed page")?
        } else if left >= width {
            let val = stash;
            stash >>= width;
            left -= width;
            val
        } else {
            let next = iter.next().ok_or("short packed page")?;
            let val = stash | (next << left);
            let used = width - left;
            stash = next >> used;
            left = 64 - used;
            val
        };
        let head = (span.head + step * j as u64)
            .checked_add(raw & mask)
            .ok_or("axis residual overflow")?;
        visit(Span {
            first: span.first + j,
            len: 1,
            head,
            rises: false,
        })?;
    }
    ensure(iter.len() == 0, "unused page words")
}

/// One retained register for nonconsecutive histogram fields or a short
/// contiguous run of anchor values. A revisit after eviction costs again.
pub(crate) struct Register {
    index: usize,
    saved: u64,
}

impl Register {
    pub(crate) fn empty() -> Self {
        Self {
            index: usize::MAX,
            saved: 0,
        }
    }

    #[inline(always)]
    fn word<const TRACE: bool>(&mut self, data: &[u64], i: usize, count: &mut u64) -> u64 {
        if self.index != i {
            self.index = i;
            self.saved = data[i];
            if TRACE {
                *count += 1;
            }
        }
        self.saved
    }

    #[inline(always)]
    pub(crate) fn bits<const TRACE: bool>(
        &mut self,
        data: &[u64],
        bit: usize,
        width: usize,
        count: &mut u64,
    ) -> u64 {
        if width == 0 {
            return 0;
        }
        let (i, shift) = (bit / 64, bit % 64);
        let mut value = self.word::<TRACE>(data, i, count) >> shift;
        if shift + width > 64 {
            value |= self.word::<TRACE>(data, i + 1, count) << (64 - shift);
        }
        value & (u64::MAX >> (64 - width))
    }
}
