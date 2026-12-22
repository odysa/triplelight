//! Map up to sixteen consecutive FIFO positions to retained entries.
//! A bit after lane i marks the start of the next segment at i+1.
//! The first batch has only the anchor and no segment.
#[derive(Clone, Copy, Default)]
pub(in super::super) struct Window {
    start: u32,
    after: u16,
    segment: u8,
    size: u8,
}

impl Window {
    pub(super) fn len(&self) -> usize {
        self.size as usize
    }

    pub(super) fn position(&self, lane: usize) -> Option<(usize, usize)> {
        debug_assert!(lane < self.len() && lane < 16);
        if self.segment == u8::MAX {
            return None;
        }
        let mask = self.after & ((1u16 << lane) - 1);
        let part = self.segment as usize + mask.count_ones() as usize;
        let offset = if mask == 0 {
            self.start as usize + lane
        } else {
            lane - (u16::BITS - mask.leading_zeros()) as usize
        };
        Some((part, offset))
    }

    /// A window freezes only the currently ready prefix. The newest
    /// segment can gain more records before the next call.
    pub(super) fn advance(
        &self,
        width: usize,
        mut resident: impl FnMut(usize) -> Option<usize>,
    ) -> Self {
        debug_assert!((1..=16).contains(&width));
        if self.size == 0 {
            return Self {
                segment: u8::MAX,
                size: 1,
                ..Self::default()
            };
        }
        let (mut part, mut offset) = match self.position(self.len() - 1) {
            Some((part, last)) => (part, last + 1),
            None => (0, 0),
        };
        let mut next = Self::default();
        while next.len() < width {
            let Some(n) = resident(part) else { break };
            debug_assert!(n > 0 && offset <= n);
            let take = (n - offset).min(width - next.len());
            if take > 0 {
                if next.size == 0 {
                    next.start = offset as u32;
                    next.segment = part as u8;
                } else {
                    next.after |= 1u16 << (next.size - 1);
                }
                next.size += take as u8;
            }
            offset = 0;
            part += 1;
        }
        next
    }
}

#[cfg(test)]
mod tests;
