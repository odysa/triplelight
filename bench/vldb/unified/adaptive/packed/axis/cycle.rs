//! Validate physical owner lists and normalize only if the inverse
//! reader needs a canonical rank plane. A nontrivial rotation has
//! exactly one descent and ends strictly below the first value.
use super::{guard, Synthesis};
use std::io;

#[derive(Default)]
pub(super) struct Sequence {
    first: Option<u64>,
    previous: u64,
    split: Option<usize>,
    any: bool,
}

impl Sequence {
    /// Return whether this slot starts a new physical run and, only at
    /// an owner end, the cut restoring that owner's logical rank order.
    pub(super) fn push(
        &mut self,
        i: usize,
        x: u64,
        end: bool,
    ) -> io::Result<(bool, Option<usize>)> {
        let fresh = i == 0 || x < self.previous;
        if let Some(initial) = self.first {
            if x <= self.previous {
                guard(x < self.previous && self.split.is_none())?;
                self.split = Some(i);
                self.any = true;
            }
            guard(self.split.is_none() || x < initial)?;
        } else {
            self.first = Some(x);
        }
        self.previous = x;
        if end {
            self.first = None;
            return Ok((fresh, self.split.take()));
        }
        Ok((fresh, None))
    }

    pub(super) fn finish(self, cyclic: bool) -> io::Result<()> {
        guard(self.first.is_none() && self.any == cyclic)
    }
}

/// Sorted-rank consumers explicitly pay for inverting the stored
/// rotations. No temporary permutation or copy of the ranks is needed.
pub(in crate::adaptive) struct SlotRanks {
    owner: usize,
    values: Vec<u8>,
    cyclic: bool,
}

impl SlotRanks {
    pub(super) fn new(owner: usize, values: Vec<u8>, cyclic: bool) -> Self {
        Self {
            owner,
            values,
            cyclic,
        }
    }

    /// The inverse and direct readers consume the same validated
    /// run ends. Check both orientation and length before materializing.
    pub(in crate::adaptive) fn ordered(
        mut self,
        major: usize,
        ends: impl ExactSizeIterator<Item = bool>,
        marked: bool,
        usage: &mut Synthesis,
    ) -> io::Result<Vec<u8>> {
        let n = self.values.len();
        guard(self.owner == major && ends.len() == n)?;
        if self.cyclic {
            let mut first = 0;
            let mut order = Sequence::default();
            let mut moved = 0;
            for (i, end) in ends.enumerate() {
                let x = u64::from(self.values[i]);
                let (_, cut) = order.push(i, x, end)?;
                if let Some(k) = cut {
                    self.values[first..=i].rotate_left(k - first);
                    moved += i + 1 - first;
                }
                if end {
                    first = i + 1;
                }
            }
            order.finish(true)?;
            usage.restore_order(n, marked, moved);
        }
        Ok(self.values)
    }
}
