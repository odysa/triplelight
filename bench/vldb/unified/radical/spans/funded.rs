//! Paid counterpart to the ordinary point reader. Stored columns and
//! logical interval order are unmodified.
use super::Spans;
use crate::radical::packed::Permit;
use std::ops::Range;

impl Spans {
    pub async fn funded_span(&self, i: usize, fee: &Permit) -> Range<usize> {
        if self.implicit() {
            return i..i + 1;
        }
        let start = fee.get(&self.starts, i).await as usize;
        start..start + fee.get(&self.lengths, i).await as usize
    }
    pub async fn funded_next_start(
        &self,
        rank: usize,
        n: usize,
        end: usize,
        fee: &Permit,
    ) -> usize {
        let (mut lo, mut hi) = (0, n);
        while lo < hi {
            let mid = lo + (hi - lo) / 2;
            if self.funded_span(mid, fee).await.start <= rank {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        if lo == n {
            end
        } else {
            self.funded_span(lo, fee).await.start
        }
    }
}
