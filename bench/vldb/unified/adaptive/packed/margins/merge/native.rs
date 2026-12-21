//! Restore native lexicographic order from at most two increasing
//! pieces per list. Only the current owner may hold a pending suffix.
use super::{guard, Head, Merge};
use crate::adaptive::packed::axis::Slot;
use std::io;

#[derive(Default)]
pub(in super::super) struct Native {
    high: Option<Head>,
    pending: Option<Head>,
}

impl Native {
    pub(in super::super) fn accept(
        &mut self,
        slot: &Slot,
        keep: bool,
        merge: &mut Merge,
    ) -> io::Result<()> {
        if slot.fresh {
            guard(self.high.is_none())?;
            self.high = self.pending.take();
        }
        if keep {
            if let Some(part) = self.pending.as_mut() {
                guard(usize::from(part.last) + 1 == slot.index)?;
                part.last = slot.index as u8;
            } else {
                self.pending = Some(Head::new(slot.index, slot.owner, slot.value));
            }
        }
        if slot.end {
            // A high suffix preceded the low prefix only when a
            // fully validated descent was within this same owner.
            for part in [self.pending.take(), self.high.take()]
                .into_iter()
                .flatten()
            {
                merge.native(part);
            }
        }
        Ok(())
    }
}
