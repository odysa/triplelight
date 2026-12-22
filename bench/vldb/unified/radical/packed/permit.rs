//! Single-column admission. The charge is known from metadata and
//! position alone before loading the column base or the data words.
//! A caller performs exactly one poll per permission. There is no
//! background task or executor.
use super::Column;
use crate::contract::Work;
use std::{cell::Cell, future::poll_fn, task::Poll};

#[derive(Default)]
pub(in crate::radical) struct Permit {
    due: Cell<u64>,
    spent: Cell<u64>,
}

impl Column {
    fn price(&self, i: usize) -> u64 {
        8 + 8 * u64::from(self.width != 0)
            + 8 * u64::from((i % 64 * self.width) % 64 + self.width > 64)
    }
}

impl Permit {
    pub fn price(&self) -> u64 {
        self.due.get()
    }
    pub fn receipt(&self) -> u64 {
        self.spent.take()
    }

    pub async fn get(&self, col: &Column, i: usize) -> u64 {
        let amount = col.price(i);
        let mut armed = false;
        poll_fn(|_| {
            if armed {
                let mut work = Work::default();
                let value = col.get(i, &mut work);
                assert_eq!(self.due.take(), amount);
                assert_eq!(work.read_bytes, amount);
                assert_eq!(self.spent.replace(amount), 0);
                Poll::Ready(value)
            } else {
                self.due.set(amount);
                armed = true;
                Poll::Pending
            }
        })
        .await
    }
    pub async fn at(&self, col: &Column, i: usize) -> u64 {
        self.get(col, i).await.wrapping_add(i as u64)
    }

    /// The same lower bound used by increasing subject and ordinary
    /// object columns.
    pub async fn lower(
        &self,
        col: &Column,
        mut lo: usize,
        mut hi: usize,
        want: u64,
        increasing: bool,
    ) -> usize {
        while lo < hi {
            let mid = lo + (hi - lo) / 2;
            let v = self.get(col, mid).await;
            let v = if increasing {
                v.wrapping_add(mid as u64)
            } else {
                v
            };
            if v < want {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        lo
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn nominal_fees_cover_every_packed_width_and_boundary() {
        for width in 0..=64 {
            let top = if width == 0 {
                0
            } else {
                u64::MAX >> (64 - width)
            };
            let values = (0..129)
                .map(|i| if i % 2 == 0 { top } else { 0 })
                .collect::<Vec<_>>();
            let col = Column::new(&values);
            for (i, _) in values.iter().enumerate() {
                let mut w = Work::default();
                let charge = col.price(i);
                col.get(i, &mut w);
                assert_eq!(w.read_bytes, charge);
            }
        }
    }
}
