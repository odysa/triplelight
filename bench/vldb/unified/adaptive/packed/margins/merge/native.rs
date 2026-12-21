//! Hold at most one selected interval per provisional piece. The
//! physical parser resolves delivery order when the owner ends.
use super::{guard, Head, Merge};
use crate::adaptive::packed::axis::Slot;
use std::io;

#[derive(Default)]
pub(in super::super) struct Native {
    pending: [Option<Head>; 4],
}

impl Native {
    pub(in super::super) fn accept(
        &mut self,
        slot: &Slot,
        keep: bool,
        merge: &mut Merge,
    ) -> io::Result<u64> {
        if keep {
            let head = &mut self.pending[slot.piece];
            if let Some(part) = head {
                guard(usize::from(part.last) + 1 == slot.index)?;
                part.last = slot.index as u8;
            } else {
                *head = Some(Head::new(slot.index, slot.owner, slot.value));
            }
        }
        let mut count = 0;
        if slot.end {
            let mut next = None;
            for i in slot.delivery {
                if let Some(part) = self.pending[usize::from(i)].take() {
                    count += u64::from(next != Some(usize::from(part.slot)));
                    next = Some(usize::from(part.last) + 1);
                    merge.native(part);
                }
            }
        }
        Ok(count)
    }
}
